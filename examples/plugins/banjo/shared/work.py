# An issue's way from ready-for-agent to done. Code moves the tasks, after it checked the facts. The
# agent only writes commits.

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable
from contextlib import suppress
from typing import Any

from owpp.lib import PLUGIN_ID, plugin_claim, plugin_stored_valves, plugin_unclaim

from shared.agent import (
    GO_ON,
    RESOLVE,
    finished_turn,
    last_message,
    last_reply,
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
from shared.cards import (
    board_tasks,
    is_alive,
    note,
    own_column,
    show_issue,
    waits_for_split,
    waits_until,
)
from shared.cleanup import tidy
from shared.diagram import architecture, map_work, note_files
from shared.features import open_features
from shared.forge import Forge
from shared.forges import forge_of
from shared.handoff import CHATS, TooLarge, hand_off, open_end, so_far, why_too_large
from shared.homes import agent_of, ask_again, home_of, model_in, work_at_home
from shared.limits import UsageLimit, limit_in, pause, paused
from shared.machine import Machine
from shared.merge import merge_low_stakes
from shared.needs import show_work
from shared.offers import BY_ANOTHER, answered, make_offer, renew_offer, withdraw
from shared.pulls import open_pull_request
from shared.reviews import (
    GAVE_UP,
    NOT_ALLOWED,
    NOT_TRUSTED,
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

OUTSIDE = ", or the query of the board does not find it in Jira."


STOPPED = "The agent was stopped with stop_issue."
OFFERS = 5  # new prepared chats in one step: each needs a worktree, and the others come next time
RESOLVES = 2  # how often the agent is asked to resolve conflicts, before a person must
HEARTBEAT = 30  # seconds between signs of life from a run
RUN_ENDED = {"alive": None, "waiting": None, "repairing": None, "limited": None}


async def heartbeat(user, task_id: str) -> None:
    """The sign of life of a run, also while it waits for a slow machine."""
    while True:
        await asyncio.sleep(HEARTBEAT)
        try:
            await note(user, task_id, alive=now())
        except Exception as e:  # the next one can arrive
            log.warning("Banjo: no sign of life for the task %s: %s", task_id, e)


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
        if (reply.get("error") or reply.get("done")) and (limit := limit_in(reply)):
            raise UsageLimit(limit)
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


async def hand_over(
    user, board: Board, issue: Issue, task: Any, why: str, large: bool = False
) -> str:
    """Stop, and leave the issue to a person. One that is too `large` needs to be broken down, unless it
    has a pull request already. The issue may be public, so it gets no details. Returns its column."""
    kept = (await note(user, task.id)).data[
        DATA_KEY
    ]  # as it is now: `task` can be from before the chat
    large = large and not kept.get("pull")
    column = "needs-info" if large else "ready-for-human"
    halted = {**await stopped(kept.get("chat"), why), "too_large": large or None}
    if not await finished_turn(kept.get("chat")):  # the schedule must not go on from a handoff
        halted["turn"] = (await last_reply(kept.get("chat"))).get("id")
    await note(user, task.id, waiting=None, **halted)
    tracker = tracker_of(user, board)
    moved = await tracker.move(issue, column)
    # Only now: until the label moved, `recover` tries again.
    task = await note(user, task.id, **RUN_ENDED, spent=True)  # its caches can go
    await show_issue(user, board, moved, task)
    text = "The agent stopped before this was done. A person needs to look at it."
    if large:
        text = "This issue is too large for one pull request. A person needs to break it down."
    try:
        await tracker.comment(issue.number, text)
    except BoardError as e:  # the label says it too
        log.warning("Banjo: no comment on %s %s: %s", board.repo, ref(issue.number), e)
    return column


async def follow_pull(user, board: Board, task: Any) -> str:
    """A merge finishes the issue, also when the base is not the default branch (a site closes an
    issue only for that one). The board merges a low-stakes one itself (shared/merge.py). A pull
    request closed without a merge goes back to a person. Returns the column that the issue moved
    to, or ""."""
    kept = task.data[DATA_KEY]
    submitting = task.status == "in-progress" and kept.get("alive")
    if not kept.get("pull") or submitting:
        return await tidy(user, board, task)
    pull = await forge_of(user, board).pull(kept["pull"])
    if pull.branch != board.branch(kept["issue"]):
        return await tidy(user, board, task)
    if pull.is_open:
        if kept.get("closed"):  # somebody opened it again
            task = await note(user, task.id, closed=None)
        if not await merge_low_stakes(user, board, task, pull):
            await tidy(user, board, task)
            if task.status != "in-review":
                return ""
            text = await follow_review(user, board, task, pull)
            return await repair(user, board, task, text) if text else ""
        pull = await forge_of(user, board).pull(kept["pull"])
    if not pull.merged and kept.get("closed") == kept["pull"]:  # it went to a person already
        return await tidy(user, board, task, pull)
    await withdraw_fix(user, task)
    tracker = tracker_of(user, board)
    issue = await tracker.issue(kept["issue"])
    if not pull.merged:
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
    agent starts, or it waits for the one that works on the board. This is only for an issue of a person who
    can merge. Otherwise the owner starts it in the
    chat. Returns the column that the issue moved to, or ""."""
    from open_webui.models.tasks import Tasks

    settings, kept = await plugin_stored_valves(WorkSettings, PLUGIN_ID), task.data[DATA_KEY]
    tries = kept.get("repairs") or 0
    not_yours = board.only_mine and not settings.WORK_ANY_ISSUE and not kept.get("mine")
    refused = not settings.WORK_ISSUES or not_yours or tries >= settings.MAX_REPAIRS
    about = (kept.get("author") or "", kept.get("features") or [])
    by_another = not refused and not await gives_work(forge_of(user, board), board, *about)
    if refused or by_another:
        if kept.get("repair_waits"):
            await note(user, task.id, repair_waits=None)
        why = GAVE_UP if tries else NOT_ALLOWED
        if not settings.WORK_ISSUES or not_yours:
            why = NOT_YOURS if settings.WORK_ISSUES else ""
        elif by_another:
            why = NOT_TRUSTED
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
        model = await model_in(board, task.data[DATA_KEY].get("chat"))
        waits = able and bool(
            busy(cards, settings.WAIT_FOR_ANSWER_MINUTES) or await paused(user.id, model)
        )
        if bool(task.data[DATA_KEY].get("repair_waits")) != waits:
            task = await note(user, task.id, repair_waits=waits or None)
        if waits or not able:
            return ""
        tracker = tracker_of(user, board)
        issue = await tracker.issue(task.data[DATA_KEY]["issue"])
        if issue.column != "in-review":  # it moved: the next sync shows where
            return ""
        fresh = dict.fromkeys(
            ("waiting", "error", "stop", "stopped_at", "spent", "left", "limited")
        )
        await note(user, task.id, alive=now(), repairing=True, **fresh)
        try:
            issue = await tracker.move(issue, "in-progress")
        except Exception as e:  # nothing started: say why on the task
            await note(user, task.id, **RUN_ENDED, error=str(e) or type(e).__name__)
            raise
        task = await show_issue(user, board, issue, await note(user, task.id, repairs=tries + 1))
        started = asyncio.get_running_loop().create_future()
        minutes = settings.MAX_RUN_MINUTES
        begun = begin_fix(user, board, issue, task, text)
        in_background(work(user, board, issue, task, minutes, started, begun))
    finally:
        await plugin_unclaim(claim)
    return "in-progress"


async def end_with_pull(user, board: Board, task: Any) -> str:
    """The pull request was merged or closed while the agent repaired it: nothing is left to submit.
    Returns the column that the issue moved to, or "" when the pull request is still open."""
    kept = task.data[DATA_KEY]
    if (await forge_of(user, board).pull(kept["pull"])).is_open:
        return ""
    turn = await finished_turn(kept.get("chat"))
    return await follow_pull(user, board, await note(user, task.id, **RUN_ENDED, turn=turn))


async def recover(user, board: Board, task: Any) -> str:
    """A run that a usage limit stopped goes on when the window is open again.

    A run without a sign of life died with its process. What it still had to do is done here: the
    label of an open pull request, the pull request of finished work, or a person takes over."""
    kept = task.data[DATA_KEY]
    if kept.get("limited"):
        return await go_on_after_limit(user, board, task)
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
            if moved := await finish(user, board, task):
                return moved
            why = "Open-WebUI stopped while the agent worked."
            if waiting:  # nobody can answer it any more
                what = "the answer to a question" if waiting["for"] == "question" else "an approval"
                why = f"Open-WebUI stopped while the agent waited for {what}: {waiting['what']}"
        except NotFinished as e:
            why = str(e)
        why = await question_in(kept.get("chat")) or why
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
        fresh = ("limited", "error", "stop", "stopped_at", "spent")
        going = {"alive": now(), **dict.fromkeys(fresh)}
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
    conflict with the base, a run of the board asks the agent to resolve that. When the agent did not
    finish, but handed over, a run of the board goes on in the next chat."""
    kept = task.data[DATA_KEY]
    how, reply = await open_end(kept.get("chat"))
    if how and reply != kept.get("turn"):
        return await pass_on(user, board, task, how)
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
            fresh = ("error", "stop", "spent", "limited")
            going = {"turn": turn, "alive": now(), **dict.fromkeys(fresh)}
            task = await show_issue(user, board, issue, await note(user, task.id, **going))
            begun = ask_to_resolve(user, board, issue, kept["chat"], e)
            await keep_working(user, board, issue, task, begun, asked=1)
            return "in-progress"
    except BoardError as e:
        # With the same work it fails again. After anything else, the next sync tries again.
        lacking = isinstance(e, NotFinished)
        tried = {"turn": turn} if lacking else {}
        asks = await question_in(kept.get("chat")) if lacking else ""
        why = await stopped(kept.get("chat"), asks or str(e))
        await note(user, task.id, **why, **tried)
        raise
    return "in-review" if issue.column != "in-review" else ""


async def pass_on(user, board: Board, task: Any, how: str) -> str:
    """The agent ended its chat with a handoff, or said that the issue is too large, and no run of the
    board saw it. Returns the column that the issue moved to, or ""."""
    kept = task.data[DATA_KEY]
    issue = await tracker_of(user, board).issue(kept["issue"])
    if issue.column != task.status:  # it moved: the next sync shows where
        return ""
    if how == "too_large":
        why = await why_too_large(kept["chat"])
        return await hand_over(user, board, issue, task, why, large=True)
    if why := await paused(user.id, await model_in(board, kept["chat"])):
        raise BoardError(why)  # the schedule tries again
    if issue.column != "in-progress":
        issue = await tracker_of(user, board).move(issue, "in-progress")
    going = {"alive": now(), **dict.fromkeys(("error", "stop", "stopped_at", "spent", "limited"))}
    task = await show_issue(user, board, issue, await note(user, task.id, **going))
    await keep_working(user, board, issue, task, next_chat(user, board, issue, task), asked=0)
    return "in-progress"


async def go_on(user, board: Board, task: Any) -> str:
    """What the user did in the chat of a task: they started the agent in a prepared chat, or the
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
    elif own_column(task) not in ("ready-for-human", "in-review") and not waits_for_split(task):
        return moved
    return await finish(user, board, task) or moved


async def each(user, board: Board, steps: dict[str, Any]) -> dict:
    """The answer of a step for each task of a column: the issues that moved, and to which column.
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
    await show_work(user, board.folder_id)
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
    branch, chat = board.branch(issue.number), task.data[DATA_KEY].get("chat")
    turn = await finished_turn(chat)
    await Machine(user, board).finished_work(issue.number)
    pull = await forge_of(user, board).find_pull(branch)
    if not pull:  # an open one keeps its base, whatever its issue is part of now
        # As it is now: a person can have made it part of a feature while the agent worked.
        current = await tracker_of(user, board).issue(issue.number)
        board = board.within(current.features)
    machine = Machine(user, board)
    if not pull:
        await machine.rebase(issue.number)
    head = await machine.finished_work(issue.number)  # a rebase makes new commits
    await machine.push(issue.number, replace=not pull)
    await map_work(user, board, issue.number, task)
    try:
        if not pull:
            pull = await open_pull_request(user, board, issue, branch, *await pull_text(chat))
    except Exception as e:
        raise BoardError(
            f"The commits are pushed to {branch}, but {board.site.title} did not open a "
            f"pull request: {e}"
        ) from e
    look = unlooked(head)  # before the task is in review: it does not need its owner yet
    task = await note(user, task.id, pull=pull, turn=turn, look=look, repairing=None)
    await review(user, board, issue, task)
    return pull


async def review(user, board: Board, issue: Issue, task: Any) -> None:
    """The pull request is open: the issue waits for its merge."""
    if issue.column != "in-review":
        issue = await tracker_of(user, board).move(issue, "in-review")
    # Only now: until the label moved, `recover` tries again.
    done = {**RUN_ENDED, "error": None, "spent": True}  # its caches can go
    task = await note(user, task.id, ci_wait=True, **done)
    await show_issue(user, board, issue, task)


async def brief(
    user, board: Board, issue: Issue, task: Any, together: bool = False, chat: int = 1
) -> str:
    """What the agent is asked, in the `chat`-th chat of the issue."""
    # What the user wrote on the task belongs to the work, too.
    await sync_comments(user, board, issue.number, task)
    current = next((b for b in await load_boards(user.id) if b.folder_id == board.folder_id), board)
    try:
        diagram = await architecture(current)
    except BoardError:
        diagram = {}  # nobody drew it, or the canvas was deleted
    comments = await tracker_of(user, board).comments(issue.number)
    board = board.within(issue.features)
    features = await open_features(user, board)
    return prompt_for(board, issue, comments, diagram, together, features, chat, CHATS)


async def begin(
    user, board: Board, issue: Issue, task: Any, started, home: str = ""
) -> tuple[str, str]:
    """Start the agent on the issue. Returns the ids of the chat and of the reply. `home` is the chat
    that the ticket was made in."""
    prompt = await brief(user, board, issue, task, bool(home))
    await Machine(user, board.within(issue.features)).add_worktree(issue.number)
    if not home:
        return await start_chat(user, board, issue, task, prompt)
    # The chat can be waiting for this very answer: it is quiet only after that.
    await note(user, task.id, chat=home)
    started.set_result({"chat": home})
    return home, await work_at_home(user, board, issue, home, prompt)


async def next_chat(user, board: Board, issue: Issue, task: Any) -> tuple[str, str]:
    """Go on with the work in a new chat of the task, from the handoff that the last one ended with.
    Returns the ids of the chat and of the reply."""
    chats, text = await hand_off(user, task)
    count = len(chats) + 1
    prompt = await brief(user, board, issue, task, chat=count)
    model = await model_in(board, chats[-1]["chat"])  # the user can have chosen another one there
    chat_id, reply_id = await start_chat(
        user,
        board.model_copy(update={"model": model}),
        issue,
        task,
        so_far(issue.number, chats, text) + prompt,
        f"{ref(issue.number)} {issue.title} ({count})",
    )
    await note(user, task.id, chat=chat_id, handoffs=chats)
    return chat_id, reply_id


async def begin_fix(user, board: Board, issue: Issue, task: Any, text: str) -> tuple[str, str]:
    """Ask the agent to change its open pull request, in the chat that the task has. Returns the ids of
    the chat and of the reply."""
    machine = Machine(user, board)
    if await machine.has_worktree(issue.number):  # an open pull request keeps its base
        await machine.make_folders(issue.number)
    else:
        await Machine(user, board.within(issue.features)).add_worktree(issue.number)
    return task.data[DATA_KEY]["chat"], await ask_fix(user, board, task, text)


async def ask_to_resolve(
    user, board: Board, issue: Issue, chat_id: str, conflict: Conflicts
) -> tuple[str, str]:
    """Let the agent resolve the conflicts with the base, in the chat of its work. Returns the ids of
    the chat and of the reply."""
    prompt = RESOLVE.format(base=conflict.target, why=conflict, rebase=conflict.command)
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
    asks = ""  # what the agent wants to know, if it stopped with a question
    limit = ""  # what the agent said when its account had no usage left
    large = False  # whether the agent recommends to break the issue down
    beat = asyncio.create_task(heartbeat(user, task.id))
    try:
        chat_id, reply_id = await begun
        await note(user, task.id, chat=chat_id, alive=now())
        if not started.done():
            started.set_result({"chat": chat_id})
        while True:
            await wait_for_reply(user, board, issue.number, task.id, chat_id, reply_id, minutes)
            await note_files(user, board, issue.number, task.id)
            asks = await question_in(chat_id)
            if asks and not await finished_turn(
                chat_id
            ):  # its commits, if any, are half of the work
                raise NotFinished(asks)
            task = await note(user, task.id)
            if task.data[DATA_KEY].get("repairing") and await end_with_pull(user, board, task):
                return await show_work(user, board.folder_id)
            how, _ = await open_end(chat_id)
            if how == "too_large":
                raise TooLarge(await why_too_large(chat_id))
            if how == "handoff":
                chat_id, reply_id = await next_chat(user, board, issue, task)
                continue
            try:
                await submit(user, board, issue, task)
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
        problem = (isinstance(e, NotFinished) and asks) or str(e) or type(e).__name__
        large = isinstance(e, TooLarge)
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
        elif limit:  # the issue stays in progress, and `recover` goes on with it
            await pause(user.id, await model_in(board, chat_id), limit)
            # It stays a repair, if it was one.
            halted = {**await stopped(chat_id, limit), "limited": {"asked": asked}}
            await note(user, task.id, alive=None, waiting=None, **halted)
        elif problem:
            await hand_over(user, board, issue, task, problem, large)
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
        # The issue's own column: somebody can have moved only the task.
        if (kept.get("column") or task.status) != "in-progress":
            continue
        if kept.get("limited"):
            return f"{ref(kept['issue'])} goes on first: a usage limit stopped its agent."
        if not is_alive(task):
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
        return (
            [],
            f"{ref(number)} is not an open issue of {board.repo}{OUTSIDE if board.jira else '.'}",
        )
    issues = [shown[n][0] for n in ([number] if number is not None else sorted(shown, key=by_age))]
    issues = [issue for issue in issues if not issue.outside]
    if number is not None and not issues:
        return [], f"{ref(number)} is not an open issue of {board.repo}{OUTSIDE}"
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


async def gives_work(forge: Forge, board: Board, author: str, features: list[str]) -> bool:
    """Whether an agent may start by itself on an issue of this author: only when they can merge into
    the branch that the work goes to. Another tracker does not know who can merge, and the board cannot
    ask it. Jira says only whether the author is a user of the site: without one, `author` is empty."""
    if board.elsewhere:
        return bool(board.tracker or author)
    try:
        branch = board.within(features).target
    except BoardError:  # the start itself says what is wrong with the label
        branch = board.base
    try:
        return await forge.may_give_work(author, branch)
    except BoardError as e:
        log.warning("Banjo: nobody knows whether %s may give work: %s", author, e)
        return False


async def split(user, board: Board, shown: dict, issues: list[Issue]) -> tuple[list, list]:
    """The issues on which an agent may start by itself, and those that the user has to start. The
    tasks of these say so."""
    forge, known, alone, by_hand = forge_of(user, board), {}, [], []
    for issue in issues:
        who = issue.author.lower(), *issue.features
        if who not in known:
            known[who] = await gives_work(forge, board, issue.author, issue.features)
        (alone if known[who] else by_hand).append(issue)
        task = shown[issue.number][1]
        if bool(task.data[DATA_KEY].get("by_hand")) == known[who]:
            await note(user, task.id, by_hand=None if known[who] else True)
    return alone, by_hand


async def start(user, board: Board, number: Ticket | None, asked_in: str = "") -> dict:
    """Start one issue, and answer when its chat is there. The run goes on without the caller. With
    WORK_ISSUES off, prepare the chats, and leave the start to the user. The same is true for an issue of
    a person who cannot merge, unless the user names it with `number`. They can do that in the chat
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
            return {"not_started": f"{why} {await paused(user.id, board.model)}".strip()}
        only_mine = board.only_mine and not settings.WORK_ANY_ISSUE
        issues, why = await can_start(user, board, shown, number, only_mine)
        if not issues:
            return {"not_started": why}
        homes = {i.number: await home_of(board, shown[i.number][1]) for i in issues}
        here = next((i for i in issues if (h := homes[i.number]) and h.id == asked_in), None)
        if not settings.WORK_ISSUES and not here:
            why = "WORK_ISSUES is off"
            return await prepare(user, board, shown, issues, number is not None, homes, why)
        if number is None and not here:
            issues, others = await split(user, board, shown, issues)
            if others:
                why = "The authors of these issues cannot merge into the repository, as far as Banjo sees"
                offered = await prepare(user, board, shown, others, False, homes, why, BY_ANOTHER)
                if not issues:
                    return offered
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
                waiting=None,
                error=None,
                pull=None,
                chat=None,
                stop=None,
                files=None,
                turn=None,
                look=None,
                fix=None,
                **dict.fromkeys(("repairing", "repairs", "repair_waits", "handoffs", "too_large")),
                by_hand=None,
                home=None,  # another try gets a chat of its own
                worked=True,
                **dict.fromkeys(("closed", "cleaned", "spent", "left", "stopped_at", "limited")),
            )
            issue = await tracker_of(user, board).move(issue, "in-progress")
        except Exception as e:  # nothing started: say why on the task
            await note(user, task.id, alive=None, error=str(e) or type(e).__name__)
            raise
        task = await show_issue(user, board, issue, await note(user, task.id))
        started = asyncio.get_running_loop().create_future()
        home_id = home.id if home else ""
        begun = begin(user, board, issue, task, started, home_id)
        in_background(work(user, board, issue, task, settings.MAX_RUN_MINUTES, started, begun))
        # After the run: a chat that is stopped here must not lose it.
        await show_work(user, board.folder_id)
    finally:
        await plugin_unclaim(claim)  # from here on, the task says that the board is busy
    # Shielded: a chat that is stopped here must not stop the run.
    answer = await asyncio.shield(started)
    if "error" in answer:
        return {"issue": issue.number, **answer}
    done = {"issue": issue.number, "chat": f"/c/{answer['chat']}"}
    if answer["chat"] == asked_in:
        done["next"] = "The work starts in this chat after this turn. End the turn now."
    return done


async def prepare(
    user,
    board: Board,
    shown: dict,
    issues: list[Issue],
    asked: bool,
    homes: dict,
    why: str,
    warning: str = "",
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
                await Machine(user, board.within(issue.features)).add_worktree(issue.number)
                await renew_offer(user, issue, task, await brief(user, board, issue, task, True))
            if not there:
                if (kept.get("offer") and not asked) or new == OFFERS:
                    continue
                new += 1
                prompt = await brief(user, board, issue, task, True)
                kept = {"chat": await make_offer(user, board, issue, task, prompt, warning)}
            chats[str(issue.number)] = f"/c/{kept['chat']}"
        except Exception as e:  # the others still get theirs
            log.warning("Banjo: no chat for %s %s: %s", board.repo, ref(issue.number), e)
            failed.append(f"{ref(issue.number)}: {str(e) or type(e).__name__}")
    await show_work(user, board.folder_id)
    return {
        "waiting_for_you": chats,
        "next": f"{why}, so no agent started. Open a chat, and answer start in it.",
        **({"error": "; ".join(failed)} if failed else {}),
    }
