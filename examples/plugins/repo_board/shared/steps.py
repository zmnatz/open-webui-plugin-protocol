# What the schedule and the event handlers have in common: they only call the plugin's own tool, as the
# board's owner, so that a step does the same from here and from a chat.

from __future__ import annotations

import logging
from typing import Any

from owpp.lib import PLUGIN_ID

from shared.boards import DATA_KEY, Board, load_boards
from shared.owner import call_tool, owner_of

log = logging.getLogger(__name__)


async def board_of(task_id: str, issue: bool = True):
    """The card, its board and the board's owner, or None when it is not a card of a board. With
    `issue`, only a card that has an issue counts."""
    from open_webui.models.folders import Folders
    from open_webui.models.tasks import Tasks

    task = await Tasks.get_task_by_id(task_id)
    if task is None or (issue and not ((task.data or {}).get(DATA_KEY) or {}).get("issue")):
        return None
    folder = await Folders.get_folder_by_id(task.folder_id)
    boards = await load_boards(folder.user_id) if folder else []
    board = next((b for b in boards if b.folder_id == task.folder_id), None)
    user = await owner_of(folder.user_id) if board else None
    return (task, board, user) if user else None


async def run_step(user, board: Board, name: str, **arguments: Any) -> dict[str, Any]:
    source = {"type": "tool", "tool_id": PLUGIN_ID, "name": name}
    try:
        answer = await call_tool(user, source, repo=board.repo, **arguments)
    except Exception as e:  # this function installs the tool, so something is wrong
        log.exception(
            "Repo Board: %s of %s did not run. The tool %r must be installed and on, the "
            "board's owner must have access to it, and Open-WebUI's tool sandbox must be off",
            name,
            board.repo,
            PLUGIN_ID,
        )
        return {"error": f"The Repo Board tool did not run: {e}"}
    if answer.get("error"):
        log.warning("Repo Board: %s of %s: %s", name, board.repo, answer["error"])
    return answer
