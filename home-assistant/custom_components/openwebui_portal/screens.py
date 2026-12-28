"""Find the viewer and the entities a person means."""

from __future__ import annotations

from homeassistant.components.homeassistant.exposed_entities import async_should_expose
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import intent

from .api import Viewer
from .coordinator import PortalCoordinator


@callback
def viewer_place(coordinator: PortalCoordinator, viewer: Viewer) -> tuple[str, str | None]:
    """Return a viewer's name in Home Assistant, and its area ID."""
    device = coordinator.device(viewer.id)
    if not device:
        return viewer.name, None
    return device.name_by_user or viewer.name, device.area_id


@callback
def area_name(hass: HomeAssistant, area_id: str | None) -> str | None:
    """Return the name of an area."""
    area = ar.async_get(hass).async_get_area(area_id) if area_id else None
    return area.name if area else None


@callback
def find_viewer(
    hass: HomeAssistant,
    coordinator: PortalCoordinator,
    name: str | None,
    from_device: str | None = None,
) -> Viewer:
    """Find a viewer by name or area, or the one nearest to who is asking."""
    viewers = list(coordinator.data.values())
    places = {viewer.id: viewer_place(coordinator, viewer) for viewer in viewers}

    if name:
        wanted = name.strip().casefold()
        for labels in (
            lambda v: (places[v.id][0], v.name, v.id),
            lambda v: (area_name(hass, places[v.id][1]),),
        ):
            matches = [
                viewer
                for viewer in viewers
                if wanted in [label.casefold() for label in labels(viewer) if label]
            ]
            if len(matches) == 1:
                return matches[0]
    else:
        device = dr.async_get(hass).async_get(from_device) if from_device else None
        if device and device.area_id:
            matches = [v for v in viewers if places[v.id][1] == device.area_id]
            if len(matches) == 1:
                return matches[0]
        if len(viewers) == 1:
            return viewers[0]

    names = ", ".join(sorted(place[0] for place in places.values())) or "none"
    raise ServiceValidationError(
        (f"No single screen matches '{name}'." if name else "Which screen?") + f" Screens: {names}"
    )


@callback
def find_entities(hass: HomeAssistant, names: list[str], assistant: str | None) -> dict[str, str]:
    """Map entity names or IDs to entity IDs, within what the assistant may see."""
    found: dict[str, str] = {}
    missing: list[str] = []
    for name in names:
        name = name.strip()
        if hass.states.get(name) and (
            assistant is None or async_should_expose(hass, assistant, name)
        ):
            found[name] = name
            continue
        result = intent.async_match_targets(
            hass, intent.MatchTargetsConstraints(name=name, assistant=assistant)
        )
        if result.is_match and len(result.states) == 1:
            found[name] = result.states[0].entity_id
        else:
            missing.append(name)
    if missing:
        raise ServiceValidationError(
            "No single exposed entity matches: " + ", ".join(missing)
            if assistant
            else "No single entity matches: " + ", ".join(missing)
        )
    return found
