"""Keep the list of viewers up to date."""

from __future__ import annotations

from dataclasses import replace

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import PortalAuthError, PortalClient, PortalError, Viewer
from .const import DOMAIN, LOGGER, POLL_INTERVAL


class PortalCoordinator(DataUpdateCoordinator[dict[str, Viewer]]):
    """Poll Portal for its viewers."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: PortalClient) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=POLL_INTERVAL,
        )
        self.client = client

    @callback
    def device(self, viewer_id: str) -> dr.DeviceEntry | None:
        """Return a viewer's device."""
        return dr.async_get(self.hass).async_get_device_by_identifier(
            (DOMAIN, viewer_id), self.config_entry.entry_id
        )

    def _known(self) -> dict[str, Viewer]:
        """Return viewers seen before, which a scoped key cannot list offline."""
        if self.data:
            return self.data
        known = {}
        for device in dr.async_entries_for_config_entry(
            dr.async_get(self.hass), self.config_entry.entry_id
        ):
            for domain, viewer_id in device.identifiers:
                if domain == DOMAIN:
                    known[viewer_id] = Viewer(viewer_id, device.name or viewer_id, False)
        return known

    async def _async_update_data(self) -> dict[str, Viewer]:
        """Fetch the viewers."""
        try:
            viewers, complete = await self.client.async_viewers()
        except PortalAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except PortalError as err:
            raise UpdateFailed(str(err)) from err

        registry = dr.async_get(self.hass)
        known = self._known()
        if complete:
            for viewer_id in known.keys() - viewers.keys():
                if device := self.device(viewer_id):
                    registry.async_remove_device(device.id)
        else:
            viewers = {
                viewer_id: replace(viewer, connected=False) for viewer_id, viewer in known.items()
            } | viewers

        for viewer_id, viewer in viewers.items():
            device = self.device(viewer_id)
            if device and device.name != viewer.name:
                registry.async_update_device(device.id, name=viewer.name)
        return viewers
