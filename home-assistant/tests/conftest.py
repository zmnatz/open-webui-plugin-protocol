"""Run the integration against a real Portal server.

PORTAL_COMMAND is the `oportal` to start, for example `uvx oportal@latest`.
"""

import asyncio
import json
import os
import shlex
import socket
import subprocess
import time
import urllib.request
from http.cookies import SimpleCookie

import aiohttp

# Before the test harness adds its own package of the same name.
import custom_components  # noqa: F401
import pytest
import pytest_socket
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

DOMAIN = "openwebui_portal"
ADMIN = "admin-key"


@pytest.fixture(scope="session")
def portal_url(tmp_path_factory):
    """Start Portal on a free port, with its own data."""
    pytest_socket.enable_socket()
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    folder = tmp_path_factory.mktemp("portal")
    process = subprocess.Popen(
        [
            *shlex.split(os.environ.get("PORTAL_COMMAND", "uvx oportal@latest")),
            *("--isolated", "--host", "127.0.0.1", "--port", str(port)),
            *("--admin-api-key", ADMIN, "--cwd", str(folder)),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(300):
            try:
                urllib.request.urlopen(f"{url}/openapi.json", timeout=1).close()
                break
            except OSError:
                assert process.poll() is None, "Portal stopped"
                time.sleep(0.1)
        yield url
    finally:
        process.terminate()
        process.wait(10)


class Portal:
    """Portal's own API, as its Admin and its browsers use it."""

    def __init__(self, url, session):
        self.url, self.session = url, session
        self.streams = {}

    async def call(self, method, path, body=None, key=ADMIN, **params):
        async with self.session.request(
            method,
            self.url + path,
            json=body,
            params=params,
            headers={"X-API-Key": key},
        ) as response:
            assert response.status < 300, await response.text()
            return await response.json() if response.status != 204 else None

    async def pair(self, name):
        """Pair a browser and leave it offline."""
        async with self.session.post(f"{self.url}/pairings", json={"name": name}) as response:
            pairing = await response.json()
            cookie = SimpleCookie(response.headers["Set-Cookie"])
        await self.call("POST", "/admin/viewers", {"id": pairing["id"], "name": name})
        value = next(iter(cookie.values()))
        return pairing["id"], {"Cookie": f"{value.key}={value.value}"}

    async def connect(self, name):
        """Pair a browser and open its event stream."""
        viewer, headers = await self.pair(name)
        stream = await self.session.get(
            f"{self.url}/events?viewer=true&register=true",
            headers=headers,
            timeout=aiohttp.ClientTimeout(total=None),
        )
        self.streams[viewer] = stream
        client = None
        while not client:
            line = (await stream.content.readline()).decode()
            if line.startswith("id:"):
                client = line[3:].strip()
        async with self.session.post(
            f"{self.url}/viewers/{client}",
            headers=headers,
            json={"width": 960, "height": 600, "theme": "dark"},
        ) as response:
            assert response.status < 300, await response.text()
        return viewer

    async def screen(self, viewer):
        return await self.call("GET", "/portal", viewer=viewer)

    async def show(self, viewer, content):
        await self.call("POST", "/portal", {"viewer": viewer, "content": content})

    async def values(self, viewer, check, timeout=5):
        """Wait until the data on screen passes a check."""
        async with asyncio.timeout(timeout):
            while True:
                data = (await self.screen(viewer))["data"]
                if data and check(data["states"]):
                    return data["states"]
                await asyncio.sleep(0.1)


@pytest.fixture
async def portal(portal_url, socket_enabled):
    """Give each test a Portal without viewers or keys."""
    jar = aiohttp.DummyCookieJar()
    async with aiohttp.ClientSession(cookie_jar=jar) as session:
        server = Portal(portal_url, session)
        yield server
        for stream in server.streams.values():
            stream.close()
        for key in await server.call("GET", "/admin/keys"):
            await server.call("DELETE", f"/admin/keys/{key['id']}")
        for viewer in (await server.call("GET", "/admin/viewers"))["paired"]:
            await server.call("DELETE", f"/admin/viewers/{viewer['id']}")


@pytest.fixture(autouse=True)
def custom_integrations(enable_custom_integrations):
    """Load this repository's integration."""


@pytest.fixture
async def setup(hass, portal):
    """Return a function that sets up the integration."""
    assert await async_setup_component(hass, "homeassistant", {})
    entries = []

    async def run(key=ADMIN):
        entry = MockConfigEntry(domain=DOMAIN, data={"url": portal.url, "api_key": key})
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        entries.append(entry)
        return entry

    yield run
    for entry in entries:
        if entry.state.recoverable and entry.state.value == "loaded":
            await hass.config_entries.async_unload(entry.entry_id)


def content(result):
    """Return a tool result as the model reads it."""
    return json.loads(json.dumps(result.data))
