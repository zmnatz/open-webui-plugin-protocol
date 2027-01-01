# The schedule: every few minutes, the steps of the workflow for each board. It does not read the issues
# of a board that a webhook tells about its changes (events/webhooks.py), except once an hour.

from __future__ import annotations

import logging

from owpp.lib import PluginScheduledSync, on

from shared.boards import boards_of, load_boards
from shared.hooks import check
from shared.limits import lift
from shared.owner import owner_of
from shared.portal import refresh_dashboard
from shared.steps import look_here, read_anew, told_by_webhook, walk

log = logging.getLogger(__name__)


class Schedule(PluginScheduledSync):
    @on("function.updated", own=True)
    async def restart(self):
        """A deploy of new code. Without this, the schedule goes on with the old code until
        Open-WebUI restarts. The first run waits, so that the new tool is installed by then. It reads
        all boards, because the new code can have other columns."""
        read_anew()
        self._schedule()

    async def sync(self):
        from open_webui.models.users import Users

        for person in (await Users.get_users())["users"]:
            kept = await load_boards(person.id)
            user = await owner_of(person.id) if kept else None
            if user is None:
                continue
            # The ready issues waited for the end of a usage limit, and no delivery tells about that.
            if await lift(user.id, over=True):
                read_anew()
            boards = await boards_of(user)
            for board in boards:
                try:
                    if await told_by_webhook(board):
                        await look_here(user, board)
                    else:
                        await walk(user, board)
                        await check(user, board)
                except Exception:  # one board must not stop the others
                    read_anew()
                    log.exception("Banjo: the schedule of %s failed", board.repo)
            if len(boards) < len(kept):  # a deleted board has no step that takes it off the screen
                await refresh_dashboard(user)
