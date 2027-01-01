# An issue's way from ready-for-agent to done. Code moves the cards, after it checked the facts. The
# agent only writes commits.

from __future__ import annotations

import asyncio
import logging
from contextlib import suppress
from typing import Any

from owpp.lib import PLUGIN_ID, plugin_claim, plugin_stored_valves, plugin_unclaim

from shared.agent import (
    GO_ON,
    RESOLVE,
    finished_turn,
    last_message,
    prompt_for,
    pull_text,
    set_directory,
    start_chat,
    stop_agent,
)
from shared.boards import (
    DATA_KEY,
    LOST_AFTER,
    Board,
    BoardError,
    Conflicts,
    Issue,
    NotFinished,
    Ticket,
    WorkSettings,
    by_age,
    in_background,
    load_boards,
    now,
    ref,
)
from shared.cards import board_tasks, note, own_column, show_issue
from shared.cleanup import tidy
from shared.diagram import architecture, map_work, note_files, redraw
from shared.github import Pulls
from shared.homes import agent_of, ask_again, home_of, model_in, work_at_home
from shared.limits import UsageLimit, limit_in, pause, paused
from shared.machine import Machine
from shared.merge import merge_low_stakes
from shared.offers import answered, make_offer, renew_offer, withdraw
from shared.sync import sync_board, sync_comments
from shared.tracker import tracker_of

log = logging.getLogger(__name__)


STOPPED = "The agent was stopped with stop_issue."
OFFERS = 5  # new prepared chats in one step: each needs a worktree, and the others come next time
RESOLVES = 2  # how often the agent is asked to resolve conflicts, before a person must
HEARTBEAT = 30  # seconds between signs of life from a run


async def heartbeat(user, task_id: str) -> None:
    """The sign of life of a run, also while it waits for a slow machine."""
    while True:
        await asyncio.sleep(HEARTBEAT)
        try:
            await note(user, task_id, alive=now())
        except Exception as e:  # the next one can arrive
            log.warning("Repo Board: no sign of life for the card %s: %s", task_id, e)


async def wait_for_reply(
    user, board: Board, issue: Ticket, task_id: str, chat_id: str, reply_id: str, minutes: int
) -> None:
    """Returns when the agent finished its turn."""
    from open_webui.models.chats import Chats
    from open_webui.models.tasks import Tasks
    from open_webui.utils.session_records import has_pending_tool_approval

    deadline, looked = now() + minutes * 60, 0
    while True:
        task = await Tasks.get_task_by_id(task_id)
        if task is None or task.data[DATA_KEY].get("stop"):
            raise BoardError(STOPPED)
        reply = await Chats.get_message_by_id_and_message_id(chat_id, reply_id)
        if reply is None:
            raise BoardError("The chat was deleted.")
        if (reply.get("error") or reply.get("done")) and (limit := limit_in(reply)):
            raise UsageLimit(limit)
        if reply.get("error"):
            raise BoardError("The agent stopped with an error: see its chat.")
        if reply.get("done"):
            return
        if has_pending_tool_approval(reply.get("output") or []):
            raise BoardError("The agent needs an approval: see its chat.")
        if now() > deadline:
            raise BoardError(f"The agent was not done after {minutes} minutes.")
        if now() - looked >= HEARTBEAT:
            looked = now()
            await note_files(user, board, issue, task_id)
        await asyncio.sleep(1)


async def hand_over(user, board: Board, issue: Issue, task: Any, why: str) -> None:
    """Stop, and leave the issue to a person. The issue may be public, so it gets no details."""
    await note(user, task.id, error=why)
    tracker = tracker_of(user, board)
    moved = await tracker.move(issue, "ready-for-human")
    # Only now: until the label moved, `recover` tries again.
    task = await note(user, task.id, alive=None, limited=None, spent=True)  # its caches can go
    await show_issue(user, board, moved, task)
    text = "The agent stopped before this was done. A person needs to look at it."
    try:
        await tracker.comment(issue.number, text)
    except BoardError as e:  # the label says it too
        log.warning("Repo Board: no comment on %s %s: %s", board.repo, ref(issue.number), e)


async def follow_pull(user, board: Board, task: Any) -> str:
    """A merge finishes the issue, also when the base is not the default branch (GitHub closes an
    issue only for that one). The board merges a low-stakes one itself (shared/merge.py). A pull
    request closed without a merge goes back to a person. Returns the column that the issue moved
    to, or ""."""
    kept = task.data[DATA_KEY]
    if not kept.get("pull"):
        return await tidy(user, board, task)
    pull = await Pulls(user, board).read(kept["pull"])
    head = pull.get("head") or {}
    if head.get("ref") != board.branch(kept["issue"]):
        return await tidy(user, board, task)
    if (pull.get("state") or "") == "open":
        if kept.get("closed"):  # somebody opened it again
            task = await note(user, task.id, closed=None)
        if not await merge_low_stakes(user, board, task, pull):
            return await tidy(user, board, task)
        pull = await Pulls(user, board).read(kept["pull"])
    if not pull.get("merged") and kept.get("closed") == kept["pull"]:  # it went to a person already
        return await tidy(user, board, task, pull)
    tracker = tracker_of(user, board)
    issue = await tracker.issue(kept["issue"])
    if not pull.get("merged"):
        task = await note(user, task.id, error="The pull request was closed without a merge.")
        task = await show_issue(user, board, await tracker.move(issue, "ready-for-human"), task)
        # Only now: until the label moved, the next sync tries again.
        await tidy(user, board, await note(user, task.id, closed=kept["pull"]), pull)
        return "ready-for-human"
    task = await show_issue(user, board, await tracker.move(issue, "done"), task)
    await tidy(user, board, task, pull)
    return "done"


async def recover(user, board: Board, task: Any) -> str:
    """A run that a usage limit stopped goes on when the window is open again.

    A run without a sign of life died with its process. What it still had to do is done here: the
    label of an open pull request, the pull request of finished work, or a person takes over."""
    kept = task.data[DATA_KEY]
    if kept.get("limited"):
        return await go_on_after_limit(user, board, task)
    if not kept.get("alive") or is_alive(task):
        return ""
    issue = await tracker_of(user, board).issue(kept["issue"])
    if kept.get("pull"):
        await review(user, board, issue, task)
        return "in-review"
    why = kept.get("error")  # it could not hand over
    if not why:
        try:
            if moved := await finish(user, board, task):
                return moved
            why = "Open-WebUI stopped while the agent worked."
        except NotFinished as e:
            why = str(e)
    await hand_over(user, board, issue, task, why)
    return "ready-for-human"


async def go_on_after_limit(user, board: Board, task: Any) -> str:
    """Go on in the chat of a run that a usage limit stopped, if nothing pauses the agent any more.
    When the user went on there themselves, the chat is theirs. Returns the column of the issue, if
    something happened."""
    from open_webui.models.tasks import Tasks

    claim = f"go-on:{task.id}"
    if not await plugin_claim(claim, 300):  # on another worker: two runs would work in one worktree
        return ""
    try:
        task = await Tasks.get_task_by_id(task.id) or task  # it can have changed since
        kept = task.data[DATA_KEY]
        if not kept.get("limited"):
            return ""
        last = await last_message(kept.get("chat"))
        issue = await tracker_of(user, board).issue(kept["issue"])
        if issue.column != task.status:  # it moved: the next sync shows where
            return ""
        if last is None:
            await hand_over(user, board, issue, task, "The chat was deleted.")
            return "ready-for-human"
        if last.get("role") != "assistant" or not (last.get("done") or last.get("error")):
            return ""  # the user wrote there, and the agent works on it
        if not limit_in(last):
            await note(user, task.id, limited=None, error=None)
            return ""
        if await paused(user.id, await model_in(board, kept["chat"])):
            return ""
        going = {"alive": now(), **dict.fromkeys(("limited", "error", "stop", "spent"))}
        task = await note(user, task.id, **going)
    finally:
        await plugin_unclaim(claim)
    begun = ask_in_chat(user, board, issue, kept["chat"], GO_ON)
    await keep_working(user, board, issue, task, begun, asked=kept["limited"]["asked"])
    return "in-progress"


async def keep_working(user, board: Board, issue: Issue, task: Any, begun, asked: int) -> None:
    """A run in the background, in a chat that is there already."""
    minutes = (await plugin_stored_valves(WorkSettings, PLUGIN_ID)).MAX_RUN_MINUTES
    started = asyncio.get_running_loop().create_future()  # nobody waits for this one
    in_background(work(user, board, issue, task, minutes, started, begun, asked))


async def finish(user, board: Board, task: Any) -> str:
    """The agent finished the work in a later turn of its chat: after a person answered it, or while
    the pull request is in review. Its commits go to the pull request, once for each turn. If they
    conflict with the base, a run of the board asks the agent to resolve that."""
    kept = task.data[DATA_KEY]
    turn = await finished_turn(kept.get("chat"))
    if not turn or turn == kept.get("turn"):
        return ""
    issue = await tracker_of(user, board).issue(kept["issue"])
    if issue.column != task.status:  # it moved: the next sync shows where
        return ""
    try:
        try:
            await submit(user, board, issue, task)
        except Conflicts as e:
            if why := await paused(user.id, await model_in(board, kept["chat"])):
                raise BoardError(f"{e} {why}") from e  # the schedule tries again
            if issue.column != "in-progress":
                issue = await tracker_of(user, board).move(issue, "in-progress")
            going = {"turn": turn, "alive": now(), **dict.fromkeys(("error", "stop", "spent"))}
            task = await show_issue(user, board, issue, await note(user, task.id, **going))
            begun = ask_to_resolve(user, board, issue, kept["chat"], e)
            await keep_working(user, board, issue, task, begun, asked=1)
            return "in-progress"
    except BoardError as e:
        # With the same work it fails again. After anything else, the next sync tries again.
        tried = {"turn": turn} if isinstance(e, NotFinished) else {}
        await note(user, task.id, error=str(e), **tried)
        raise
    return "in-review" if issue.column != "in-review" else ""


async def go_on(user, board: Board, task: Any) -> str:
    """What the user did in the chat of a card: they started the agent in a prepared chat, or the
    agent finished there. Returns the column that the issue moved to, or ""."""
    from open_webui.models.tasks import Tasks

    claim = f"go-on:{task.id}"
    if not await plugin_claim(claim, 300):  # on another worker: twice would open two pull requests
        return ""
    try:
        task = await Tasks.get_task_by_id(task.id)  # it can have changed since
        return await follow_chat_of(user, board, task) if task else ""
    finally:
        await plugin_unclaim(claim)


async def follow_chat_of(user, board: Board, task: Any) -> str:
    kept, moved = task.data[DATA_KEY], ""
    if kept.get("offer"):
        if not await answered(task):
            if task.status != "ready-for-agent":
                await withdraw(user, board, task)
            return ""
        if own_column(task) == "ready-for-agent":  # the user started it, also if it is blocked now
            tracker = tracker_of(user, board)
            issue = await tracker.issue(kept["issue"])
            if issue.column != task.status:  # it moved: the next sync shows where
                return ""
            moved = "in-progress"
            task = await show_issue(user, board, await tracker.move(issue, moved), task)
        task = await note(user, task.id, offer=None)
    if task.status == "in-progress":
        if kept.get("alive") or not kept.get("chat"):  # the board's own run does all of this
            return moved
        await note_files(user, board, kept["issue"], task.id)
    elif own_column(task) not in ("ready-for-human", "in-review"):
        return moved
    return await finish(user, board, task) or moved


async def each(user, board: Board, steps: dict[str, Any]) -> dict:
    """The answer of a step for each card of a column: the issues that moved, and to which column.
    One that fails does not stop the others."""
    moved, failed = {}, []
    for number, task in (await board_tasks(board.folder_id)).items():
        if own_column(task) in steps:
            try:
                to = await steps[own_column(task)](user, board, task)
            except Exception as e:
                failed.append(f"{ref(number)}: {str(e) or type(e).__name__}")
                continue
            if to:
                moved[number] = to
    if moved:
        await redraw(user, board.folder_id)
    return {"moved": moved, **({"error": "; ".join(failed)} if failed else {})}


async def submit(user, board: Board, issue: Issue, task: Any) -> int:
    """The work in the issue's worktree becomes a pull request, or goes to the one that is open. A new
    one starts on the latest base. One that is open keeps its commits, which a person can have read.
    Refuses work that is not committed. Each step can be done again."""
    claim = f"submit:{task.id}"
    if not await plugin_claim(claim, 300):  # two rebases in one worktree would undo each other
        raise BoardError(f"The work on {ref(issue.number)} is being submitted already.")
    try:
        return await submit_work(user, board, issue, task)
    finally:
        await plugin_unclaim(claim)


async def submit_work(user, board: Board, issue: Issue, task: Any) -> int:
    machine, chat = Machine(user, board), task.data[DATA_KEY].get("chat")
    turn = await finished_turn(chat)
    await machine.finished_work(issue.number)
    pulls, branch = Pulls(user, board), board.branch(issue.number)
    pull = await pulls.find(branch)
    if not pull:
        await machine.rebase(issue.number)
    await machine.push(issue.number, replace=not pull)
    await map_work(user, board, issue.number, task)
    try:
        pull = pull or await pulls.open(issue, branch, *await pull_text(chat))
    except Exception as e:
        raise BoardError(
            f"The commits are pushed to {branch}, but GitHub did not open a pull request: {e}"
        ) from e
    await review(user, board, issue, await note(user, task.id, pull=pull, turn=turn))
    return pull


async def review(user, board: Board, issue: Issue, task: Any) -> None:
    """The pull request is open: the issue waits for its merge."""
    if issue.column != "in-review":
        issue = await tracker_of(user, board).move(issue, "in-review")
    # Only now: until the label moved, `recover` tries again.
    done = {"alive": None, "error": None, "limited": None, "spent": True}  # its caches can go
    task = await note(user, task.id, ci_wait=True, **done)
    await show_issue(user, board, issue, task)


async def brief(user, board: Board, issue: Issue, task: Any, together: bool = False) -> str:
    """What the agent is asked."""
    # What the user wrote on the card belongs to the task, too.
    await sync_comments(user, board, issue.number, task)
    current = next((b for b in await load_boards(user.id) if b.repo == board.repo), board)
    try:
        diagram = await architecture(current)
    except BoardError:
        diagram = {}  # nobody drew it, or the canvas was deleted
    comments = await tracker_of(user, board).comments(issue.number)
    return prompt_for(board, issue, comments, diagram, together)


async def begin(
    user, board: Board, issue: Issue, task: Any, started, home: str = ""
) -> tuple[str, str]:
    """Start the agent on the issue. Returns the ids of the chat and of the reply. `home` is the chat
    that the ticket was made in."""
    prompt = await brief(user, board, issue, task, bool(home))
    await Machine(user, board).add_worktree(issue.number)
    if not home:
        return await start_chat(user, board, issue, task, prompt)
    # The chat can be waiting for this very answer: it is quiet only after that.
    await note(user, task.id, chat=home)
    started.set_result({"chat": home})
    return home, await work_at_home(user, board, issue, home, prompt)


async def ask_to_resolve(
    user, board: Board, issue: Issue, chat_id: str, conflict: Conflicts
) -> tuple[str, str]:
    """Let the agent resolve the conflicts with the base, in the chat of its work. Returns the ids of
    the chat and of the reply."""
    prompt = RESOLVE.format(base=board.base, why=conflict)
    return await ask_in_chat(user, board, issue, chat_id, prompt)


async def ask_in_chat(
    user, board: Board, issue: Issue, chat_id: str, prompt: str
) -> tuple[str, str]:
    """Ask the agent for more where it worked. Returns the ids of the chat and of the reply."""
    return chat_id, await ask_again(user, board, issue, chat_id, prompt)


async def work(
    user, board: Board, issue: Issue, task: Any, minutes: int, started, begun, asked: int = 0
) -> None:
    """One run of the agent, until the pull request is open or a person takes over. `begun` starts it.
    `started` is a future: it gets the chat's id, or why there is none. `asked` is how often the agent
    was asked to resolve conflicts already."""
    chat_id, problem = "", ""  # the chat, once the agent works in it
    limit = ""  # what the agent said when its account had no usage left
    beat = asyncio.create_task(heartbeat(user, task.id))
    try:
        chat_id, reply_id = await begun
        await note(user, task.id, chat=chat_id, alive=now())
        if not started.done():
            started.set_result({"chat": chat_id})
        while True:
            await wait_for_reply(user, board, issue.number, task.id, chat_id, reply_id, minutes)
            await note_files(user, board, issue.number, task.id)
            try:
                await submit(user, board, issue, await note(user, task.id))
                break
            except Conflicts as e:
                turn = await finished_turn(chat_id)
                # Without the text of the pull request, its answer to the conflict is a question.
                if asked == RESOLVES or (asked and not turn):
                    await note(user, task.id, turn=turn)  # the schedule must not submit it again
                    raise
                asked += 1
                _, reply_id = await ask_to_resolve(user, board, issue, chat_id, e)
    except UsageLimit as e:
        limit = str(e)
    except Exception as e:
        problem = str(e) or type(e).__name__
        if not isinstance(e, BoardError):
            log.exception("Repo Board: %s %s failed", board.repo, ref(issue.number))
    finally:
        beat.cancel()
        await asyncio.gather(beat, return_exceptions=True)
    try:
        if problem and chat_id:
            await stop_agent(chat_id)
        kept = (await note(user, task.id)).data[DATA_KEY]
        if problem and kept.get("pull"):
            await review(user, board, issue, task)  # only the label was missing
        elif limit:  # the issue stays in progress, and `recover` goes on with it
            await pause(user.id, await model_in(board, chat_id), limit)
            await note(user, task.id, alive=None, limited={"asked": asked}, error=limit)
        elif problem:
            await hand_over(user, board, issue, task, problem)
        else:
            await note(user, task.id, alive=None)  # a last sign of life can have come after it
    except Exception:
        log.exception("Repo Board: %s %s was not handed over", board.repo, ref(issue.number))
        with suppress(Exception):
            await note(user, task.id, alive=1)  # long ago: the next sync recovers it
    if not started.done():
        started.set_result({"error": problem})
    await redraw(user, board.folder_id)


def is_alive(task: Any) -> bool:
    """Whether a run of this card showed a sign of life of late."""
    return now() - (task.data[DATA_KEY].get("alive") or 0) <= LOST_AFTER


async def can_start(
    user, board: Board, shown: dict, number: Ticket | None, only_mine: bool
) -> tuple[list[Issue], str]:
    """The issues that an agent can start on, the oldest first, or why there is none."""
    if number is not None and number not in shown:
        return [], f"{ref(number)} is not an open issue of {board.repo}."
    issues = [shown[n][0] for n in ([number] if number is not None else sorted(shown, key=by_age))]
    ready = [issue for issue in issues if issue.own_column == "ready-for-agent"]
    if not ready:
        if number is not None:
            return [], f"{ref(number)} is in {issues[0].own_column}, not in ready-for-agent."
        return [], "No issue has the label ready-for-agent."
    if only_mine:
        ready = [issue for issue in ready if issue.mine]
        if not ready:
            what = f"{ref(number)} is not" if number is not None else "No ready issue is"
            return [], f"{what} assigned to you, and the board works only your issues."
    free = [issue for issue in ready if not issue.blocked]
    if not free:
        waits = ready[0]
        many = "an open issue" if waits.blocked == 1 else f"{waits.blocked} open issues"
        return [], f"{ref(waits.number)} waits for {many} that must be done first."
    return free, ""


async def start(user, board: Board, number: Ticket | None, asked_in: str = "") -> dict:
    """Start one issue, and answer when its chat is there. The run goes on without the caller. With
    WORK_ISSUES off, prepare the chats, and leave the start to the user. They can do that in the chat
    that the ticket was made in: `asked_in` is the chat that this call comes from."""
    settings = await plugin_stored_valves(WorkSettings, PLUGIN_ID)
    claim = f"start:{board.folder_id}"
    if not await plugin_claim(claim, 300):
        return {"not_started": "Another start is under way on this board."}
    try:
        for task in (await board_tasks(board.folder_id)).values():
            if task.data[DATA_KEY].get("offer"):  # the user can have started it a moment ago
                await go_on(user, board, task)
        shown = await sync_board(user, board)
        if settings.WORK_ISSUES:
            for issue, task in shown.values():
                if issue.column == "in-progress" and is_alive(task):
                    what = f"An agent works on {ref(issue.number)} already"
                    return {"not_started": f"{what}, and a board does one at a time."}
                if issue.column == "in-progress" and task.data[DATA_KEY].get("limited"):
                    what = f"{ref(issue.number)} goes on first: a usage limit stopped its agent."
                    return {"not_started": f"{what} {await paused(user.id, board.model)}".strip()}
        only_mine = board.only_mine and not settings.WORK_ANY_ISSUE
        issues, why = await can_start(user, board, shown, number, only_mine)
        if not issues:
            return {"not_started": why}
        homes = {i.number: await home_of(board, shown[i.number][1]) for i in issues}
        here = next((i for i in issues if (h := homes[i.number]) and h.id == asked_in), None)
        if not settings.WORK_ISSUES and not here:
            return await prepare(user, board, shown, issues, number is not None, homes)
        issue = here or issues[0]
        task, home = shown[issue.number][1], homes[issue.number]
        model = (agent_of(home, board) if home else "") or board.model
        if not here and (why := await paused(user.id, model)):  # in `here`, the user is at work
            return {"not_started": why}
        if task.data[DATA_KEY].get("offer"):
            await withdraw(user, board, task, worktree=False)
        try:
            await note(
                user,
                task.id,
                alive=now(),
                error=None,
                pull=None,
                chat=None,
                stop=None,
                files=None,
                turn=None,
                home=None,  # another try gets a chat of its own
                worked=True,
                **dict.fromkeys(("closed", "cleaned", "spent", "left", "limited")),
            )
            issue = await tracker_of(user, board).move(issue, "in-progress")
        except Exception as e:  # nothing started: say why on the card
            await note(user, task.id, alive=None, error=str(e) or type(e).__name__)
            raise
        task = await show_issue(user, board, issue, await note(user, task.id))
        started = asyncio.get_running_loop().create_future()
        home_id = home.id if home else ""
        begun = begin(user, board, issue, task, started, home_id)
        in_background(work(user, board, issue, task, settings.MAX_RUN_MINUTES, started, begun))
    finally:
        await plugin_unclaim(claim)  # from here on, the card says that the board is busy
    # Shielded: a chat that is stopped here must not stop the run.
    answer = await asyncio.shield(started)
    if "error" in answer:
        return {"issue": issue.number, **answer}
    done = {"issue": issue.number, "chat": f"/c/{answer['chat']}"}
    if answer["chat"] == asked_in:
        done["next"] = "The work starts in this chat after this turn. End the turn now."
    return done


async def prepare(
    user, board: Board, shown: dict, issues: list[Issue], asked: bool, homes: dict
) -> dict:
    """A chat for each of the issues, in which the user can start the agent. One that the user
    deleted stays away, unless they `asked` for it by its number."""
    chats, failed, new = {}, [], 0
    for issue in issues:
        task = shown[issue.number][1]
        kept = task.data[DATA_KEY]
        if homes[issue.number]:  # the user starts it there
            chats[str(issue.number)] = f"/c/{homes[issue.number].id}"
            continue
        try:
            there = await answered(task) is not None if kept.get("offer") else False
            if there:  # the machine can have restarted
                await set_directory(user, board, issue.number, kept["chat"])
            if there and (not issue.updated or kept.get("offered") != issue.updated):
                await renew_offer(user, issue, task, await brief(user, board, issue, task, True))
            if not there:
                if (kept.get("offer") and not asked) or new == OFFERS:
                    continue
                new += 1
                prompt = await brief(user, board, issue, task, True)
                kept = {"chat": await make_offer(user, board, issue, task, prompt)}
            chats[str(issue.number)] = f"/c/{kept['chat']}"
        except Exception as e:  # the others still get theirs
            log.warning("Repo Board: no chat for %s %s: %s", board.repo, ref(issue.number), e)
            failed.append(f"{ref(issue.number)}: {str(e) or type(e).__name__}")
    return {
        "waiting_for_you": chats,
        "next": "WORK_ISSUES is off, so no agent started. Open a chat, and answer start in it.",
        **({"error": "; ".join(failed)} if failed else {}),
    }
