# The function: its valves, and its handlers from events/.

from __future__ import annotations

from pydantic import Field

from owpp.lib import plugin_sync_minutes

from events.cards import Cards
from events.chats import ChatTurns
from events.comments import Comments
from events.schedule import Schedule
from events.webhooks import Webhooks
from shared.boards import WorkSettings


# Handlers of one event run from the last class to the first: the webhooks' route is there before the
# first sync, which can take a while.
class Event(Cards, ChatTurns, Comments, Schedule, Webhooks):
    class Valves(WorkSettings):
        SYNC_INTERVAL_MINUTES: int = Field(
            default=plugin_sync_minutes(),
            description=(
                "How often to read the issues, in minutes. A board with a webhook reads them when "
                "GitHub says that something changed, and once an hour. 0 reads them only at "
                "startup, on enable and when valves change. The default comes from "
                "REPO_BOARD_SYNC_MINUTES."
            ),
        )
