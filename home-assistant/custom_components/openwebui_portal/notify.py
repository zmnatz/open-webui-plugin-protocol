"""Show a message on top of a viewer's screen."""

from __future__ import annotations

from homeassistant.components.notify import NotifyEntity, NotifyEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PortalConfigEntry, pages
from .const import MESSAGE_SECONDS
from .entity import PortalEntity, async_add_per_viewer


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PortalConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the notify entities."""
    async_add_per_viewer(entry, async_add_entities, MessageNotify)


class MessageNotify(PortalEntity, NotifyEntity):
    """Shows a message for a few seconds."""

    key = "message"
    _attr_supported_features = NotifyEntityFeature.TITLE

    async def async_send_message(self, message: str, title: str | None = None) -> None:
        """Show the message."""
        await self.manager.client.async_overlay(
            self.viewer_id, pages.message_overlay(message, title), MESSAGE_SECONDS
        )
