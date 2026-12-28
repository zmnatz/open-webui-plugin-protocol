"""Clear a viewer."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PortalConfigEntry
from .entity import PortalEntity, async_add_per_viewer


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PortalConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the buttons."""
    async_add_per_viewer(entry, async_add_entities, ClearButton)


class ClearButton(PortalEntity, ButtonEntity):
    """Button that clears the screen."""

    key = "clear"

    async def async_press(self) -> None:
        """Clear the screen."""
        await self.manager.async_clear(self.viewer_id)
