"""Actions, for automations and scripts."""

from __future__ import annotations

from typing import Any

import probatio
from homeassistant.const import ATTR_DEVICE_ID
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr

from .const import DOMAIN
from .dashboards import Dashboard
from .screens import find_entities

_SHOW = {
    probatio.Required("name"): cv.string,
    probatio.Optional(ATTR_DEVICE_ID, default=list): probatio.All(cv.ensure_list, [cv.string]),
}


def _data(hass: HomeAssistant) -> Any:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise ServiceValidationError("Open WebUI Portal is not set up")
    return entries[0].runtime_data


def _viewers(hass: HomeAssistant, call: ServiceCall) -> list[str]:
    """Return the viewer IDs of the chosen devices."""
    result = []
    for device_id in call.data[ATTR_DEVICE_ID]:
        device = dr.async_get(hass).async_get(device_id)
        viewer = next(
            (i for domain, i in device.identifiers if domain == DOMAIN) if device else iter(()),
            None,
        )
        if viewer is None:
            raise ServiceValidationError(f"{device_id} is not a Portal viewer")
        result.append(viewer)
    return result


async def _save(call: ServiceCall) -> None:
    hass = call.hass
    manager = _data(hass).manager
    viewers = _viewers(hass, call)
    await manager.async_save(
        Dashboard(
            name=call.data["name"],
            entities=find_entities(hass, call.data["entities"], None),
            html=call.data.get("html"),
            note=call.data.get("note"),
            clock=call.data.get("clock", True),
        ),
        viewers,
    )


async def _show(call: ServiceCall) -> None:
    manager = _data(call.hass).manager
    if not manager.find(call.data["name"]):
        raise ServiceValidationError(f"No dashboard named {call.data['name']}")
    for viewer in _viewers(call.hass, call):
        await manager.async_show(viewer, call.data["name"])


async def _delete(call: ServiceCall) -> None:
    if not await _data(call.hass).manager.async_delete(call.data["name"]):
        raise ServiceValidationError(f"No dashboard named {call.data['name']}")


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the actions."""
    hass.services.async_register(
        DOMAIN,
        "make_dashboard",
        _save,
        probatio.Schema(
            {
                **_SHOW,
                probatio.Optional("entities", default=list): cv.entity_ids,
                probatio.Optional("html"): cv.string,
                probatio.Optional("note"): cv.string,
                probatio.Optional("clock"): cv.boolean,
            }
        ),
    )
    hass.services.async_register(DOMAIN, "show_dashboard", _show, probatio.Schema(_SHOW))
    hass.services.async_register(
        DOMAIN,
        "delete_dashboard",
        _delete,
        probatio.Schema({probatio.Required("name"): cv.string}),
    )
