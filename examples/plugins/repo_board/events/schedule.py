# The schedule: every few minutes, the steps of the workflow for each board.

from __future__ import annotations

import logging

from owpp.lib import PluginScheduledSync, on

from shared.boards import DATA_KEY, Board, load_boards
from shared.cards import board_tasks, note
from shared.owner import owner_of
from shared.steps import run_step

log = logging.getLogger(__name__)


class Schedule(PluginScheduledSync):
    @on("function.updated", own=True)
    async def restart(self):
        """A deploy of new code. Without this, the schedule goes on with the old code until
        Open-WebUI restarts. The first run waits, so that the new tool is installed by then."""
        self._schedule()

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
        answer = await run_step(user, board, "sync_repo_board")
        ready = (answer.get("columns") or {}).get("ready-for-agent")
        if not answer.get("error"):
            await run_step(user, board, "follow_pull_requests")
            await run_step(user, board, "recover_lost_runs")
            await run_step(user, board, "submit_issue")
            if ready:  # with WORK_ISSUES off, this only prepares the chats
                answer = await run_step(user, board, "start_issue")
        problem = answer.get("error") or answer.get("not_started")
        for number, task in (await board_tasks(board.folder_id)).items():
            waits = task.status == "ready-for-agent" and number != answer.get("issue")
            if waits and task.data[DATA_KEY].get("error") != problem:
                await note(user, task.id, error=problem)
