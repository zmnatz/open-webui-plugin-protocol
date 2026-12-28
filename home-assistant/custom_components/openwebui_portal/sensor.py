"""Which dashboard a viewer shows."""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PortalConfigEntry
from .entity import PortalEntity, async_add_per_viewer


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PortalConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""
    async_add_per_viewer(entry, async_add_entities, DashboardSensor)


class DashboardSensor(PortalEntity, SensorEntity):
    """The dashboard this integration put on screen, unknown when it is not ours."""

    key = "dashboard"

    @property
    def native_value(self) -> str | None:
        """Return the dashboard's name."""
        dashboard = self.manager.showing(self.viewer_id)
        return dashboard.name if dashboard else None
