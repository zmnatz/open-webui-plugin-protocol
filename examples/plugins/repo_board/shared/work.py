# An issue's way from ready-for-agent to done. Code moves the cards, after it checked the facts. The
# agent only writes commits.

from __future__ import annotations

import asyncio
import logging
from typing import Any

from owpp.lib import PLUGIN_ID, plugin_claim, plugin_stored_valves, plugin_unclaim

from shared.agent import prompt_for, pull_text, start_chat, stop_agent
from shared.boards import (
    DATA_KEY,
    LOST_AFTER,
    Board,
    BoardError,
    Issue,
    Ticket,
    WorkSettings,
    by_age,
    in_background,
    load_boards,
    now,
    ref,
)
from shared.cards import board_tasks, note, show_issue
from shared.diagram import architecture, map_work, note_files, redraw
from shared.github import Pulls
from shared.machine import Machine
from shared.sync import sync_board, sync_comments
from shared.tracker import tracker_of

log = logging.getLogger(__name__)


STOPPED = "The agent was stopped with stop_issue."
HEARTBEAT = 30  # seconds between signs of life from a run


async def wait_for_reply(
    user, board: Board, issue: Ticket, task_id: str, chat_id: str, reply_id: str, minutes: int
) -> None:
    """Returns when the agent finished its turn."""
    from open_webui.models.chats import Chats
    from open_webui.models.tasks import Tasks
    from open_webui.utils.session_records import has_pending_tool_approval

    deadline, beat = now() + minutes * 60, 0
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
        if has_pending_tool_approval(reply.get("output") or []):
            raise BoardError("The agent needs an approval: see its chat.")
        if now() > deadline:
            raise BoardError(f"The agent was not done after {minutes} minutes.")
        if now() - beat >= HEARTBEAT:
            beat = now()
            await note(user, task_id, alive=beat)
            await note_files(user, board, issue, task_id)
        await asyncio.sleep(1)


async def hand_over(user, board: Board, issue: Issue, task: Any, why: str) -> None:
    """Stop, and leave the issue to a person. The issue may be public, so it gets no details."""
    await note(user, task.id, error=why)
    tracker = tracker_of(user, board)
    moved = await tracker.move(issue, "ready-for-human")
    await note(
        user, task.id, alive=None
    )  # only now: until the label moved, the next sync tries again
    await show_issue(user, board, moved, task)
    await tracker.comment(
        issue.number, "The agent stopped before this was done. A person needs to look at it."
    )


async def follow_pull(user, board: Board, task: Any) -> str:
    """A merge finishes the issue, also when the base is not the default branch (GitHub closes an
    issue only for that one). A pull request closed without a merge goes back to a person. Returns
    the column that the issue moved to, or ""."""
    kept = task.data[DATA_KEY]
    if not kept.get("pull"):
        return ""
    tracker = tracker_of(user, board)
    pull = await Pulls(user, board).read(kept["pull"])
    head = pull.get("head") or {}
    if head.get("ref") != board.branch(kept["issue"]) or (pull.get("state") or "") == "open":
        return ""
    issue = await tracker.issue(kept["issue"])
    if not pull.get("merged"):
        task = await note(user, task.id, error="The pull request was closed without a merge.")
        await show_issue(user, board, await tracker.move(issue, "ready-for-human"), task)
        return "ready-for-human"
    task = await show_issue(user, board, await tracker.move(issue, "done"), task)
    await tidy(user, board, task, pull)
    return "done"


async def tidy(user, board: Board, task: Any, pull: dict | None = None) -> str:
    """Remove the worktree and the branch of a finished issue, once its pull request is merged. GitHub
    can close the issue at the merge, and then its card is done before the plugin saw the merge."""
    kept = task.data[DATA_KEY]
    if not kept.get("pull") or kept.get("tidied") == kept["pull"]:
        return ""
    pull = pull or await Pulls(user, board).read(kept["pull"])
    if (pull.get("state") or "") == "open":
        return ""
    head = pull.get("head") or {}
    machine, issue = Machine(user, board), kept["issue"]
    try:
        ours = pull.get("merged") and head.get("ref") == board.branch(issue)
        there = ours and await machine.has_worktree(issue)
    except BoardError as e:  # the machine is off, for example: the next sync tries again
        log.info("Repo Board: %s#%s is not tidied up yet: %s", board.repo, issue, e)
        return ""
    try:
        if there:
            await machine.remove_worktree(issue, head.get("sha") or "")
    except BoardError as e:
        log.warning("Repo Board: kept the worktree of %s#%s: %s", board.repo, issue, e)
    await note(user, task.id, tidied=kept["pull"])
    return ""


async def recover(user, board: Board, task: Any) -> str:
    """A run without a sign of life died with its process. A person takes over."""
    if not task.data[DATA_KEY].get("alive") or is_alive(task):
        return ""
    issue = await tracker_of(user, board).issue(task.data[DATA_KEY]["issue"])
    await hand_over(user, board, issue, task, "Open-WebUI stopped while the agent worked.")
    return "ready-for-human"


async def each(board: Board, column: str, step, user) -> dict:
    """The answer of a step for each card of a column: the issues that moved, and to which column.
    One that fails does not stop the others."""
    moved, failed = {}, []
    for number, task in (await board_tasks(board.folder_id)).items():
        if task.status == column:
            try:
                to = await step(task)
            except Exception as e:
                failed.append(f"{ref(number)}: {str(e) or type(e).__name__}")
                continue
            if to:
                moved[number] = to
    if moved:
        await redraw(user, board.folder_id)
    return {"moved": moved, **({"error": "; ".join(failed)} if failed else {})}


async def submit(user, board: Board, issue: Issue, task: Any) -> int:
    """The work in the issue's worktree becomes a pull request. Refuses work that is not committed."""
    tracker, machine = tracker_of(user, board), Machine(user, board)
    await machine.finished_work(issue.number)
    await machine.push(issue.number)
    await map_work(user, board, issue.number, task)
    try:
        title, text = await pull_text(task.data[DATA_KEY].get("chat"))
        pull = await Pulls(user, board).open(issue, board.branch(issue.number), title, text)
    except Exception as e:
        raise BoardError(
            f"The commits are pushed to {board.branch(issue.number)}, but GitHub did not "
            f"open a pull request: {e}"
        ) from e
    task = await note(user, task.id, pull=pull, alive=None, error=None)
    await show_issue(user, board, await tracker.move(issue, "in-review"), task)
    return pull


async def work(user, board: Board, issue: Issue, task: Any, minutes: int, started) -> None:
    """One issue, from its worktree to its pull request. `started` is a future: it gets the chat's
    id, or why there is none."""
    tracker, machine = tracker_of(user, board), Machine(user, board)
    chat_id = ""
    try:
        # What the user wrote on the card belongs to the task, too.
        await sync_comments(user, board, issue.number, task)
        current = next((b for b in await load_boards(user.id) if b.repo == board.repo), board)
        try:
            diagram = await architecture(current)
        except BoardError:
            diagram = {}  # nobody drew it, or the canvas was deleted
        prompt = prompt_for(board, issue, await tracker.comments(issue.number), diagram)
        await machine.add_worktree(issue.number)
        chat_id, reply_id = await start_chat(user, board, issue, task, prompt)
        await note(user, task.id, chat=chat_id, alive=now())
        started.set_result({"chat": chat_id})
        await wait_for_reply(user, board, issue.number, task.id, chat_id, reply_id, minutes)
        await note_files(user, board, issue.number, task.id)
        await submit(user, board, issue, await note(user, task.id))
    except Exception as e:
        if not isinstance(e, BoardError):
            log.exception("Repo Board: %s#%s failed", board.repo, issue.number)
        try:
            if chat_id:
                await stop_agent(chat_id)
            await hand_over(user, board, issue, task, str(e) or type(e).__name__)
        except Exception:
            log.exception("Repo Board: %s#%s was not handed over", board.repo, issue.number)
        if not started.done():
            started.set_result({"error": str(e) or type(e).__name__})
    await redraw(user, board.folder_id)


def is_alive(task: Any) -> bool:
    """Whether a run of this card showed a sign of life of late."""
    return now() - (task.data[DATA_KEY].get("alive") or 0) <= LOST_AFTER


async def pick(user, board: Board, shown: dict, number: Ticket | None) -> tuple[Issue | None, str]:
    """The issue to start, or why none can."""
    for issue, task in shown.values():
        if issue.column == "in-progress" and is_alive(task):
            return (
                None,
                f"An agent works on {ref(issue.number)} already, and a board does one at a time.",
            )
    if number is not None and number not in shown:
        return None, f"{ref(number)} is not an open issue of {board.repo}."
    issues = [shown[n][0] for n in ([number] if number is not None else sorted(shown, key=by_age))]
    ready = [issue for issue in issues if issue.column == "ready-for-agent"]
    if not ready:
        if number is not None:
            return None, f"{ref(number)} is in {issues[0].column}, not in ready-for-agent."
        return None, "No issue has the label ready-for-agent."
    tracker = tracker_of(user, board)
    if board.only_mine:
        ready = await tracker.mine(ready)
        if not ready:
            what = f"{ref(number)} is not" if number is not None else "No ready issue is"
            return None, f"{what} assigned to you, and the board works only their issues."
    return ready[0], ""


async def start(user, board: Board, number: Ticket | None) -> dict:
    """Start one issue, and answer when its chat is there. The run goes on without the caller."""
    settings = await plugin_stored_valves(WorkSettings, PLUGIN_ID)
    if not settings.WORK_ISSUES:
        return {"not_started": "An admin must turn on WORK_ISSUES in the Repo Board function."}
    claim = f"start:{board.folder_id}"
    if not await plugin_claim(claim, 300):
        return {"not_started": "Another start is under way on this board."}
    try:
        shown = await sync_board(user, board)
        issue, why = await pick(user, board, shown, number)
        if issue is None:
            return {"not_started": why}
        task = shown[issue.number][1]
        try:
            await note(
                user, task.id, alive=now(), error=None, pull=None, chat=None, stop=None, files=None
            )
            issue = await tracker_of(user, board).move(issue, "in-progress")
        except Exception as e:  # nothing started: say why on the card
            await note(user, task.id, alive=None, error=str(e) or type(e).__name__)
            raise
        task = await show_issue(user, board, issue, await note(user, task.id))
        started = asyncio.get_running_loop().create_future()
        in_background(work(user, board, issue, task, settings.MAX_RUN_MINUTES, started))
    finally:
        await plugin_unclaim(claim)  # from here on, the card says that the board is busy
    # Shielded: a chat that is stopped here must not stop the run.
    answer = await asyncio.shield(started)
    if "error" in answer:
        return {"issue": issue.number, **answer}
    return {"issue": issue.number, "chat": f"/c/{answer['chat']}"}
