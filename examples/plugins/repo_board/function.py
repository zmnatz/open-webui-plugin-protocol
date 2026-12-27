# The schedule. It only calls the plugin's own tool, step by step and as each board's owner, so that
# a step does the same from here and from a chat.

from __future__ import annotations

import logging
from typing import Any

from pydantic import Field

from owpp.lib import PLUGIN_ID, PluginScheduledSync, on, plugin_sync_minutes

from shared import (
    DATA_KEY,
    Board,
    WorkSettings,
    board_tasks,
    call_tool,
    claimed,
    in_background,
    load_boards,
    moved_by_hand,
    note,
    owner_of,
    put_back,
)

log = logging.getLogger(__name__)


class Event(PluginScheduledSync):
    class Valves(WorkSettings):
        SYNC_INTERVAL_MINUTES: int = Field(
            default=plugin_sync_minutes(),
            description=(
                "How often to read the issues, in minutes. 0 reads them only at startup, on "
                "enable and when valves change. The default comes from REPO_BOARD_SYNC_MINUTES."
            ),
        )

    @on("function.updated", own=True)
    async def restart(self):
        """A deploy of new code. Without this, the schedule goes on with the old code until
        Open-WebUI restarts. The first run waits, so that the new tool is installed by then."""
        self._schedule()

    # Open-WebUI waits for these handlers while a person waits for their click. So the work goes on
    # in the background. Changes that the plugin makes itself send no events.

    @on("task.updated")
    async def card_changed(self, event):
        actor = ((event or {}).get("actor") or {}).get("id")
        in_background(self.follow_card(event["subject"]["id"], actor))

    @on("comment.created")
    async def comment_written(self, event):
        in_background(self.follow_comment(event["subject"]["id"]))

    async def board_of(self, task_id: str):
        """The card, its board and the board's owner, or None when it is no issue's card."""
        from open_webui.models.folders import Folders
        from open_webui.models.tasks import Tasks

        task = await Tasks.get_task_by_id(task_id)
        if task is None or not ((task.data or {}).get(DATA_KEY) or {}).get("issue"):
            return None
        folder = await Folders.get_folder_by_id(task.folder_id)
        boards = await load_boards(folder.user_id) if folder else []
        board = next((b for b in boards if b.folder_id == task.folder_id), None)
        user = await owner_of(folder.user_id) if board else None
        return (task, board, user) if user else None

    async def follow_card(self, task_id: str, actor: str | None) -> None:
        """A person moved a card: its issue gets the label of that column. Only the owner's moves
        count, because an agent then works as the owner. Another person's card goes back."""
        async with claimed(f"move:{task_id}"):  # two quick moves, one after the other
            found = await self.board_of(task_id)
            if not found or not moved_by_hand(found[0]):
                return
            task, board, user = found
            if actor != user.id:
                await put_back(user, task)
                return
            number = task.data[DATA_KEY]["issue"]
            answer = await self.step(user, board, "move_issue", issue=number, column=task.status)
            if answer.get("error"):
                await put_back(user, await note(user, task.id, error=answer["error"]))

    async def follow_comment(self, comment_id: str) -> None:
        """The owner wrote a comment on a card: it goes to the issue."""
        from open_webui.internal.db import get_async_db_context
        from open_webui.models.comments import Comment

        async with get_async_db_context() as db:
            comment = await db.get(Comment, comment_id)
        if comment is None or comment.resource_type != "task":
            return
        found = await self.board_of(comment.resource_id)
        if found and comment.user_id == found[2].id:
            task, board, user = found
            await self.step(user, board, "sync_issue_comments", issue=task.data[DATA_KEY]["issue"])

    async def sync(self):
        from open_webui.models.folders import Folders
        from open_webui.models.users import Users

        for person in (await Users.get_users())["users"]:
            boards = await load_boards(person.id)
            user = await owner_of(person.id) if boards else None
            if user is None:
                continue
            for board in boards:
                if not await Folders.get_folder_by_id_and_user_id(board.folder_id, user.id):
                    continue  # the user deleted the folder, and the board with it
                try:
                    await self.walk(user, board)
                except Exception:  # one board must not stop the others
                    log.exception("Repo Board: the schedule of %s failed", board.repo)

    async def walk(self, user, board: Board) -> None:
        """The steps of the workflow that wait for nobody. When no issue can start, the cards that
        are ready for an agent say why: nobody reads the log of a board that does nothing."""
        answer = await self.step(user, board, "sync_repo_board")
        ready = (answer.get("columns") or {}).get("ready-for-agent")
        if not answer.get("error"):
            await self.step(user, board, "follow_pull_requests")
            await self.step(user, board, "recover_lost_runs")
            if self.valves.WORK_ISSUES and ready:
                answer = await self.step(user, board, "start_issue")
        problem = answer.get("error")
        for number, task in (await board_tasks(board.folder_id)).items():
            waits = task.status == "ready-for-agent" and number != answer.get("issue")
            if waits and task.data[DATA_KEY].get("error") != problem:
                await note(user, task.id, error=problem)

    async def step(self, user, board: Board, name: str, **arguments: Any) -> dict[str, Any]:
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
