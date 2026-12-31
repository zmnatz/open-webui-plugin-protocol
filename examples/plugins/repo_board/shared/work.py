# An issue's way from ready-for-agent to done. Code moves the cards, after it checked the facts. The
# agent only writes commits.

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable
from contextlib import suppress
from typing import Any

from owpp.lib import PLUGIN_ID, plugin_claim, plugin_stored_valves, plugin_unclaim

from shared.agent import (
    finished_turn,
    open_request,
    prompt_for,
    pull_text,
    question_in,
    set_directory,
    start_chat,
    stop_agent,
    stopped,
)
from shared.boards import (
    DATA_KEY,
    Board,
    BoardError,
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
from shared.cards import board_tasks, is_alive, note, show_issue, waits_until
from shared.cleanup import tidy
from shared.diagram import architecture, map_work, note_files
from shared.github import Pulls
from shared.homes import home_of, work_at_home
from shared.machine import Machine
from shared.needs import show_work
from shared.offers import answered, make_offer, renew_offer, withdraw
from shared.reviews import (
    GAVE_UP,
    NOT_ALLOWED,
    NOT_YOURS,
    ask_fix,
    can_ask,
    follow_review,
    offer_fix,
    unlooked,
    withdraw_fix,
)
from shared.sync import sync_board, sync_comments
from shared.tracker import tracker_of

log = logging.getLogger(__name__)


STOPPED = "The agent was stopped with stop_issue."
OFFERS = 5  # new prepared chats in one step: each needs a worktree, and the others come next time
HEARTBEAT = 30  # seconds between signs of life from a run
RUN_ENDED = {"alive": None, "waiting": None, "repairing": None}


async def heartbeat(user, task_id: str) -> None:
    """The sign of life of a run, also while it waits for a slow machine."""
    while True:
        await asyncio.sleep(HEARTBEAT)
        try:
            await note(user, task_id, alive=now())
        except Exception as e:  # the next one can arrive
            log.warning("Banjo: no sign of life for the card %s: %s", task_id, e)


async def wait_for_reply(
    user, board: Board, issue: Ticket, task_id: str, chat_id: str, reply_id: str, minutes: int
) -> None:
    """Returns when the agent finished its turn. While it waits for its user, the run stays as it is: the
    answer in the chat continues it, and the time until then does not count."""
    from open_webui.models.chats import Chats
    from open_webui.models.tasks import Tasks

    deadline, looked = now() + minutes * 60, 0
    request, since = "", 0  # what the agent waits for, and since when
    while True:
        task = await Tasks.get_task_by_id(task_id)
        if task is None or task.data[DATA_KEY].get("stop"):
            raise BoardError(STOPPED)
        reply = await Chats.get_message_by_id_and_message_id(chat_id, reply_id)
        if reply is None:
            raise BoardError("The chat was deleted.")
        if reply.get("error"):
            raise BoardError("The agent stopped with an error: see its chat.")
        if reply.get("done"):
            return
        waits = open_request(reply) or {"id": ""}
        if waits["id"] != request:
            if request:
                deadline += now() - since
            request, since = waits["id"], now()
            waiting = {k: waits[k] for k in ("for", "what")} | {"since": since} if request else None
            await note(user, task_id, waiting=waiting)
            await show_work(user, board.folder_id)
        if not request and now() > deadline:
            raise BoardError(f"The agent was not done after {minutes} minutes.")
        if now() - looked >= HEARTBEAT:
            looked = now()
            await note_files(user, board, issue, task_id)
        await asyncio.sleep(1)


async def hand_over(user, board: Board, issue: Issue, task: Any, why: str) -> None:
    """Stop, and leave the issue to a person. The issue may be public, so it gets no details."""
    kept = (await note(user, task.id)).data[
        DATA_KEY
    ]  # as it is now: `task` can be from before the chat
    await note(user, task.id, waiting=None, **await stopped(kept.get("chat"), why))
    tracker = tracker_of(user, board)
    moved = await tracker.move(issue, "ready-for-human")
    # Only now: until the label moved, `recover` tries again.
    task = await note(user, task.id, **RUN_ENDED, spent=True)  # its caches can go
    await show_issue(user, board, moved, task)
    text = "The agent stopped before this was done. A person needs to look at it."
    try:
        await tracker.comment(issue.number, text)
    except BoardError as e:  # the label says it too
        log.warning("Banjo: no comment on %s %s: %s", board.repo, ref(issue.number), e)


async def follow_pull(user, board: Board, task: Any) -> str:
    """A merge finishes the issue, also when the base is not the default branch (GitHub closes an
    issue only for that one). A pull request closed without a merge goes back to a person. Returns
    the column that the issue moved to, or ""."""
    kept = task.data[DATA_KEY]
    submitting = task.status == "in-progress" and kept.get("alive")
    if not kept.get("pull") or submitting:
        return await tidy(user, board, task)
    pull = await Pulls(user, board).read(kept["pull"])
    head = pull.get("head") or {}
    if head.get("ref") != board.branch(kept["issue"]):
        return await tidy(user, board, task)
    if (pull.get("state") or "") == "open":
        if kept.get("closed"):  # somebody opened it again
            task = await note(user, task.id, closed=None)
        await tidy(user, board, task)
        if task.status == "in-review" and (text := await follow_review(user, board, task, pull)):
            return await repair(user, board, task, text)
        return ""
    if not pull.get("merged") and kept.get("closed") == kept["pull"]:  # it went to a person already
        return await tidy(user, board, task, pull)
    await withdraw_fix(user, task)
    tracker = tracker_of(user, board)
    issue = await tracker.issue(kept["issue"])
    if not pull.get("merged"):
        task = await note(
            user,
            task.id,
            **await stopped(kept.get("chat"), "The pull request was closed without a merge."),
        )
        task = await show_issue(user, board, await tracker.move(issue, "ready-for-human"), task)
        # Only now: until the label moved, the next sync tries again.
        await tidy(user, board, await note(user, task.id, closed=kept["pull"]), pull)
        return "ready-for-human"
    task = await show_issue(user, board, await tracker.move(issue, "done"), task)
    await tidy(user, board, task, pull)
    return "done"


async def repair(user, board: Board, task: Any, text: str) -> str:
    """The open pull request needs a change, and `text` asks the agent for it. With WORK_ISSUES on, the
    agent starts, or it waits for the one that works on the board. Otherwise the owner starts it in the
    chat. Returns the column that the issue moved to, or ""."""
    from open_webui.models.tasks import Tasks

    settings, kept = await plugin_stored_valves(WorkSettings, PLUGIN_ID), task.data[DATA_KEY]
    tries = kept.get("repairs") or 0
    not_yours = board.only_mine and not settings.WORK_ANY_ISSUE and not kept.get("mine")
    if not settings.WORK_ISSUES or not_yours or tries >= settings.MAX_REPAIRS:
        if kept.get("repair_waits"):
            await note(user, task.id, repair_waits=None)
        why = GAVE_UP if tries else NOT_ALLOWED
        if not settings.WORK_ISSUES or not_yours:
            why = NOT_YOURS if settings.WORK_ISSUES else ""
        await offer_fix(user, board, task, text, why)
        return ""
    claim = f"start:{board.folder_id}"
    if not await plugin_claim(claim, 300):  # another start is under way: the next look tries again
        return ""
    try:
        task = await Tasks.get_task_by_id(task.id) or task  # it can have changed since
        if task.status != "in-review":
            return ""
        able = await can_ask(task, text)
        cards = (await board_tasks(board.folder_id)).values()
        waits = able and bool(busy(cards, settings.WAIT_FOR_ANSWER_MINUTES))
        if bool(task.data[DATA_KEY].get("repair_waits")) != waits:
            task = await note(user, task.id, repair_waits=waits or None)
        if waits or not able:
            return ""
        tracker = tracker_of(user, board)
        issue = await tracker.issue(task.data[DATA_KEY]["issue"])
        if issue.column != "in-review":  # it moved: the next sync shows where
            return ""
        fresh = dict.fromkeys(("waiting", "error", "stop", "stopped_at", "spent", "left"))
        await note(user, task.id, alive=now(), repairing=True, **fresh)
        try:
            issue = await tracker.move(issue, "in-progress")
        except Exception as e:  # nothing started: say why on the card
            await note(user, task.id, **RUN_ENDED, error=str(e) or type(e).__name__)
            raise
        task = await show_issue(user, board, issue, await note(user, task.id, repairs=tries + 1))
        started = asyncio.get_running_loop().create_future()
        minutes = settings.MAX_RUN_MINUTES
        in_background(work(user, board, issue, task, minutes, started, fix=text))
    finally:
        await plugin_unclaim(claim)
    return "in-progress"


async def end_with_pull(user, board: Board, task: Any) -> str:
    """The pull request was merged or closed while the agent repaired it: nothing is left to submit.
    Returns the column that the issue moved to, or "" when the pull request is still open."""
    kept = task.data[DATA_KEY]
    if (await Pulls(user, board).read(kept["pull"])).get("state") == "open":
        return ""
    turn = await finished_turn(kept.get("chat"))
    return await follow_pull(user, board, await note(user, task.id, **RUN_ENDED, turn=turn))


async def recover(user, board: Board, task: Any) -> str:
    """A run without a sign of life died with its process. What it still had to do is done here: the
    label of an open pull request, the pull request of finished work, or a person takes over."""
    kept = task.data[DATA_KEY]
    if not kept.get("alive") or is_alive(task):
        return ""
    if kept.get("repairing") and (moved := await end_with_pull(user, board, task)):
        return moved
    issue = await tracker_of(user, board).issue(kept["issue"])
    if kept.get("pull") and not kept.get("repairing"):
        await review(user, board, issue, task)
        return "in-review"
    waiting = kept.get("waiting")
    # It could not hand over. While the agent waits, an error is about something else: a refused move.
    why = "" if waiting else kept.get("error")
    if not why:
        try:
            if await finish(user, board, task):
                return "in-review"
            why = "Open-WebUI stopped while the agent worked."
            if waiting:  # nobody can answer it any more
                what = "the answer to a question" if waiting["for"] == "question" else "an approval"
                why = f"Open-WebUI stopped while the agent waited for {what}: {waiting['what']}"
        except NotFinished as e:
            why = str(e)
        why = await question_in(kept.get("chat")) or why
    await hand_over(user, board, issue, task, why)
    return "ready-for-human"


async def finish(user, board: Board, task: Any) -> str:
    """The agent finished the work in a later turn of its chat: after a person answered it, or while
    the pull request is in review. Its commits go to the pull request, once for each turn."""
    kept = task.data[DATA_KEY]
    turn = await finished_turn(kept.get("chat"))
    if not turn or turn == kept.get("turn"):
        return ""
    issue = await tracker_of(user, board).issue(kept["issue"])
    if issue.column != task.status:  # it moved: the next sync shows where
        return ""
    try:
        await submit(user, board, issue, task)
    except BoardError as e:
        # With the same work it fails again. After anything else, the next sync tries again.
        lacking = isinstance(e, NotFinished)
        tried = {"turn": turn} if lacking else {}
        asks = await question_in(kept.get("chat")) if lacking else ""
        why = await stopped(kept.get("chat"), asks or str(e))
        await note(user, task.id, **why, **tried)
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
        ready = task.status == "ready-for-agent"
        if not await answered(task):
            if not ready:
                await withdraw(user, board, task)
            return ""
        if ready:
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
    elif task.status not in ("ready-for-human", "in-review"):
        return moved
    return await finish(user, board, task) or moved


async def each(user, board: Board, steps: dict[str, Any]) -> dict:
    """The answer of a step for each card of a column: the issues that moved, and to which column.
    One that fails does not stop the others."""
    moved, failed = {}, []
    for number, task in (await board_tasks(board.folder_id)).items():
        if task.status in steps:
            try:
                to = await steps[task.status](user, board, task)
            except Exception as e:
                failed.append(f"{ref(number)}: {str(e) or type(e).__name__}")
                continue
            if to:
                moved[number] = to
    await show_work(user, board.folder_id)
    return {"moved": moved, **({"error": "; ".join(failed)} if failed else {})}


async def submit(user, board: Board, issue: Issue, task: Any) -> int:
    """The work in the issue's worktree becomes a pull request, or goes to the one that is open.
    Refuses work that is not committed. Each step can be done again."""
    machine, chat = Machine(user, board), task.data[DATA_KEY].get("chat")
    turn = await finished_turn(chat)
    head = await machine.finished_work(issue.number)
    await machine.push(issue.number)
    await map_work(user, board, issue.number, task)
    try:
        title, text = await pull_text(chat)
        pull = await Pulls(user, board).open(issue, board.branch(issue.number), title, text)
    except Exception as e:
        raise BoardError(
            f"The commits are pushed to {board.branch(issue.number)}, but GitHub did not "
            f"open a pull request: {e}"
        ) from e
    look = unlooked(head)  # before the card is in review: it does not need its owner yet
    task = await note(user, task.id, pull=pull, turn=turn, look=look, repairing=None)
    await review(user, board, issue, task)
    return pull


async def review(user, board: Board, issue: Issue, task: Any) -> None:
    """The pull request is open: the issue waits for its merge."""
    if issue.column != "in-review":
        issue = await tracker_of(user, board).move(issue, "in-review")
    # Only now: until the label moved, `recover` tries again.
    task = await note(user, task.id, **RUN_ENDED, error=None, spent=True)  # its caches can go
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


async def work(
    user,
    board: Board,
    issue: Issue,
    task: Any,
    minutes: int,
    started,
    home: str = "",
    fix: str = "",
) -> None:
    """One issue, from its worktree to its pull request. `started` is a future: it gets the chat's
    id, or why there is none. `home` is the chat that the ticket was made in.
    `fix` is what the agent has to change in its open pull request, in the chat that the card has."""
    machine = Machine(user, board)
    chat_id, problem = "", ""  # the chat, once the agent works in it
    asks = ""  # what the agent wants to know, if it stopped with a question
    beat = asyncio.create_task(heartbeat(user, task.id))
    try:
        prompt = "" if fix else await brief(user, board, issue, task, bool(home))
        await machine.add_worktree(issue.number)
        if fix:
            reply_id = await ask_fix(user, board, task, fix)
            chat_id = task.data[DATA_KEY]["chat"]
        elif home:
            # The chat can be waiting for this very answer: it is quiet only after that.
            await note(user, task.id, chat=home)
            started.set_result({"chat": home})
            reply_id = await work_at_home(user, board, issue, home, prompt)
            chat_id = home
        else:
            chat_id, reply_id = await start_chat(user, board, issue, task, prompt)
        await note(user, task.id, chat=chat_id, alive=now())
        if not home:
            started.set_result({"chat": chat_id})
        await wait_for_reply(user, board, issue.number, task.id, chat_id, reply_id, minutes)
        await note_files(user, board, issue.number, task.id)
        asks = await question_in(chat_id)
        if asks and not await finished_turn(chat_id):  # its commits, if any, are half of the work
            raise NotFinished(asks)
        if fix and await end_with_pull(user, board, await note(user, task.id)):
            return await show_work(user, board.folder_id)
        await submit(user, board, issue, await note(user, task.id))
    except Exception as e:
        problem = (isinstance(e, NotFinished) and asks) or str(e) or type(e).__name__
        if not isinstance(e, BoardError):
            log.exception("Banjo: %s %s failed", board.repo, ref(issue.number))
    finally:
        beat.cancel()
        await asyncio.gather(beat, return_exceptions=True)
    try:
        if problem and chat_id:
            await stop_agent(chat_id)
        task = await note(user, task.id)
        kept = task.data[DATA_KEY]
        repairing = bool(kept.get("repairing"))
        if repairing and await end_with_pull(user, board, task):
            pass  # it is over, whatever the problem was
        elif problem and kept.get("pull") and not repairing:
            await review(user, board, issue, task)  # only the label was missing
        elif problem:
            await hand_over(user, board, issue, task, problem)
        else:
            await note(user, task.id, **RUN_ENDED)  # a last sign of life can have come after it
    except Exception:
        log.exception("Banjo: %s %s was not handed over", board.repo, ref(issue.number))
        with suppress(Exception):
            await note(user, task.id, alive=1)  # long ago: the next sync recovers it
    if not started.done():
        started.set_result({"error": problem})
    await show_work(user, board.folder_id)


def busy(cards: Iterable[Any], minutes: int) -> str:
    """Why no other agent can start on the board, or "". An agent that waits for its user holds the
    board only for so many minutes."""
    for task in cards:
        kept = task.data[DATA_KEY]
        # The issue's own column: somebody can have moved only the card.
        if (kept.get("column") or task.status) != "in-progress" or not is_alive(task):
            continue
        until = waits_until(task, minutes)
        if until is None:
            what = f"An agent works on {ref(kept['issue'])} already"
            return f"{what}, and a board does one at a time."
        if now() < until:
            what = f"The agent of {ref(kept['issue'])} waits for you: answer in its chat"
            return f"{what}. The next issue starts {minutes} minutes after it asked."
    return ""


async def can_start(
    user, board: Board, shown: dict, number: Ticket | None, only_mine: bool
) -> tuple[list[Issue], str]:
    """The issues that an agent can start on, the oldest first, or why there is none."""
    if number is not None and number not in shown:
        return [], f"{ref(number)} is not an open issue of {board.repo}."
    issues = [shown[n][0] for n in ([number] if number is not None else sorted(shown, key=by_age))]
    ready = [issue for issue in issues if issue.column == "ready-for-agent"]
    if not ready:
        if number is not None:
            return [], f"{ref(number)} is in {issues[0].column}, not in ready-for-agent."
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
        cards = [task for _, task in shown.values()]
        if settings.WORK_ISSUES and (why := busy(cards, settings.WAIT_FOR_ANSWER_MINUTES)):
            return {"not_started": why}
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
        if task.data[DATA_KEY].get("offer"):
            await withdraw(user, board, task, worktree=False)
        try:
            await note(
                user,
                task.id,
                alive=now(),
                waiting=None,
                error=None,
                pull=None,
                chat=None,
                stop=None,
                files=None,
                turn=None,
                look=None,
                fix=None,
                **dict.fromkeys(("repairing", "repairs", "repair_waits")),
                home=None,  # another try gets a chat of its own
                worked=True,
                **dict.fromkeys(("closed", "cleaned", "spent", "left", "stopped_at")),
            )
            issue = await tracker_of(user, board).move(issue, "in-progress")
        except Exception as e:  # nothing started: say why on the card
            await note(user, task.id, alive=None, error=str(e) or type(e).__name__)
            raise
        task = await show_issue(user, board, issue, await note(user, task.id))
        started = asyncio.get_running_loop().create_future()
        home_id = home.id if home else ""
        in_background(work(user, board, issue, task, settings.MAX_RUN_MINUTES, started, home_id))
        # After the run: a chat that is stopped here must not lose it.
        await show_work(user, board.folder_id)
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
            log.warning("Banjo: no chat for %s %s: %s", board.repo, ref(issue.number), e)
            failed.append(f"{ref(issue.number)}: {str(e) or type(e).__name__}")
    await show_work(user, board.folder_id)
    return {
        "waiting_for_you": chats,
        "next": "WORK_ISSUES is off, so no agent started. Open a chat, and answer start in it.",
        **({"error": "; ".join(failed)} if failed else {}),
    }
