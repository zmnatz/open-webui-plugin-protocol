# What the schedule and the event handlers have in common: they only call the plugin's own tool, as the
# board's owner, so that a step does the same from here and from a chat.

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

from owpp.lib import PLUGIN_ID, plugin_app, plugin_stored_valves

from shared.agent import last_message
from shared.boards import DATA_KEY, Board, WorkSettings, in_background, load_boards, now
from shared.cards import board_tasks, new_cards, note, own_column, waits_until
from shared.homes import model_in
from shared.limits import account, lift, limit_in, pause
from shared.owner import call_tool, owner_of

log = logging.getLogger(__name__)

READ_AGAIN = 3600  # seconds: no site sends a delivery again that got lost


def memory() -> Any:
    """What this process knows of each board, by folder. The server keeps it: every deploy replaces
    this module."""
    state = plugin_app().state
    if not hasattr(state, "banjo_walks"):
        state.banjo_walks = SimpleNamespace(locks={}, waiting=set(), read={})
    return state.banjo_walks


def read_anew() -> None:
    """The schedule reads all boards at its next turn, also those with a webhook."""
    memory().read.clear()


@asynccontextmanager
async def one_at_a_time(board: Board):
    """The schedule, a delivery and a chat can want the same steps at the same moment."""
    async with memory().locks.setdefault(board.folder_id, asyncio.Lock()):
        yield


async def board_in(folder_id: str):
    """The board that has this folder, and its owner, or None."""
    from open_webui.models.folders import Folders

    folder = await Folders.get_folder_by_id(folder_id)
    boards = await load_boards(folder.user_id) if folder else []
    board = next((b for b in boards if b.folder_id == folder_id), None)
    user = await owner_of(folder.user_id) if board else None
    return (board, user) if user else None


async def board_of(task_id: str, issue: bool = True):
    """The task, its board and the board's owner, or None when it is not a task of a board. With
    `issue`, only a task that has an issue counts."""
    from open_webui.models.tasks import Tasks

    task = await Tasks.get_task_by_id(task_id)
    if task is None or (issue and not ((task.data or {}).get(DATA_KEY) or {}).get("issue")):
        return None
    found = await board_in(task.folder_id) if task.folder_id else None
    return (task, *found) if found else None


async def run_step(user, board: Board, name: str, **arguments: Any) -> dict[str, Any]:
    source = {"type": "tool", "tool_id": PLUGIN_ID, "name": name}
    try:
        answer = await call_tool(user, source, repo=board.page, **arguments)
    except Exception as e:  # this function installs the tool, so something is wrong
        log.exception(
            "Banjo: %s of %s did not run. The tool %r must be installed and on, the "
            "board's owner must have access to it, and Open-WebUI's tool sandbox must be off",
            name,
            board.repo,
            PLUGIN_ID,
        )
        answer = {"error": f"The Banjo tool did not run: {e}"}
    if answer.get("error") or answer.get("comments_failed"):
        memory().read.pop(board.folder_id, None)  # the schedule tries again at its next turn
    if answer.get("error"):
        log.warning("Banjo: %s of %s: %s", name, board.repo, answer["error"])
    return answer


async def walk(user, board: Board) -> None:
    """The steps of the workflow that wait for nobody. When no issue can start, the tasks that are
    ready for an agent say why: nobody reads the log of a board that does nothing."""
    async with one_at_a_time(board):
        memory().waiting.discard(board.folder_id)  # what comes from here on needs another look
        memory().read[board.folder_id] = now()  # a step that fails takes this back
        answer = await run_step(user, board, "sync_board")
        columns = answer.get("columns") or {}
        if not answer.get("error"):
            followed = await run_step(user, board, "follow_pull_requests")
            if columns.get("blocked") and "done" in (followed.get("moved") or {}).values():
                # A merge can free the issues that waited for it.
                answer = await run_step(user, board, "sync_board")
                columns = answer.get("columns") or columns
            await run_step(user, board, "recover_lost_runs")
            await run_step(user, board, "submit_issue")
            if columns.get("ready-for-agent") and not answer.get("error"):
                # With WORK_ISSUES off, this only prepares the chats.
                answer = await run_step(user, board, "start_issue")
        problem = answer.get("error") or answer.get("not_started")
        for number, task in (await board_tasks(board.folder_id)).items():
            waits = own_column(task) == "ready-for-agent" and number != answer.get("issue")
            why = None if task.status == "blocked" else problem  # its column says it
            if waits and task.data[DATA_KEY].get("error") != why:
                await note(user, task.id, error=why)


async def look_here(user, board: Board) -> None:
    """The steps that need nothing from the repository's site, as long as there is nothing to do."""
    async with one_at_a_time(board):
        await run_step(user, board, "recover_lost_runs")
        await run_step(user, board, "submit_issue")


async def next_may_start(board: Board, last: int) -> bool:
    """Whether an agent waits for so long that the next issue may start, and did not yet at the `last`
    look at the board. Nothing on the site changes then, so no delivery tells it."""
    settings = await plugin_stored_valves(WorkSettings, PLUGIN_ID)
    if not settings.WORK_ISSUES:
        return False
    cards = [t for t in (await board_tasks(board.folder_id)).values() if t.status == "in-progress"]
    times = [waits_until(t, settings.WAIT_FOR_ANSWER_MINUTES) for t in cards]
    return any(at is not None and last <= at <= now() for at in times)


async def in_review(board: Board) -> list[Any]:
    """The tasks whose pull request is open."""
    cards = (await board_tasks(board.folder_id)).values()
    return [t for t in cards if t.status == "in-review" and t.data[DATA_KEY].get("pull")]


async def review_waits(board: Board) -> bool:
    """Whether a pull request that the owner has to review waits, such as for its checks."""
    cards = (await board_tasks(board.folder_id)).values()
    reviews = [r for t in cards for r in (t.data[DATA_KEY].get("reviews") or {}).values()]
    return any(review.get("waits") for review in reviews)


async def told_by_webhook(board: Board) -> bool:
    """Whether the schedule can leave the site alone: deliveries arrive, and the last look at all of
    the board was not long ago and left nothing to do."""
    if not board.hook_works or board.tracker:  # its issues are not on the site
        return False
    last = memory().read.get(board.folder_id, 0)
    if now() - last >= READ_AGAIN or await next_may_start(board, last):
        return False
    # No site reports each kind of check, and not that there are none.
    looks = [task.data[DATA_KEY].get("look") for task in await in_review(board)]
    if any(look and look["state"] != "ready" for look in looks):
        return False
    if await review_waits(board):
        return False
    for task in (await board_tasks(board.folder_id)).values():
        data = task.data[DATA_KEY]  # no delivery says that CI is done
        if task.status == "in-review" and data.get("low_stakes") and data.get("ci_wait"):
            return False
    return not await new_cards(board.folder_id)  # a task whose issue the site did not take


async def boards_of(user) -> list[Board]:
    """The user's boards. Who deletes the folder of a board deletes the board with it."""
    from open_webui.models.folders import Folders

    return [
        board
        for board in await load_boards(user.id)
        if await Folders.get_folder_by_id_and_user_id(board.folder_id, user.id)
    ]


async def resume(user, model: str = "") -> list[str] | None:
    """End the pause of this model's agent, or all pauses, and let the boards go on at once. Returns
    their repositories, or None when nothing was paused."""
    if not await lift(user.id, model):
        return None
    boards = [b for b in await boards_of(user) if not model or account(b.model) == account(model)]
    for board in boards:
        wake(user, board)
    return [board.repo for board in boards]


async def heed_limit(user, board: Board, chat_id: str) -> None:
    """What an answer in the chat of a task says about the usage limit: it is reached, or an agent
    that is paused works again."""
    last, model = await last_message(chat_id) or {}, await model_in(board, chat_id)
    if limit := limit_in(last):
        await pause(user.id, model, limit)
    elif last.get("role") == "assistant" and last.get("done") and not last.get("error"):
        await resume(user, model)


def wake(user, board: Board) -> None:
    """Walk the board now, in the background. However often this is called, one walk waits at most."""
    waiting = memory().waiting
    if board.folder_id not in waiting:
        waiting.add(board.folder_id)
        in_background(wake_up(user, board))


async def wake_up(user, board: Board) -> None:
    try:
        await walk(user, board)
    except Exception:
        read_anew()
        log.exception("Banjo: %s did not follow a change on its site", board.repo)
    finally:
        memory().waiting.discard(board.folder_id)
