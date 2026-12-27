# The function: its valves, and its handlers from events/.

from __future__ import annotations

from pydantic import Field

from owpp.lib import plugin_sync_minutes

from events.cards import Cards
from events.comments import Comments
from events.schedule import Schedule
from shared.boards import WorkSettings


class Event(Cards, Comments, Schedule):
    class Valves(WorkSettings):
        SYNC_INTERVAL_MINUTES: int = Field(
            default=plugin_sync_minutes(),
            description=(
                "How often to read the issues, in minutes. 0 reads them only at startup, on "
                "enable and when valves change. The default comes from REPO_BOARD_SYNC_MINUTES."
            ),
        )
