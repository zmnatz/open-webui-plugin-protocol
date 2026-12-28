"""Setup, viewers as devices, actions, and sharing a screen with other agents."""

import time
from datetime import timedelta

from homeassistant.config_entries import SOURCE_USER
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from .conftest import ADMIN, DOMAIN


def device(hass, viewer):
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    return dr.async_get(hass).async_get_device_by_identifier((DOMAIN, viewer), entry.entry_id)


def state(hass, platform, viewer, key):
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{viewer}_{key}")
    return hass.states.get(entity_id).state if entity_id else None


async def make(hass, viewer, name="Doors", **data):
    await hass.services.async_call(
        DOMAIN,
        "make_dashboard",
        {"name": name, "device_id": device(hass, viewer).id, **data},
        blocking=True,
    )


async def test_flow(hass, portal):
    async def submit(url, key):
        flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
        return await hass.config_entries.flow.async_configure(
            flow["flow_id"], {"url": url, "api_key": key}
        )

    assert (await submit("portal", ADMIN))["errors"] == {"url": "invalid_url"}
    assert (await submit("http://127.0.0.1:1", ADMIN))["errors"] == {"base": "cannot_connect"}
    assert (await submit(portal.url, "wrong"))["errors"] == {"api_key": "invalid_auth"}
    result = await submit(f"{portal.url}/admin/", f" {ADMIN} ")
    assert result["type"] == "create_entry"
    assert result["data"] == {"url": portal.url, "api_key": ADMIN}


async def test_viewers_follow_portal(hass, portal, setup):
    online = await portal.connect("Kitchen")
    offline, _ = await portal.pair("Office")
    coordinator = (await setup()).runtime_data.coordinator
    assert state(hass, "binary_sensor", online, "connected") == "on"
    assert state(hass, "binary_sensor", offline, "connected") == "off"

    added = await portal.connect("Hall")
    await portal.call("PATCH", f"/admin/viewers/{online}", {"name": "Den"})
    await portal.call("DELETE", f"/admin/viewers/{offline}")
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert device(hass, online).name == "Den"
    assert device(hass, offline) is None
    assert state(hass, "binary_sensor", added, "connected") == "on"


async def test_scoped_key(hass, portal, setup):
    mine, other = await portal.connect("Mine"), await portal.connect("Other")
    key = await portal.call("POST", "/admin/keys", {"name": "HA", "viewers": [mine]})
    entry = await setup(key["key"])
    assert device(hass, mine) and device(hass, other) is None

    # A scoped key no longer lists a viewer that goes offline. Keep its device.
    portal.streams.pop(mine).close()
    await hass.async_add_executor_job(time.sleep, 1)
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert state(hass, "binary_sensor", mine, "connected") == "off"
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert state(hass, "binary_sensor", mine, "connected") == "off"

    hass.states.async_set("lock.front", "locked")
    await make(hass, mine, entities=["lock.front"])
    assert (await portal.screen(mine))["data"]["states"]["lock.front"]["state"] == "locked"
    assert (await portal.screen(other))["content"] is None


async def test_other_agents_page_is_left_alone(hass, portal, setup):
    viewer = await portal.connect("Kitchen")
    entry = await setup()
    hass.states.async_set("lock.front", "locked")
    await make(hass, viewer, entities=["lock.front"])
    assert state(hass, "sensor", viewer, "dashboard") == "Doors"

    await portal.show(viewer, "<p>Theirs")
    await portal.call("POST", "/portal/data", {"theirs": 1}, viewer=viewer)
    hass.states.async_set("lock.front", "unlocked")
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert viewer not in entry.runtime_data.manager.active
    # Neither a push, nor changing or deleting the dashboard, may touch it.
    await hass.services.async_call(DOMAIN, "make_dashboard", {"name": "Doors"}, blocking=True)
    await hass.services.async_call(DOMAIN, "delete_dashboard", {"name": "Doors"}, blocking=True)
    screen = await portal.screen(viewer)
    assert (screen["content"], screen["data"]) == ("<p>Theirs", {"theirs": 1})
    assert state(hass, "sensor", viewer, "dashboard") == "unknown"


async def test_resumes_after_restart(hass, portal, setup):
    viewer = await portal.connect("Kitchen")
    entry = await setup()
    hass.states.async_set("lock.front", "locked")
    await make(hass, viewer, entities=["lock.front"])
    assert await hass.config_entries.async_unload(entry.entry_id)
    hass.states.async_set("lock.front", "unlocked")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await portal.values(viewer, lambda s: s["lock.front"]["state"] == "unlocked")


async def test_entities(hass, portal, setup):
    viewer = await portal.connect("Kitchen")
    await setup()
    await make(hass, viewer, html="<p>Hi")
    registry = er.async_get(hass)
    notify = registry.async_get_entity_id("notify", DOMAIN, f"{viewer}_message")
    await hass.services.async_call(
        "notify", "send_message", {"entity_id": notify, "message": "Hi"}, blocking=True
    )
    assert (await portal.screen(viewer))["viewers"][0]["overlays"] == ["home_assistant"]
    button = registry.async_get_entity_id("button", DOMAIN, f"{viewer}_clear")
    await hass.services.async_call("button", "press", {"entity_id": button}, blocking=True)
    assert (await portal.screen(viewer))["content"] is None


async def test_revoked_key_asks_for_a_new_one(hass, portal, setup):
    viewer = await portal.connect("Kitchen")
    key = await portal.call("POST", "/admin/keys", {"name": "HA", "viewers": [viewer]})
    entry = await setup(key["key"])
    await portal.call("DELETE", f"/admin/keys/{key['id']}")
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    flow = hass.config_entries.flow.async_progress()[0]
    assert flow["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {"api_key": ADMIN})
    assert result["reason"] == "reauth_successful"
    await hass.async_block_till_done()
    assert entry.data["api_key"] == ADMIN and entry.state.value == "loaded"
