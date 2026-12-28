"""Constants for the Open WebUI Portal integration."""

import logging
from datetime import timedelta

DOMAIN = "openwebui_portal"
LOGGER = logging.getLogger(__package__)

POLL_INTERVAL = timedelta(seconds=15)
# Pages warn that they are not live after three missed heartbeats.
HEARTBEAT = timedelta(seconds=60)
PUSH_COOLDOWN = 1.0
MESSAGE_SECONDS = 15
