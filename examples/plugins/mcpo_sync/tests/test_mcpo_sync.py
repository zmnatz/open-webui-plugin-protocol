"""mcpo Sync on the test harness and a real mcpo, which `uvx` runs.
Run with `owpp test mcpo_sync`."""

import asyncio
import json
import logging
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

MCPO = "mcpo==0.0.23"
KEY = "mcpo-key"
SERVERS = ("time", "filesystem", "other")

# The MCP server behind each name: what mcpo Sync does never depends on the tools.
MCP_SERVER = """
import sys
from mcp.server.fastmcp import FastMCP
app = FastMCP("test", instructions=sys.argv[1] if len(sys.argv) > 1 else None)
@app.tool()
def ping() -> str:
    return "pong"
app.run()
"""


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    # What the plugin reads from the container. mcpo is on localhost, never proxied.
    for name in ("MCPO_SYNC_MINUTES", "MCPO_SERVERS_ENABLED", "MCPO_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    for name in ("http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.upper(), raising=False)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Mcpo:
    """Starts mcpo with the given servers and returns its URL. To change mcpo's config is to point the
    sync at another mcpo, so one that runs already is used again."""

    def __init__(self, folder: Path):
        uvx = shutil.which("uvx")
        if not uvx:
            pytest.fail("these tests run mcpo with uvx: install uv (https://docs.astral.sh/uv/)")
        self.python = subprocess.run(
            [uvx, "--python", sys.executable, "--from", MCPO]
            + ["python", "-c", "import sys; print(sys.executable)"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        self.folder = folder
        (folder / "server.py").write_text(MCP_SERVER)
        self.running = {}

    def __call__(
        self,
        *servers: str,
        failed: tuple = (),
        told: tuple = (),  # (name, instructions) of servers that have them
        args: tuple = (),
        port: int | None = None,
    ) -> str:
        servers = servers or (() if failed or told else SERVERS)
        wanted = (servers, failed, told, args, port)
        if wanted not in self.running:
            self.running[wanted] = self._start(*wanted)
        return self.running[wanted][0]

    def _start(self, servers, failed, told, args, port):
        works = {"command": self.python, "args": [str(self.folder / "server.py")]}
        fails = {"command": self.python, "args": ["-c", "raise SystemExit(1)"]}
        config = self.folder / f"mcpo-{len(self.running)}.json"
        config.write_text(
            json.dumps(
                {
                    "mcpServers": dict.fromkeys(servers, works)
                    | dict.fromkeys(failed, fails)
                    | {n: {**works, "args": [*works["args"], text]} for n, text in told}
                }
            )
        )
        port = port or free_port()
        log = config.with_suffix(".log")
        with log.open("w") as out:
            process = subprocess.Popen(
                [self.python, "-c", "from mcpo import app; app()", "--host", "127.0.0.1"]
                + ["--port", str(port), "--api-key", KEY, "--config", str(config), *args],
                stdout=out,
                stderr=out,
                env={k: v for k, v in os.environ.items() if not k.startswith("PYTHON")},
            )
        url = f"http://127.0.0.1:{port}"
        request = urllib.request.Request(
            f"{url}/openapi.json", headers={"Authorization": f"Bearer {KEY}"}
        )
        direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        deadline = time.monotonic() + 60
        while True:
            try:
                direct.open(request, timeout=5).close()
                return url, process
            except OSError:
                if process.poll() is not None or time.monotonic() > deadline:
                    process.kill()
                    pytest.fail(f"mcpo did not start:\n{log.read_text()[-3000:]}")
                time.sleep(0.05)

    def stop(self):
        for _, process in self.running.values():
            process.terminate()
        for _, process in self.running.values():
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()


@pytest.fixture(scope="session")
def mcpo(tmp_path_factory):
    running = Mcpo(tmp_path_factory.mktemp("mcpo"))
    yield running
    running.stop()


def synced(owui):
    return {c["info"]["id"]: c for c in owui.config.get("tool_server.connections", [])}


def configure(owui, url, **valves):
    """Save the valves, which syncs."""
    owui.set_valves("mcpo_sync", **{"MCPO_BASE_URL": url, "MCPO_API_KEY": KEY, **valves})


def edit(owui, server, **config):
    """Change a synced connection's config, as an admin does in Connectors."""
    saved = owui.config["tool_server.connections"]
    for c in saved:
        if c["info"]["id"] == f"mcpo-{server}":
            c["config"].update(config)
    owui.config["tool_server.connections"] = saved


def saved_grants(owui):
    return {id_: c["config"]["access_grants"] for id_, c in synced(owui).items()}


PUBLIC = [{"principal_type": "user", "principal_id": "*", "permission": "read"}]
GROUP = [{"principal_type": "group", "principal_id": "g1", "permission": "read"}]


# ---- a sync end to end ------------------------------------------------------------------


def test_saving_the_valves_syncs_every_mcpo_server_as_a_tool_server(owui, plugin, mcpo):
    """Saving the valves adds each mcpo server as a tool server: id mcpo-<server>, URL
    <base>/<server> with openapi.json, bearer auth with the mcpo key, marked as managed by
    mcpo_sync.

    By hand: set MCPO_BASE_URL and MCPO_API_KEY in the function's valves and save. Admin Settings >
    Integrations > External Tool Servers lists one connection per mcpo server, each at <base>/<server> with
    bearer auth, and the log says `mcpo Sync: N server(s) synced`.
    """
    configure(owui, mcpo())
    got = synced(owui)
    assert sorted(got) == ["mcpo-filesystem", "mcpo-other", "mcpo-time"]
    server = got["mcpo-time"]
    assert server["url"] == f"{mcpo()}/time" and server["path"] == "openapi.json"
    assert server["auth_type"] == "bearer" and server["key"] == KEY
    assert server["info"]["managed_by"] == "mcpo_sync"


def descriptions(owui):
    return {id_: c["info"]["description"] for id_, c in synced(owui).items()}


def test_a_server_gets_the_description_that_mcpo_has(owui, plugin, mcpo):
    """The instructions of an MCP server are its description. One without instructions has mcpo's
    text, and one that config.yaml describes has that.

    By hand: after a sync, open a server in External Tool Servers. Its description is the one at the
    top of <mcpo>/<server>/docs, except for "Clock", which config.yaml describes.
    """
    configure(owui, mcpo(told=(("fetch", "Reads web pages."), ("time", "Not shown."))))
    assert descriptions(owui) == {
        "mcpo-fetch": "Reads web pages.",
        "mcpo-time": "The current time and time zone conversions.",
    }
    configure(owui, mcpo("other"))
    assert descriptions(owui) == {"mcpo-other": "test MCP Server"}


def test_a_server_whose_description_cannot_be_read_keeps_the_one_it_has(
    owui, plugin, monkeypatch, caplog
):
    """The server still syncs, with the description that it had, or the plugin's own text when it is
    new. All servers are asked at the same time.

    By hand: needs an mcpo that lists a server and cannot describe it; run this test instead.
    """
    instance, asked = plugin.instance, []
    working = {"one", "two"}

    async def fetch(url, **kwargs):
        if url == "http://mcpo:8000/openapi.json":
            links = "\n".join(f"- [{n}](/{n}/docs)" for n in ("one", "two", "three"))
            return {"info": {"description": links}}
        name = url.split("/")[-2]
        asked.append(name)
        while len(asked) % 3:  # no answer until all three are asked
            await asyncio.sleep(0)
        if name not in working:
            raise RuntimeError("HTTP 500")
        return {"info": {"description": f" About {name}. "}}

    monkeypatch.setitem(type(instance).sync.__globals__, "plugin_fetch_json", fetch)
    fallback = "three MCP server via mcpo (OpenAPI)"
    with caplog.at_level(logging.WARNING):
        configure(owui, "http://mcpo:8000")
    expected = {"mcpo-one": "About one.", "mcpo-two": "About two.", "mcpo-three": fallback}
    assert descriptions(owui) == expected
    assert "could not read the descriptions of these servers" in caplog.text
    working.clear()
    configure(owui, "http://mcpo:8000", REQUEST_TIMEOUT=5)
    assert descriptions(owui) == expected


def test_startup_syncs_too(owui, plugin, mcpo):
    """It also syncs when Open-WebUI starts.

    By hand: remove a synced connection in External Tool Servers and restart Open-WebUI. The
    connection is back.
    """
    configure(owui, mcpo())
    owui.config["tool_server.connections"] = []
    owui.startup()
    assert len(synced(owui)) == 3


def test_a_path_prefix_and_a_name_with_a_slash_or_a_space(owui, plugin, mcpo):
    """With mcpo's --path-prefix, each connection's URL has the prefix, which MCPO_BASE_URL does not
    have. A server whose name has a slash or a space keeps that name, and the valves match it.
    Open-WebUI can call the tools of each one, and one that failed to start stays.

    By hand: name a server `org/x` in mcpo's config, run mcpo with `--path-prefix /mcp/` and sync. It
    is listed as `org/x (mcpo)`, at <base>/mcp/org/x, and its tools work in a chat.
    """
    prefix = ("--path-prefix", "/mcp/")
    configure(
        owui, mcpo("org/x", "my #1 tools", "time", args=prefix), DENY_PUBLIC_SERVERS="^org/x$"
    )
    got = synced(owui)
    assert sorted(got) == ["mcpo-my #1 tools", "mcpo-org/x", "mcpo-time"]
    assert got["mcpo-org/x"]["info"]["name"] == "org/x (mcpo)"
    assert (
        saved_grants(owui)["mcpo-org/x"] == [] and saved_grants(owui)["mcpo-my #1 tools"] == PUBLIC
    )
    assert call_ping(owui, "mcpo-org/x") == call_ping(owui, "mcpo-my #1 tools") == "pong"

    configure(owui, mcpo("time", failed=("org/x",), args=prefix))
    assert sorted(synced(owui)) == ["mcpo-org/x", "mcpo-time"]


def call_ping(owui, id_):
    """Call the tool as Open-WebUI does for a chat."""
    from open_webui.utils.tools import execute_tool_server

    (server,) = [s for s in owui.app.state.TOOL_SERVERS if s["id"] == id_]
    (tool,) = [spec["name"] for spec in server["specs"]]
    headers = sent_headers(owui, synced(owui)[id_])
    result, _ = owui.run(execute_tool_server(server["url"], headers, {}, tool, {}, server))
    return result


def test_a_server_gone_from_mcpo_is_pruned_and_one_that_failed_to_start_stays(
    owui, plugin, mcpo, caplog
):
    """The connection of a server that is not in mcpo's config any more is removed, if PRUNE_MANAGED
    is on. mcpo does not list a server that failed to start either: its connection stays as it is,
    with what an admin set, and the log names it. When it is back, it has the same grants. A server
    that EXCLUDE_SERVERS leaves out is removed, also when it failed.

    By hand: sync, and limit `other` to a group in Connectors. In mcpo's config, take `filesystem` out
    and give `other` a command that fails. Restart mcpo and sync: `filesystem` is gone, `other` is
    still there, and the log has a warning. Repair `other`, restart mcpo and sync: `other` is still
    limited to the group.
    """
    configure(owui, mcpo())
    edit(owui, "other", access_grants=GROUP)
    before = synced(owui)["mcpo-other"]
    configure(owui, mcpo("time", failed=("other",)), PRUNE_MANAGED=False)
    assert len(synced(owui)) == 3

    with caplog.at_level(logging.WARNING):
        configure(owui, mcpo("time", failed=("other",)), PRUNE_MANAGED=True)
    assert sorted(synced(owui)) == ["mcpo-other", "mcpo-time"]
    assert synced(owui)["mcpo-other"] == before
    assert "Their connections stay: other" in caplog.text

    configure(owui, mcpo())
    assert saved_grants(owui)["mcpo-other"] == GROUP
    configure(owui, mcpo("time", failed=("other",)), EXCLUDE_SERVERS="other")
    assert sorted(synced(owui)) == ["mcpo-time"]


@pytest.mark.parametrize(
    "answer", [b"HTTP/1.1 503 Down\r\nContent-Length: 0\r\n\r\n", None], ids=["503", "none"]
)
def test_an_error_or_no_answer_does_not_say_that_a_server_is_gone(owui, plugin, answer):
    """Only a 404 removes a connection. A 503, or no answer in REQUEST_TIMEOUT seconds, does not say
    that mcpo has no such server. (A real mcpo does not do either on request.)

    By hand: needs an mcpo that lists its servers and then fails; run this test instead.
    """

    async def ask():
        async def handle(reader, writer):
            await reader.readuntil(b"\r\n\r\n")
            if answer:
                writer.write(answer)
                await writer.drain()
            else:
                await reader.read()  # until the client hangs up
            writer.close()

        server = await asyncio.start_server(handle, "127.0.0.1", 0)
        async with server:
            base = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}"
            return await instance.gone_from_mcpo(base, KEY, "other")

    instance = plugin.instance
    instance.valves.REQUEST_TIMEOUT = 1
    assert owui.run(ask()) is False


def test_include_and_exclude_pick_the_servers(owui, plugin, mcpo):
    """INCLUDE_SERVERS limits the sync to the servers it lists, and EXCLUDE_SERVERS takes servers
    out again; exclude wins.

    By hand: set INCLUDE_SERVERS to "time, other" and EXCLUDE_SERVERS to "other", and save. Only
    mcpo-time is synced.
    """
    configure(owui, mcpo(), INCLUDE_SERVERS="time, other", EXCLUDE_SERVERS="other")
    assert list(synced(owui)) == ["mcpo-time"]


def test_the_key_can_come_from_the_container(owui, plugin, mcpo, monkeypatch):
    """With the MCPO_API_KEY valve empty, the key comes from Open-WebUI's MCPO_API_KEY environment
    variable.

    By hand: leave the valve empty, set MCPO_API_KEY in Open-WebUI's environment, restart and
    save the valves. The servers are synced.
    """
    monkeypatch.setenv("MCPO_API_KEY", KEY)
    configure(owui, mcpo(), MCPO_API_KEY="")
    assert synced(owui)["mcpo-time"]["key"] == KEY


def test_without_a_key_it_writes_nothing(owui, plugin, mcpo, caplog):
    """With no key anywhere, it writes nothing, and logs "MCPO_API_KEY not set". mcpo lists its
    servers without a key, but their tools would not work.

    By hand: clear the valve and the variable, and save the valves. Nothing is added to External
    Tools, and the log has the warning.
    """
    with caplog.at_level(logging.WARNING):
        configure(owui, mcpo(), MCPO_API_KEY="")
    assert synced(owui) == {} and "MCPO_API_KEY not set" in caplog.text


def test_a_refused_key_is_logged_and_nothing_is_written(owui, plugin, mcpo, caplog):
    """If mcpo refuses the key, the error is logged and the tool servers, including hand-made ones,
    are left as they were. mcpo checks the key for its list only with --strict-auth.

    By hand: run mcpo with `--strict-auth`, add a connection by hand under External Tool Servers, set a
    wrong MCPO_API_KEY and save. The log shows HTTP 403 and your connection is untouched.
    """
    owui.config["tool_server.connections"] = [{"url": "x", "info": {"id": "manual"}}]
    with caplog.at_level(logging.ERROR):
        configure(owui, mcpo(args=("--strict-auth",)), MCPO_API_KEY="wrong")
    assert "HTTP 403" in caplog.text
    assert list(synced(owui)) == ["manual"]


@pytest.mark.parametrize("retry", [0, 1])
def test_an_mcpo_that_lists_no_servers_leaves_the_tool_servers_alone(
    owui, plugin, mcpo, caplog, retry
):
    """An mcpo whose servers all failed lists none. Nothing is pruned then: the servers synced before
    stay, and the log says so. It asks again first, after EMPTY_RETRY_SECONDS, unless that is 0.

    By hand: give each server in mcpo's config a command that fails, restart mcpo and save the valves.
    External Tool Servers still lists the earlier connections, and the log has the warning.
    """
    configure(owui, mcpo())
    with caplog.at_level(logging.WARNING):
        configure(owui, mcpo(failed=SERVERS), EMPTY_RETRY_SECONDS=retry)
        owui.run(asyncio.sleep(retry * 1.5))  # the harness does not wait for a sleeping sync
    assert len(synced(owui)) == 3
    assert "lists no servers; leaving" in caplog.text
    assert ("asking again in 1s" in caplog.text) is bool(retry)


def test_it_waits_for_an_mcpo_that_is_starting(owui, plugin, mcpo, caplog):
    """mcpo refuses connections until all its servers have started or failed. The sync asks again every
    EMPTY_RETRY_SECONDS, and syncs when mcpo answers. With 0, it does not ask again.

    By hand: stop mcpo and save the valves. The log says `asking again`. Start mcpo: the log says
    `N server(s) synced`.
    """
    port = free_port()
    with caplog.at_level(logging.WARNING):
        configure(owui, f"http://127.0.0.1:{port}", EMPTY_RETRY_SECONDS=0)
        assert "failed to list servers" in caplog.text and "asking again" not in caplog.text
        configure(owui, f"http://127.0.0.1:{port}", EMPTY_RETRY_SECONDS=1)
    assert "does not answer" in caplog.text and synced(owui) == {}
    mcpo("time", port=port)
    owui.run(asyncio.sleep(1.5))  # the harness does not wait for a sleeping sync
    assert list(synced(owui)) == ["mcpo-time"]


def test_a_newer_sync_ends_one_that_waits(owui, plugin, mcpo, caplog):
    """A sync that waits for mcpo stops when another sync starts, so it does not write an old URL or
    key over the new ones.

    By hand: stop mcpo and save the valves. Correct MCPO_BASE_URL to an mcpo that runs, and save. The
    log has no more `asking again`.
    """
    configure(owui, f"http://127.0.0.1:{free_port()}", EMPTY_RETRY_SECONDS=1)
    configure(owui, mcpo())
    with caplog.at_level(logging.WARNING):
        caplog.clear()
        owui.run(asyncio.sleep(1.5))
    assert "asking again" not in caplog.text
    assert synced(owui)["mcpo-time"]["url"] == f"{mcpo()}/time"


@pytest.mark.parametrize("name", ["a:b", "a|b"])
def test_a_name_that_open_webui_cannot_use_is_logged(owui, plugin, mcpo, caplog, name):
    """Open-WebUI splits a tool server's id at ":" and "|", so it cannot use a server with one in its
    name. The sync leaves it out and says so.

    By hand: name a server `a:b` in mcpo's config, restart mcpo and sync. The log names it.
    """
    with caplog.at_level(logging.WARNING):
        configure(owui, mcpo("time", name))
    assert list(synced(owui)) == ["mcpo-time"]
    assert f"skipping {name}" in caplog.text


def listed(owui):
    return sorted(s["id"] for s in owui.app.state.TOOL_SERVERS)


class FakeRedis:
    def __init__(self):
        self.data = {}

    async def set(self, key, value, **kwargs):
        self.data[key] = value
        return True

    async def get(self, key):
        return self.data.get(key)

    async def delete(self, *keys):
        for key in keys:
            self.data.pop(key, None)


def test_a_sync_rebuilds_the_tool_list(owui, plugin, mcpo):
    """After a sync, Open-WebUI's cached tool list has the servers that mcpo serves now, without
    a save of the Connectors page.

    By hand: add a server to mcpo, restart mcpo and save the valves. The new server is in the
    chat's Tools menu.
    """
    configure(owui, mcpo("time"))
    assert listed(owui) == ["mcpo-time"]
    configure(owui, mcpo("time", "other"))
    assert listed(owui) == ["mcpo-other", "mcpo-time"]


def test_a_sync_rewrites_the_tool_list_that_replicas_share(owui, plugin, mcpo, monkeypatch):
    """With Redis, a sync writes the rebuilt tool list to the key that every replica reads.

    By hand: with two replicas and Redis, add a server to mcpo and save the valves. Each replica
    lists the new server.
    """
    redis = FakeRedis()
    monkeypatch.setattr(owui.app.state, "redis", redis, raising=False)
    configure(owui, mcpo())
    (value,) = [v for k, v in redis.data.items() if k.endswith(":tool_servers")]
    assert sorted(s["id"] for s in json.loads(value)) == ["mcpo-other", "mcpo-time"]


def test_every_replica_syncs_when_the_connections_are_not_persistent(plugin, monkeypatch):
    """With ENABLE_PERSISTENT_CONFIG=false the connections are in each process's memory, so each
    replica runs the scheduled sync. Otherwise one replica does.

    By hand: run two replicas with ENABLE_PERSISTENT_CONFIG=false and add a server to mcpo. After
    one sync interval, each replica lists it.
    """
    from open_webui.models.config import Config

    assert plugin.instance.every_replica() is False
    monkeypatch.setattr(Config, "PERSISTENT_ENABLED", False)
    assert plugin.instance.every_replica() is True


def test_name_suffix_sets_or_removes_the_text_after_each_name(owui, plugin, mcpo):
    """NAME_SUFFIX is the text after each server name, "(mcpo)" by default. Saving it renames the
    servers already synced, and an empty value leaves the bare server name. A name from
    config.yaml gets no suffix.

    By hand: clear NAME_SUFFIX and save. The Tools menu shows "other" in place of "other (mcpo)".
    """

    def names():
        return {s["id"]: synced(owui)[s["id"]]["info"]["name"] for s in owui.app.state.TOOL_SERVERS}

    configure(owui, mcpo())
    assert names() == {"mcpo-time": "Clock", "mcpo-other": "other (mcpo)"}
    configure(owui, mcpo(), NAME_SUFFIX="")
    assert names() == {"mcpo-time": "Clock", "mcpo-other": "other"}
    configure(owui, mcpo(), NAME_SUFFIX="[home]")
    assert names() == {"mcpo-time": "Clock", "mcpo-other": "other [home]"}


# ---- what it writes -------------------------------------------------------------------


def connections(plugin, routes=SERVERS):
    built = plugin.instance.build_connections("http://mcpo:8000", "key", routes)
    return {c["info"]["id"]: c for c in built}


def test_it_applies_the_config_it_ships(plugin):
    """The sync applies config.yaml: time is renamed Clock, with its description, and enabled;
    filesystem is disabled but keeps the default name "filesystem (mcpo)"; a server config.yaml
    does not mention gets "<server> (mcpo)", "<server> MCP server via mcpo (OpenAPI)" and is
    enabled.

    By hand: after a sync, compare External Tool Servers with config.yaml: the names, descriptions and
    on/off switches match.
    """
    got = connections(plugin)
    assert got["mcpo-time"]["info"]["name"] == "Clock"
    assert got["mcpo-time"]["info"]["description"] == "The current time and time zone conversions."
    assert got["mcpo-time"]["config"]["enable"] is True
    assert got["mcpo-filesystem"]["config"]["enable"] is False
    assert got["mcpo-filesystem"]["info"]["name"] == "filesystem (mcpo)"  # no name override
    # A server the config does not mention keeps every default.
    assert got["mcpo-other"]["info"]["name"] == "other (mcpo)"
    assert got["mcpo-other"]["info"]["description"] == "other MCP server via mcpo (OpenAPI)"
    assert got["mcpo-other"]["config"]["enable"] is True


@pytest.fixture
def copy(tmp_path, plugin_dir):
    folder = tmp_path / "mcpo_sync"
    shutil.copytree(plugin_dir, folder, ignore=shutil.ignore_patterns("tests"))
    return folder


@pytest.mark.parametrize(
    "config", ["", "servers: [time, filesystem]\n", "servers:\n  time: just-a-string\n"]
)
def test_an_empty_or_malformed_config_leaves_the_defaults(owui, copy, config):
    """With an empty config.yaml, a servers: that is a list, or a server given as a plain string, the
    sync works and the defaults apply: the default name, on, and public.

    By hand: put `servers: [time, filesystem]` in config.yaml, deploy and save the valves. The
    sync works and the names are the defaults ("time (mcpo)").
    """
    (copy / "config.yaml").write_text(config)
    server = connections(owui.load(copy))["mcpo-time"]
    assert server["info"]["name"] == "time (mcpo)"
    assert server["config"] == {"enable": True, "access_grants": PUBLIC}


def test_config_sets_the_grants_for_all_servers_and_for_one(owui, copy):
    """A top-level access_grants: in config.yaml replaces the default for every server, and a
    server's own access_grants: replaces that. An empty list makes a server admin-only.

    By hand: put the text above in config.yaml, deploy and save the valves. time is limited to
    the group, other is admin-only, and filesystem has the group's grant.
    """
    (copy / "config.yaml").write_text(
        "access_grants: [{principal_type: group, principal_id: g1, permission: read}]\n"
        "servers:\n  other: {access_grants: []}\n"
        "  time: {access_grants: [{principal_type: user, principal_id: '*', permission: read}]}\n"
    )
    got = connections(owui.load(copy))
    assert got["mcpo-filesystem"]["config"]["access_grants"] == GROUP
    assert got["mcpo-other"]["config"]["access_grants"] == []
    assert got["mcpo-time"]["config"]["access_grants"] == PUBLIC


def grants(plugin, **valves):
    plugin.instance.valves = plugin.instance.Valves(**valves)
    return {k: c["config"]["access_grants"] for k, c in connections(plugin).items()}


def test_the_public_valves_pick_the_servers_that_are_public(plugin):
    """ALLOW_PUBLIC_SERVERS keeps the public grant to the servers it matches, DENY_PUBLIC_SERVERS
    takes it from the servers it matches (deny wins), and PUBLIC_READ off makes all admin-only.
    Both match anywhere in the name, ignoring case.

    By hand: set DENY_PUBLIC_SERVERS to "file" and save. A user who is not an admin sees time and
    other but not filesystem. Set PUBLIC_READ off: no server is visible to that user.
    """
    assert grants(plugin, ALLOW_PUBLIC_SERVERS="TIME|oth")["mcpo-filesystem"] == []
    assert grants(plugin, ALLOW_PUBLIC_SERVERS="TIME|oth")["mcpo-time"] == PUBLIC
    got = grants(plugin, ALLOW_PUBLIC_SERVERS="time|file", DENY_PUBLIC_SERVERS="^file")
    assert (got["mcpo-time"], got["mcpo-filesystem"], got["mcpo-other"]) == (PUBLIC, [], [])
    assert set(map(len, grants(plugin, PUBLIC_READ=False).values())) == {0}


def test_a_bad_public_expression_is_logged_and_nothing_is_written(owui, plugin, mcpo, caplog):
    """A DENY_PUBLIC_SERVERS that is not a regular expression is logged and the sync writes nothing.

    By hand: set DENY_PUBLIC_SERVERS to "(" and save. The log names the valve, and the tool
    servers stay as they were.
    """
    with caplog.at_level(logging.ERROR):
        configure(owui, mcpo(), DENY_PUBLIC_SERVERS="(")
    assert synced(owui) == {} and "DENY_PUBLIC_SERVERS is not a regular expression" in caplog.text


# ---- headers --------------------------------------------------------------------------

PER_USER = {"X-Mcpo-Key": "{{user.variables.mcpo_key}}", "X-User": "{{USER_EMAIL}}"}


def test_headers_go_on_every_synced_server(owui, plugin, mcpo):
    """HEADERS puts its headers, Open-WebUI's templates included, on each synced server, and keeps
    the mcpo key. Without HEADERS, a server has no headers.

    By hand: set HEADERS to {"X-User": "{{USER_EMAIL}}"} and save. In External Tool Servers, each
    mcpo server shows the header. mcpo receives each user's email in X-User.
    """
    configure(owui, mcpo())
    assert "headers" not in synced(owui)["mcpo-time"]
    configure(owui, mcpo(), HEADERS=json.dumps(PER_USER))
    for server in synced(owui).values():
        assert server["headers"] == PER_USER
        assert server["auth_type"] == "bearer" and server["key"] == KEY


def sent_headers(owui, connection, **variables):
    """The headers Open-WebUI sends to the server for a user with these variables."""
    from types import SimpleNamespace

    from open_webui.utils.tools import build_tool_server_headers

    user = SimpleNamespace(
        id="u1", name="Ada", email="ada@example.com", role="user", variables=variables
    )
    headers, _ = owui.run(build_tool_server_headers(connection, SimpleNamespace(), user))
    return headers


def test_open_webui_sends_each_user_their_own_values(owui, plugin, mcpo):
    """Open-WebUI fills in the templates for the user who calls the tool. An Authorization header
    replaces the mcpo key, so each user can send their own key.

    By hand: set HEADERS to {"Authorization": "Bearer {{user.variables.mcpo_key}}"}, and in
    Settings > Profile set the variable mcpo_key. Call a tool: mcpo receives your key.
    """
    configure(owui, mcpo(), HEADERS=json.dumps(PER_USER))
    sent = sent_headers(owui, synced(owui)["mcpo-time"], mcpo_key="ada-key")
    assert sent["Authorization"] == "Bearer mcpo-key"
    assert sent["X-Mcpo-Key"] == "ada-key" and sent["X-User"] == "ada@example.com"
    own_key = {"Authorization": "Bearer {{user.variables.mcpo_key}}"}
    configure(owui, mcpo(), HEADERS=json.dumps(own_key))
    sent = sent_headers(owui, synced(owui)["mcpo-time"], mcpo_key="ada-key")
    assert sent["Authorization"] == "Bearer ada-key"


def test_headers_added_by_hand_stay_and_a_header_taken_out_of_the_valve_goes(owui, plugin, mcpo):
    """A header an admin added in Connectors stays at each sync. A header the sync wrote follows
    HEADERS: a new value replaces it, and a name taken out of HEADERS goes.

    By hand: add the header X-Team to mcpo-time in Connectors and sync: it stays. Take X-User out
    of HEADERS and save: X-User goes from each server, and X-Team stays.
    """
    configure(owui, mcpo(), HEADERS=json.dumps(PER_USER))
    saved = owui.config["tool_server.connections"]
    for c in saved:
        if c["info"]["id"] == "mcpo-time":
            c["headers"] = {**c["headers"], "X-Team": "blue"}
    owui.config["tool_server.connections"] = saved
    configure(owui, mcpo(), HEADERS=json.dumps({"X-Mcpo-Key": "{{user.variables.key}}"}))
    got = synced(owui)
    assert got["mcpo-time"]["headers"] == {"X-Team": "blue", "X-Mcpo-Key": "{{user.variables.key}}"}
    assert got["mcpo-other"]["headers"] == {"X-Mcpo-Key": "{{user.variables.key}}"}
    configure(owui, mcpo(), HEADERS="")
    got = synced(owui)
    assert got["mcpo-time"]["headers"] == {"X-Team": "blue"}
    assert "headers" not in got["mcpo-other"]


def test_headers_on_an_entry_from_an_older_version_are_kept_as_hand_made(owui, plugin):
    """An entry with headers but no record of the names the sync wrote, such as one that version
    0.4.2 wrote and an admin changed, keeps its headers.

    By hand: after an upgrade, a header that you added in Connectors before is still there.
    """
    owui.config["tool_server.connections"] = [
        {**connection("mcpo-time", "mcpo_sync"), "headers": {"X-Team": "blue"}}
    ]
    owui.run(plugin.instance.persist([connection("mcpo-time", "mcpo_sync")]))
    assert synced(owui)["mcpo-time"]["headers"] == {"X-Team": "blue"}


@pytest.mark.parametrize(
    "value, error",
    [
        ("{", "HEADERS is not JSON"),
        ('["X-Key"]', "HEADERS must be a JSON object"),
        ('{"X-Key": 1}', "HEADERS must be a JSON object"),
    ],
)
def test_bad_headers_are_logged_and_nothing_is_written(owui, plugin, mcpo, caplog, value, error):
    """A HEADERS that is not a JSON object of text values is logged and the sync writes nothing.

    By hand: set HEADERS to "{" and save. The log names the valve, and the tool servers stay as
    they were.
    """
    with caplog.at_level(logging.ERROR):
        configure(owui, mcpo(), HEADERS=value)
    assert synced(owui) == {} and error in caplog.text


# ---- valves ---------------------------------------------------------------------------


def test_the_interval_default_comes_from_the_container(owui, plugin_dir, monkeypatch):
    """MCPO_SYNC_MINUTES in Open-WebUI's environment sets the default interval.

    By hand: set MCPO_SYNC_MINUTES=15 and restart. On a function whose valves were never saved,
    SYNC_INTERVAL_MINUTES shows 15.
    """
    monkeypatch.setenv("MCPO_SYNC_MINUTES", "15")
    assert owui.load(plugin_dir).valves.SYNC_INTERVAL_MINUTES == 15


# ---- pruning only its own -------------------------------------------------------------


def connection(entry_id, managed_by=None):
    info = {"id": entry_id, "name": entry_id}
    if managed_by:
        info["managed_by"] = managed_by
    return {"url": f"http://x/{entry_id}", "info": info}


def persisted(owui, plugin, existing):
    owui.config["tool_server.connections"] = existing
    owui.run(plugin.instance.persist([connection("mcpo-time", "mcpo_sync")]))
    return [c["info"]["id"] for c in owui.config["tool_server.connections"]]


def test_an_admins_grants_stay_and_an_entry_without_grants_gets_the_default(owui, plugin):
    """A synced server whose connection has an access_grants list keeps it, even an empty one
    (admin-only). A connection without the key, such as one that version 0.4.0 wrote, gets the
    grants of this sync.

    By hand: in Connectors, limit mcpo-time to one group and save. Sync again: the group stays.
    Clear the grants of mcpo-other and sync: it stays admin-only.
    """
    owui.config["tool_server.connections"] = [
        {**connection("mcpo-time", "mcpo_sync"), "config": {"access_grants": GROUP}},
        {**connection("mcpo-other", "mcpo_sync"), "config": {"access_grants": []}},
        {**connection("mcpo-old", "mcpo_sync"), "config": {"enable": True}},
    ]
    built = [
        {**connection(i, "mcpo_sync"), "config": {"enable": True, "access_grants": PUBLIC}}
        for i in ("mcpo-time", "mcpo-other", "mcpo-old", "mcpo-new")
    ]
    owui.run(plugin.instance.persist(built))
    got = {
        c["info"]["id"]: c["config"]["access_grants"]
        for c in owui.config["tool_server.connections"]
    }
    assert got == {"mcpo-time": GROUP, "mcpo-other": [], "mcpo-old": PUBLIC, "mcpo-new": PUBLIC}


@pytest.mark.parametrize("declared", [[], GROUP], ids=["admin-only", "group"])
def test_a_servers_own_grants_replace_the_saved_ones_on_every_sync(
    owui, copy, mcpo, caplog, declared
):
    """A server's own access_grants: in config.yaml replaces its saved grants on every sync: an
    empty list makes a public server admin-only, and a group limits it to that group. The log names
    the server, and only when its grants change.

    By hand: sync, so that `other` is public. Declare `access_grants: []` for `other` in config.yaml,
    deploy and sync. `other` is admin-only in Connectors, and the log names it. Make it public in
    Connectors and sync: it is admin-only again. Do the same with a group's grant.
    """
    (copy / "config.yaml").write_text("")
    owui.load(copy)
    configure(owui, mcpo())
    assert saved_grants(owui)["mcpo-other"] == PUBLIC

    (copy / "config.yaml").write_text(
        json.dumps({"servers": {"other": {"access_grants": declared}}})
    )
    instance = owui.load(copy).instance
    for _ in range(2):  # the second time, over a change made in Connectors
        caplog.clear()
        with caplog.at_level(logging.INFO):
            owui.run(instance.sync())
        assert saved_grants(owui) == {
            "mcpo-other": declared,
            "mcpo-time": PUBLIC,
            "mcpo-filesystem": PUBLIC,
        }
        assert "changed the saved access grants of other" in caplog.text
        caplog.clear()
        with caplog.at_level(logging.INFO):
            owui.run(instance.sync())
        assert "changed the saved access grants" not in caplog.text  # nothing changed
        edit(owui, "other", access_grants=PUBLIC)


def test_the_defaults_for_all_servers_do_not_replace_saved_grants(owui, copy, mcpo):
    """The top-level access_grants: and the PUBLIC_READ valve are for new servers. A server with no
    access_grants: of its own keeps its saved grants when they change.

    By hand: sync, so that every server is public. Put a top-level `access_grants: []` in
    config.yaml, deploy, turn PUBLIC_READ off and sync. Every server is still public.
    """
    (copy / "config.yaml").write_text("servers:\n  time: {name: Clock}\n")
    owui.load(copy)
    configure(owui, mcpo())
    before = saved_grants(owui)
    assert before["mcpo-time"] == PUBLIC

    (copy / "config.yaml").write_text("access_grants: []\nservers:\n  time: {name: Clock}\n")
    owui.load(copy)
    configure(owui, mcpo(), PUBLIC_READ=False)
    assert saved_grants(owui) == before


def test_deny_public_servers_takes_the_public_grant_off_a_synced_server(owui, plugin, mcpo, caplog):
    """DENY_PUBLIC_SERVERS also applies to servers that are already synced. Each sync removes the
    public grant of a server that it matches, and keeps its other grants, such as a group's. The
    log names the server.

    By hand: sync, so that every server is public. In Connectors, add a group to `time`. Set
    DENY_PUBLIC_SERVERS to `time|other` and save. `other` is admin-only, `time` is limited to the
    group, and `filesystem` is still public. Make `other` public in Connectors and sync: it is
    admin-only again.
    """
    configure(owui, mcpo())
    want = {"mcpo-other": [], "mcpo-time": GROUP, "mcpo-filesystem": PUBLIC}
    for _ in range(2):  # the second time, over a change made in Connectors
        edit(owui, "other", access_grants=PUBLIC)
        edit(owui, "time", access_grants=PUBLIC + GROUP)
        caplog.clear()
        with caplog.at_level(logging.INFO):
            configure(owui, mcpo(), DENY_PUBLIC_SERVERS="time|other")
        assert saved_grants(owui) == want
        line = next(m for m in caplog.messages if "changed the saved access grants" in m)
        assert "time" in line and "other" in line and "filesystem" not in line


def test_config_grants_win_over_deny_public_servers_on_a_synced_server(owui, copy, mcpo):
    """access_grants: in config.yaml, a server's own or the top-level one, replaces the valves, so
    DENY_PUBLIC_SERVERS does not remove a public grant then.

    By hand: put a public grant for `other` in config.yaml, deploy, set DENY_PUBLIC_SERVERS to
    `other` and sync twice. `other` is public both times.
    """
    for config in ({"servers": {"other": {"access_grants": PUBLIC}}}, {"access_grants": PUBLIC}):
        (copy / "config.yaml").write_text(json.dumps(config))
        owui.load(copy)
        for _ in range(2):
            configure(owui, mcpo(), DENY_PUBLIC_SERVERS="other")
            assert saved_grants(owui)["mcpo-other"] == PUBLIC


def test_what_an_admin_set_on_a_connection_stays(owui, plugin, mcpo, monkeypatch):
    """A sync keeps the off switch, the function filter list and any other config that an admin set
    on a synced connection. MCPO_SERVERS_ENABLED is only for a server that is new.

    By hand: sync. In Connectors, set the function filter list of `time` to `ping`, turn it off and
    save. Sync again: the list is there and `time` is off. Turn it on, set MCPO_SERVERS_ENABLED=false
    in the container, restart, and add a server to mcpo: the new server is off, and `time` is on.
    """
    configure(owui, mcpo("time"))
    mine = {"enable": False, "function_name_filter_list": "ping", "a_later_key": 1}
    edit(owui, "time", **mine)
    configure(owui, mcpo("time"))
    assert synced(owui)["mcpo-time"]["config"] == {**mine, "access_grants": PUBLIC}

    edit(owui, "time", enable=True)
    monkeypatch.setenv("MCPO_SERVERS_ENABLED", "false")
    configure(owui, mcpo("time", "other"))
    assert synced(owui)["mcpo-time"]["config"]["enable"] is True
    assert synced(owui)["mcpo-other"]["config"]["enable"] is False


@pytest.mark.parametrize("declared", [True, False])
def test_a_servers_own_enable_is_set_on_every_sync(owui, copy, mcpo, declared):
    """A server's own enable: in config.yaml replaces the switch in Connectors on every sync, and
    the other settings of the connection stay.

    By hand: put `enable: false` for `other` in config.yaml, deploy and sync. Turn it on in
    Connectors and sync: it is off again. Do the same with `enable: true`.
    """
    (copy / "config.yaml").write_text(json.dumps({"servers": {"other": {"enable": declared}}}))
    owui.load(copy)
    configure(owui, mcpo())
    edit(owui, "other", enable=not declared, function_name_filter_list="read_file")
    configure(owui, mcpo())
    config = synced(owui)["mcpo-other"]["config"]
    assert config["enable"] is declared
    assert config["function_name_filter_list"] == "read_file"


def test_grants_without_persistent_config_come_back_after_a_restart(owui, copy, mcpo, monkeypatch):
    """With ENABLE_PERSISTENT_CONFIG=false a restart forgets the connections, and the grants set in
    Connectors. The sync writes them again: a server that DENY_PUBLIC_SERVERS matches is admin-only,
    and a server with its own access_grants: in config.yaml has those.

    By hand: set ENABLE_PERSISTENT_CONFIG=false, declare a group for `time` in config.yaml, deploy,
    and set DENY_PUBLIC_SERVERS to `other`. Add a group to `other` in Connectors. Restart. `time` is
    limited to its group, and `other` is admin-only: its group is gone.
    """
    from open_webui.models.config import Config

    monkeypatch.setattr(Config, "PERSISTENT_ENABLED", False)
    monkeypatch.setattr(Config, "DEFAULTS", {**Config.DEFAULTS, "tool_server.connections": []})

    def grants_now():
        saved = Config.DEFAULTS["tool_server.connections"]
        return {c["info"]["id"]: c["config"]["access_grants"] for c in saved}

    (copy / "config.yaml").write_text(json.dumps({"servers": {"time": {"access_grants": GROUP}}}))
    owui.load(copy)
    configure(owui, mcpo(), DENY_PUBLIC_SERVERS="other")
    want = {"mcpo-time": GROUP, "mcpo-other": [], "mcpo-filesystem": PUBLIC}
    assert grants_now() == want

    for c in Config.DEFAULTS["tool_server.connections"]:
        if c["info"]["id"] == "mcpo-other":
            c["config"]["access_grants"] = GROUP
    owui.startup()
    assert grants_now() == {**want, "mcpo-other": GROUP}  # kept while the process runs

    Config.DEFAULTS["tool_server.connections"] = []  # what a restart leaves
    owui.startup()
    assert grants_now() == want


def test_it_prunes_only_what_it_wrote(owui, plugin):
    """When it writes the synced servers, it removes only its own (managed_by: mcpo_sync) that mcpo
    no longer has, replaces its current ones, and keeps hand-made ones and other functions'
    ones. It takes over an entry of another function that has the id of a synced server.

    By hand: add a connection by hand under External Tool Servers and sync. Then take a server out of
    mcpo and sync again: that server's connection is gone, yours is still there.
    """
    existing = [
        connection("mcpo-stale", "mcpo_sync"),  # written by this function, gone from mcpo
        connection("mcpo-time", "mcpo_sync"),  # written by this function, being replaced
        connection("manual"),  # hand-made: no marker
        connection("theirs", "some_other_function"),
    ]
    assert persisted(owui, plugin, existing) == ["manual", "theirs", "mcpo-time"]
    collides = [connection("mcpo-time", "some_other_function")]
    assert persisted(owui, plugin, collides) == ["mcpo-time"]
    assert synced(owui)["mcpo-time"]["info"]["managed_by"] == "mcpo_sync"


def test_it_will_not_sync_when_it_cannot_tell_which_function_it_is(owui, plugin_dir, caplog):
    """Loaded under a module name Open-WebUI would never use, it has no function id, so it refuses
    to sync ("cannot tell which function this is") rather than prune every hand-made connection.

    By hand: not repeatable: Open-WebUI always loads a function under its own function id.
    """
    # Loaded under a module name Open-WebUI would never use, so it has no function id.
    from owpp.bundle import bundle_function

    namespace = {"__name__": "not_an_open_webui_module"}
    exec(compile(bundle_function(plugin_dir), "mcpo_sync.py", "exec"), namespace)
    event = namespace["Event"]()
    assert event.owner is None  # a None marker would match, and prune, every hand-made entry

    async def fetch_servers(*args):
        raise AssertionError("must not reach mcpo")

    event.fetch_servers = fetch_servers
    event.valves.MCPO_API_KEY = "key"
    with caplog.at_level(logging.WARNING):
        owui.run(event.sync())
    assert "cannot tell which function this is" in caplog.text


def test_adopted_markers_are_pruned_and_replaced_like_its_own(owui, copy):
    """With plugin.yaml's jobs: adopt_markers naming an earlier sync's markers, that sync's
    entries count as this function's: a stale one is pruned, one with a synced id is replaced,
    and entries of any other marker are left alone.

    By hand: with tool servers left by an earlier sync (marked, say, mcpo-sync), add
    `adopt_markers: [mcpo-sync]` under `jobs:` in plugin.yaml and deploy. Its entries for
    servers mcpo still has are replaced by synced ones, the rest are removed, and hand-made
    entries stay.
    """
    manifest = copy / "plugin.yaml"
    manifest.write_text(
        manifest.read_text().replace(
            "jobs:\n", "jobs:\n  adopt_markers: [mcpo-sync, litellm-mcp-sync]\n"
        )
    )
    existing = [
        connection("old-gone", "mcpo-sync"),  # an earlier sync's, gone from mcpo
        connection("mcpo-time", "mcpo-sync"),  # an earlier sync's, being replaced
        connection("legacy", "litellm-mcp-sync"),
        connection("manual"),
        connection("theirs", "some_other_function"),
    ]
    assert persisted(owui, owui.load(copy), existing) == ["manual", "theirs", "mcpo-time"]
