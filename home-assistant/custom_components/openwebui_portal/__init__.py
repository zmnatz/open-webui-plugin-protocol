"""Show Home Assistant dashboards on Open WebUI Portal screens."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_API_KEY, CONF_URL, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import PortalClient
from .const import DOMAIN
from .coordinator import PortalCoordinator
from .dashboards import DashboardManager
from .services import async_setup_services

PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.NOTIFY, Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


@dataclass(slots=True)
class PortalData:
    """What a loaded config entry holds."""

    coordinator: PortalCoordinator
    manager: DashboardManager


type PortalConfigEntry = ConfigEntry[PortalData]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the actions."""
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: PortalConfigEntry) -> bool:
    """Connect to Portal."""
    client = PortalClient(
        async_get_clientsession(hass), entry.data[CONF_URL], entry.data[CONF_API_KEY]
    )
    coordinator = PortalCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    manager = DashboardManager(hass, coordinator)
    await manager.async_start()
    entry.async_on_unload(manager.async_stop)
    entry.runtime_data = PortalData(coordinator, manager)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: PortalConfigEntry) -> bool:
    """Disconnect from Portal."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: PortalConfigEntry, device: dr.DeviceEntry
) -> bool:
    """Let the user delete a viewer that is not connected."""
    viewers = entry.runtime_data.coordinator.data
    ids = {viewer_id for domain, viewer_id in device.identifiers if domain == DOMAIN}
    if any(viewers[i].connected for i in ids if i in viewers):
        return False
    for viewer_id in ids:
        viewers.pop(viewer_id, None)
    return True
