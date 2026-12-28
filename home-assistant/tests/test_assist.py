"""What a person can do through a voice satellite or Assist chat."""

import pytest
from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.core import Context
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import llm

from .conftest import DOMAIN, content


@pytest.fixture
async def tools(hass):
    """Call tools the way a conversation agent does."""

    async def call(tool, device_id=None, **args):
        context = llm.LLMContext("test", Context(), "en", "conversation", device_id)
        api = await llm.async_get_api(hass, llm.LLM_API_ASSIST, context)
        result = await api.async_call_tool(llm.ToolInput(f"{DOMAIN}__{tool}", args))
        return result.error, content(result)

    return call


def add_state(hass, entity_id, state, name, exposed=True, **attributes):
    hass.states.async_set(entity_id, state, {"friendly_name": name, **attributes})
    async_expose_entity(hass, "conversation", entity_id, exposed)


async def test_dashboard_by_name_stays_live(hass, portal, setup, tools):
    viewer = await portal.connect("Fire Tablet")
    await setup()
    add_state(hass, "lock.front", "locked", "Front Lock")

    error, result = await tools(
        "make_dashboard", name="Doors", entities=["front lock"], screen="fire tablet"
    )
    assert not error, result
    assert result["screen"] == "Fire Tablet" and result["screen_connected"]
    states = (await portal.screen(viewer))["data"]["states"]
    assert states["front lock"]["state"] == "locked"

    hass.states.async_set("lock.front", "unlocked", {"friendly_name": "Front Lock"})
    await portal.values(viewer, lambda s: s["front lock"]["state"] == "unlocked")


async def test_screen_in_the_same_room(hass, portal, setup, tools):
    await portal.connect("One")
    viewer = await portal.connect("Two")
    entry = await setup()
    add_state(hass, "lock.front", "locked", "Front Lock")
    registry = dr.async_get(hass)
    hall = ar.async_get(hass).async_create("Hall").id
    satellite = registry.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("test", "satellite")}
    )
    registry.async_update_device(satellite.id, area_id=hall)

    args = {"name": "Doors", "entities": ["lock.front"]}
    error, result = await tools("make_dashboard", satellite.id, **args)
    assert error and "One, Two" in result["error"]

    device = entry.runtime_data.coordinator.device(viewer)
    registry.async_update_device(device.id, area_id=hall)
    error, result = await tools("make_dashboard", satellite.id, **args)
    assert not error and result["screen"] == "Two"
    _, listing = await tools("list_screens")
    assert {s["name"]: s["dashboard"] for s in listing["screens"]} == {
        "One": None,
        "Two": "Doors",
    }


async def test_only_exposed_entities(hass, portal, setup, tools):
    viewer = await portal.connect("Fire Tablet")
    await setup()
    add_state(hass, "lock.front", "locked", "Front Lock")
    add_state(hass, "lock.safe", "locked", "Safe", exposed=False)

    for name in ("Safe", "lock.safe"):
        error, result = await tools("make_dashboard", name="Doors", entities=["Front Lock", name])
        assert error and name in result["error"]
    assert (await portal.screen(viewer))["content"] is None

    # Hiding an entity later takes it off a screen that shows it.
    await tools("make_dashboard", name="Doors", entities=["Front Lock"])
    async_expose_entity(hass, "conversation", "lock.front", False)
    hass.states.async_set("lock.front", "unlocked", {"friendly_name": "Front Lock"})
    await portal.values(viewer, lambda s: s["Front Lock"] is None)


async def test_secrets_stay_home(hass, portal, setup, tools):
    viewer = await portal.connect("Fire Tablet")
    await setup()
    add_state(
        hass,
        "camera.door",
        "idle",
        "Door",
        access_token="abc",
        entity_picture="/api/camera_proxy/camera.door?token=abc",
        brand="x",
    )
    await tools("make_dashboard", name="Door", entities=["Door"])
    state = (await portal.screen(viewer))["data"]["states"]["Door"]
    assert state["attributes"] == {"friendly_name": "Door", "brand": "x"}


async def test_custom_page_can_be_read_and_changed(hass, portal, setup, tools):
    viewer = await portal.connect("Fire Tablet")
    await setup()
    add_state(hass, "lock.front", "locked", "Front Lock")
    html = '<!doctype html><head></head><b data-entity="Front Lock"></b>'
    page = {"name": "Mine", "entities": ["Front Lock"]}
    assert not (await tools("make_custom_page", html=html, **page))[0]
    assert (await tools("get_dashboard", name="mine"))[1]["html"] == html

    _, result = await tools("make_custom_page", html=html + "<i>new</i>", **page)
    assert result["replaced_existing"]
    assert "<i>new</i>" in (await portal.screen(viewer))["content"]


async def test_show_clear_and_message(hass, portal, setup, tools):
    viewer = await portal.connect("Fire Tablet")
    await setup()
    add_state(hass, "lock.front", "locked", "Front Lock")
    await tools("make_dashboard", name="Doors", entities=["Front Lock"])
    assert not (await tools("clear_screen"))[0]
    assert (await portal.screen(viewer))["content"] is None
    assert not (await tools("show_dashboard", name="doors", screen=None))[0]
    assert (await portal.screen(viewer))["content"]
    assert not (await tools("show_message", message="Dinner <now>"))[0]
    assert (await portal.screen(viewer))["viewers"][0]["overlays"] == ["home_assistant"]
    error, result = await tools("show_dashboard", name="nope")
    assert error and "Doors" in result["error"]


async def test_no_tools_without_screens(hass, portal, setup):
    await setup()
    context = llm.LLMContext("test", Context(), "en", "conversation", None)
    api = await llm.async_get_api(hass, llm.LLM_API_ASSIST, context)
    assert not [tool for tool in api.tools if tool.name.startswith(DOMAIN)]
