"""mcpo Sync on the test harness and a stand-in mcpo proxy on localhost.
Run with `owpp test mcpo_sync`."""

import asyncio
import json
import logging
import shutil
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote

import pytest

ROUTES = ["time", "filesystem", "other"]


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    # What the plugin reads from the container; the stand-in mcpo is on localhost, never proxied.
    for name in ("MCPO_SYNC_MINUTES", "MCPO_SERVERS_ENABLED", "MCPO_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    for name in (
        "http_proxy",
        "https_proxy",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "all_proxy",
        "ALL_PROXY",
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def mcpo():
    """An mcpo proxy serving ROUTES, which wants the key "mcpo-key". As mcpo does, it does not list a
    server in "failed" but answers for it, and answers 404 for one that it does not have. "spec_status"
    is the answer for the servers that are not in the list, when it is set. "prefix" is mcpo's
    --path-prefix."""
    state = {"routes": list(ROUTES), "requests": 0, "empty_first": 0}
    state |= {"failed": [], "spec_status": None, "prefix": "/"}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            # "requests" counts the server list, not the specs Open-WebUI reads afterwards.
            state["requests"] += self.path == "/openapi.json"
            if self.headers.get("Authorization") != "Bearer mcpo-key":
                self.send_response(401)
                self.end_headers()
                self.wfile.write(b'{"detail": "bad key"}')
                return
            path = unquote(self.path)
            server = path.removeprefix(state["prefix"]).removesuffix("openapi.json").strip("/")
            if server and server not in state["routes"]:
                status = state["spec_status"] or (200 if server in state["failed"] else 404)
                self.send_response(status)
                self.end_headers()
                self.wfile.write(b'{"info": {}, "paths": {}}')
                return
            routes = [] if state["requests"] <= state["empty_first"] else state["routes"]
            links = "".join(f"\n    - [{r}]({state['prefix']}{r}/docs)" for r in routes)
            info = {"title": "mcpo", "description": f"API\n\n- **available tools**：{links}"}
            body = json.dumps({"info": info, "paths": {}})
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body.encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    ).start()
    state["url"] = f"http://127.0.0.1:{server.server_address[1]}"
    yield state
    server.shutdown()
    server.server_close()


def synced(owui):
    return {c["info"]["id"]: c for c in owui.config.get("tool_server.connections", [])}


def configure(owui, mcpo, **valves):
    owui.set_valves("mcpo_sync", MCPO_BASE_URL=mcpo["url"], MCPO_API_KEY="mcpo-key", **valves)


# ---- a sync end to end ------------------------------------------------------------------


def test_saving_the_valves_syncs_every_mcpo_server_as_a_tool_server(owui, plugin, mcpo):
    """Saving the valves adds each mcpo server as a tool server: id mcpo-<server>, URL
    <base>/<server> with openapi.json, bearer auth with the mcpo key, marked as managed by
    mcpo_sync.

    By hand: set MCPO_BASE_URL and MCPO_API_KEY in the function's valves and save. Admin Settings >
    Integrations > External Tool Servers lists one connection per mcpo server, each at <base>/<server> with
    bearer auth, and the log says `mcpo Sync: N server(s) synced`.
    """
    configure(owui, mcpo)
    got = synced(owui)
    assert sorted(got) == ["mcpo-filesystem", "mcpo-other", "mcpo-time"]
    time = got["mcpo-time"]
    assert time["url"] == f"{mcpo['url']}/time" and time["path"] == "openapi.json"
    assert time["auth_type"] == "bearer" and time["key"] == "mcpo-key"
    assert time["info"]["managed_by"] == "mcpo_sync"


def test_startup_syncs_too_and_a_server_gone_from_mcpo_is_pruned(owui, plugin, mcpo):
    """It also syncs when Open-WebUI starts, and removes the connection of a server that mcpo no
    longer has.

    By hand: take a server out of mcpo's config, restart mcpo, then restart Open-WebUI. That
    server's connection is gone from External Tool Servers and the rest are still there.
    """
    configure(owui, mcpo)
    mcpo["routes"] = ["time"]
    owui.startup()
    assert list(synced(owui)) == ["mcpo-time"]


def test_mcpo_can_serve_under_a_path_prefix(owui, plugin, mcpo):
    """With mcpo's --path-prefix, each connection's URL has the prefix. MCPO_BASE_URL does not have
    it. A server that is gone is pruned, and one that failed to start stays.

    By hand: run mcpo with `--path-prefix /mcp/` and sync. The servers are listed, each at
    <base>/mcp/<server>, and their tools work in a chat.
    """
    mcpo["prefix"] = "/mcp/"
    configure(owui, mcpo)
    assert synced(owui)["mcpo-time"]["url"] == f"{mcpo['url']}/mcp/time"
    mcpo.update(routes=["time"], failed=["other"])
    owui.startup()
    assert sorted(synced(owui)) == ["mcpo-other", "mcpo-time"]


@pytest.mark.parametrize("prefix", ["/", "/mcp/"])
def test_a_server_name_can_have_a_slash_or_a_space(owui, plugin, mcpo, prefix):
    """A server whose name in mcpo's config has a slash or a space is synced under that name, and
    the valves match the name.

    By hand: name a server `org/x` in mcpo's config, restart mcpo and sync. It is listed as
    `org/x (mcpo)`, and its tools work in a chat.
    """
    mcpo.update(routes=["org/x", "my time", "time"], prefix=prefix)
    configure(owui, mcpo, DENY_PUBLIC_SERVERS="^org/x$", EXCLUDE_SERVERS="time")
    got = synced(owui)
    assert sorted(got) == ["mcpo-my time", "mcpo-org/x"]
    assert got["mcpo-org/x"]["url"] == f"{mcpo['url']}{prefix}org/x"
    assert got["mcpo-org/x"]["info"]["name"] == "org/x (mcpo)"
    assert got["mcpo-my time"]["url"] == f"{mcpo['url']}{prefix}my%20time"
    assert saved_grants(owui) == {"mcpo-org/x": [], "mcpo-my time": PUBLIC}


def test_a_server_that_failed_to_start_keeps_its_connection(owui, plugin, mcpo, caplog):
    """mcpo does not list a server that failed to start, but still answers for it. Its connection
    stays as it is, with what an admin set, and the log names it. When it is back, it has the same
    grants.

    By hand: sync, and limit `other` to a group in Connectors. Give `other` a command that fails in
    mcpo's config, restart mcpo and sync: the connection is still there, and the log has a warning.
    Repair it, restart mcpo and sync: `other` is still limited to the group.
    """
    configure(owui, mcpo)
    edit(owui, "other", access_grants=GROUP)
    before = synced(owui)["mcpo-other"]
    mcpo.update(routes=["time"], failed=["other"])
    with caplog.at_level(logging.WARNING):
        owui.startup()
    assert sorted(synced(owui)) == ["mcpo-other", "mcpo-time"]  # filesystem answers 404
    assert synced(owui)["mcpo-other"] == before
    assert "Their connections stay: other" in caplog.text

    mcpo.update(routes=["time", "other"], failed=[])
    owui.startup()
    assert saved_grants(owui)["mcpo-other"] == GROUP


def test_no_clear_answer_prunes_nothing(owui, plugin, mcpo):
    """Only a 404 from mcpo removes a connection. When mcpo has an error, the connection stays.

    By hand: needs an mcpo that lists its servers and then fails; run this test instead.
    """
    configure(owui, mcpo)
    mcpo.update(routes=["time"], spec_status=503)
    owui.startup()
    assert len(synced(owui)) == 3


def test_a_timeout_prunes_nothing(owui, plugin, mcpo, monkeypatch):
    """When mcpo does not answer for a server in REQUEST_TIMEOUT seconds, its connection stays.

    By hand: needs an mcpo that lists its servers and then hangs; run this test instead.
    """
    configure(owui, mcpo)
    mcpo["routes"] = ["time"]

    def no_answer(*args, **kwargs):
        raise TimeoutError

    import aiohttp

    real = aiohttp.ClientSession.get
    monkeypatch.setattr(
        aiohttp.ClientSession,
        "get",
        lambda self, url, **kw: no_answer() if "/other/" in str(url) else real(self, url, **kw),
    )
    owui.startup()
    assert sorted(synced(owui)) == ["mcpo-other", "mcpo-time"]


def test_a_server_that_a_valve_leaves_out_is_pruned_also_when_it_failed(owui, plugin, mcpo):
    """A server that EXCLUDE_SERVERS leaves out loses its connection, also when it failed to start.

    By hand: sync, then set EXCLUDE_SERVERS to `other` and save: its connection is gone.
    """
    configure(owui, mcpo)
    mcpo.update(routes=["time"], failed=["other"])
    configure(owui, mcpo, EXCLUDE_SERVERS="other")
    assert sorted(synced(owui)) == ["mcpo-time"]


def test_include_and_exclude_pick_the_servers(owui, plugin, mcpo):
    """INCLUDE_SERVERS limits the sync to the servers it lists, and EXCLUDE_SERVERS takes servers
    out again; exclude wins.

    By hand: set INCLUDE_SERVERS to "time, other" and EXCLUDE_SERVERS to "other", and save. Only
    mcpo-time is synced.
    """
    configure(owui, mcpo, INCLUDE_SERVERS="time, other", EXCLUDE_SERVERS="other")
    assert list(synced(owui)) == ["mcpo-time"]


def test_the_key_can_come_from_the_container(owui, plugin, mcpo, monkeypatch):
    """With the MCPO_API_KEY valve empty, the key comes from Open-WebUI's MCPO_API_KEY environment
    variable.

    By hand: leave the valve empty, set MCPO_API_KEY in Open-WebUI's environment, restart and
    save the valves. The servers are synced.
    """
    monkeypatch.setenv("MCPO_API_KEY", "mcpo-key")
    owui.set_valves("mcpo_sync", MCPO_BASE_URL=mcpo["url"])
    assert "mcpo-time" in synced(owui)


def test_without_a_key_it_does_not_call_mcpo(owui, plugin, mcpo, caplog):
    """With no key anywhere, it does not call mcpo, writes nothing, and logs "MCPO_API_KEY not
    set".

    By hand: clear the valve and the variable, and save the valves. Nothing is added to External
    Tools, the log has the warning, and mcpo's log shows no request.
    """
    with caplog.at_level(logging.WARNING):
        owui.set_valves("mcpo_sync", MCPO_BASE_URL=mcpo["url"])
    assert mcpo["requests"] == 0 and synced(owui) == {}
    assert "MCPO_API_KEY not set" in caplog.text


def test_a_refused_key_is_logged_and_nothing_is_written(owui, plugin, mcpo, caplog):
    """If mcpo refuses the key, the error (HTTP 401) is logged and the tool servers, including
    hand-made ones, are left as they were.

    By hand: add a connection by hand under External Tool Servers, set a wrong MCPO_API_KEY and save.
    The log shows HTTP 401 and your connection is untouched.
    """
    owui.config["tool_server.connections"] = [{"url": "x", "info": {"id": "manual"}}]
    with caplog.at_level(logging.ERROR):
        owui.set_valves("mcpo_sync", MCPO_BASE_URL=mcpo["url"], MCPO_API_KEY="wrong")
    assert "HTTP 401" in caplog.text
    assert list(synced(owui)) == ["manual"]


def test_an_mcpo_that_lists_no_servers_leaves_the_tool_servers_alone(owui, plugin, mcpo, caplog):
    """If mcpo still lists no servers when it is asked again (it can while it starts or reloads its
    config), nothing is pruned: the servers synced before stay, and the log says mcpo lists no
    servers.

    By hand: point mcpo at an empty config, restart mcpo and wait for the next sync. External Tool
    Servers still lists the earlier connections, and the log has the warning.
    """
    configure(owui, mcpo, EMPTY_RETRY_SECONDS=1)
    before = mcpo["requests"]
    mcpo["routes"] = []
    with caplog.at_level(logging.WARNING):
        owui.startup()
        owui.run(asyncio.sleep(1.5))  # the harness does not wait for a sleeping sync
    assert mcpo["requests"] == before + 2  # it asked again
    assert sorted(synced(owui)) == ["mcpo-filesystem", "mcpo-other", "mcpo-time"]
    assert "lists no servers; leaving" in caplog.text


def test_it_asks_again_when_mcpo_lists_no_servers_and_syncs_the_answer(owui, plugin, mcpo):
    """When mcpo lists no servers, it asks again after EMPTY_RETRY_SECONDS and syncs what the second
    answer lists.

    By hand: restart mcpo and save the valves while it starts. The log says `asking again`, then
    `N server(s) synced`.
    """
    mcpo["empty_first"] = 1
    configure(owui, mcpo, EMPTY_RETRY_SECONDS=1)
    owui.run(asyncio.sleep(1.5))  # the harness does not wait for a sleeping sync
    assert mcpo["requests"] == 2
    assert sorted(synced(owui)) == ["mcpo-filesystem", "mcpo-other", "mcpo-time"]


def test_with_no_retry_an_empty_list_is_asked_once(owui, plugin, mcpo):
    """With EMPTY_RETRY_SECONDS at 0, it asks mcpo once and writes nothing for an empty list.

    By hand: set EMPTY_RETRY_SECONDS to 0, point mcpo at an empty config and save. The log has no
    `asking again`.
    """
    mcpo["empty_first"] = 1
    configure(owui, mcpo, EMPTY_RETRY_SECONDS=0)
    assert mcpo["requests"] == 1 and synced(owui) == {}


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
    mcpo["routes"] = ["time"]
    configure(owui, mcpo)
    assert listed(owui) == ["mcpo-time"]
    mcpo["routes"] = ["time", "other"]
    owui.startup()
    assert listed(owui) == ["mcpo-other", "mcpo-time"]


def test_a_sync_rewrites_the_tool_list_that_replicas_share(owui, plugin, mcpo, monkeypatch):
    """With Redis, a sync writes the rebuilt tool list to the key that every replica reads.

    By hand: with two replicas and Redis, add a server to mcpo and save the valves. Each replica
    lists the new server.
    """
    redis = FakeRedis()
    monkeypatch.setattr(owui.app.state, "redis", redis, raising=False)
    configure(owui, mcpo)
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

    configure(owui, mcpo)
    assert names() == {"mcpo-time": "Clock", "mcpo-other": "other (mcpo)"}
    configure(owui, mcpo, NAME_SUFFIX="")
    assert names() == {"mcpo-time": "Clock", "mcpo-other": "other"}
    configure(owui, mcpo, NAME_SUFFIX="[home]")
    assert names() == {"mcpo-time": "Clock", "mcpo-other": "other [home]"}


# ---- what it writes -------------------------------------------------------------------


def connections(plugin, routes=ROUTES):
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


def test_the_default_enable_comes_from_the_container(plugin, monkeypatch):
    """MCPO_SERVERS_ENABLED=false makes the servers config.yaml does not mention start switched
    off.

    By hand: set MCPO_SERVERS_ENABLED=false in Open-WebUI's environment, restart and sync. The
    servers config.yaml does not mention are listed, switched off.
    """
    monkeypatch.setenv("MCPO_SERVERS_ENABLED", "false")
    assert connections(plugin)["mcpo-other"]["config"]["enable"] is False


@pytest.fixture
def copy(tmp_path, plugin_dir):
    folder = tmp_path / "mcpo_sync"
    shutil.copytree(plugin_dir, folder, ignore=shutil.ignore_patterns("tests"))
    return folder


def test_a_changed_config_changes_what_is_synced(owui, copy):
    """Editing config.yaml changes the sync: a top-level enable: false switches every server off by
    default, and a server's own entry can switch it on and rename it.

    By hand: change config.yaml to the text above, deploy, and save the valves. mcpo-time is
    off, and mcpo-other is on and named Other.
    """
    (copy / "config.yaml").write_text(
        "enable: false\nservers:\n  other: {enable: true, name: Other}\n"
    )
    got = connections(owui.load(copy))
    assert got["mcpo-time"]["config"]["enable"] is False  # the global default flipped
    assert got["mcpo-other"]["config"]["enable"] is True
    assert got["mcpo-other"]["info"]["name"] == "Other"


@pytest.mark.parametrize(
    "config", ["servers: [time, filesystem]\n", "servers:\n  time: just-a-string\n"]
)
def test_a_malformed_servers_entry_is_ignored_not_fatal(owui, copy, config):
    """A servers: that is a list, or a server given as a plain string, is ignored rather than
    breaking the sync, and the defaults apply.

    By hand: put `servers: [time, filesystem]` in config.yaml, deploy and save the valves. The
    sync works and the names are the defaults ("time (mcpo)").
    """
    (copy / "config.yaml").write_text(config)
    assert connections(owui.load(copy))["mcpo-time"]["info"]["name"] == "time (mcpo)"


def test_an_empty_config_leaves_the_defaults(owui, copy):
    """With an empty config.yaml, every server is enabled with the default name.

    By hand: empty config.yaml, deploy and sync. Every server is on, named "<server> (mcpo)".
    """
    (copy / "config.yaml").write_text("")
    got = connections(owui.load(copy))
    assert all(c["config"]["enable"] is True for c in got.values())
    assert got["mcpo-time"]["info"]["name"] == "time (mcpo)"


PUBLIC = [{"principal_type": "user", "principal_id": "*", "permission": "read"}]


def test_every_user_may_use_a_synced_server_by_default(plugin):
    """Each synced connection grants read to every user. Open-WebUI 0.14.0 keeps a connection
    with no grants admin-only, so users would not see the server in a chat.

    By hand: sync, then sign in as a user who is not an admin. The mcpo servers are in the chat's
    Tools menu.
    """
    assert all(c["config"]["access_grants"] == PUBLIC for c in connections(plugin).values())


def test_config_sets_the_grants_for_all_servers_and_for_one(owui, copy):
    """A top-level access_grants: in config.yaml replaces the default for every server, and a
    server's own access_grants: replaces that. An empty list makes a server admin-only.

    By hand: put the text above in config.yaml, deploy and save the valves. time is limited to
    the group, other is admin-only, and filesystem has the group's grant.
    """
    group = [{"principal_type": "group", "principal_id": "g1", "permission": "read"}]
    (copy / "config.yaml").write_text(
        "access_grants: [{principal_type: group, principal_id: g1, permission: read}]\n"
        "servers:\n  other: {access_grants: []}\n"
        "  time: {access_grants: [{principal_type: user, principal_id: '*', permission: read}]}\n"
    )
    got = connections(owui.load(copy))
    assert got["mcpo-filesystem"]["config"]["access_grants"] == group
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
        configure(owui, mcpo, DENY_PUBLIC_SERVERS="(")
    assert synced(owui) == {} and "DENY_PUBLIC_SERVERS is not a regular expression" in caplog.text


# ---- headers --------------------------------------------------------------------------

PER_USER = {"X-Mcpo-Key": "{{user.variables.mcpo_key}}", "X-User": "{{USER_EMAIL}}"}


def test_headers_go_on_every_synced_server(owui, plugin, mcpo):
    """HEADERS puts its headers, Open-WebUI's templates included, on each synced server, and keeps
    the mcpo key. Without HEADERS, a server has no headers.

    By hand: set HEADERS to {"X-User": "{{USER_EMAIL}}"} and save. In External Tool Servers, each
    mcpo server shows the header. mcpo receives each user's email in X-User.
    """
    configure(owui, mcpo)
    assert "headers" not in synced(owui)["mcpo-time"]
    configure(owui, mcpo, HEADERS=json.dumps(PER_USER))
    for server in synced(owui).values():
        assert server["headers"] == PER_USER
        assert server["auth_type"] == "bearer" and server["key"] == "mcpo-key"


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
    configure(owui, mcpo, HEADERS=json.dumps(PER_USER))
    sent = sent_headers(owui, synced(owui)["mcpo-time"], mcpo_key="ada-key")
    assert sent["Authorization"] == "Bearer mcpo-key"
    assert sent["X-Mcpo-Key"] == "ada-key" and sent["X-User"] == "ada@example.com"
    own_key = {"Authorization": "Bearer {{user.variables.mcpo_key}}"}
    configure(owui, mcpo, HEADERS=json.dumps(own_key))
    sent = sent_headers(owui, synced(owui)["mcpo-time"], mcpo_key="ada-key")
    assert sent["Authorization"] == "Bearer ada-key"


def test_headers_added_by_hand_stay_and_a_header_taken_out_of_the_valve_goes(owui, plugin, mcpo):
    """A header an admin added in Connectors stays at each sync. A header the sync wrote follows
    HEADERS: a new value replaces it, and a name taken out of HEADERS goes.

    By hand: add the header X-Team to mcpo-time in Connectors and sync: it stays. Take X-User out
    of HEADERS and save: X-User goes from each server, and X-Team stays.
    """
    configure(owui, mcpo, HEADERS=json.dumps(PER_USER))
    saved = owui.config["tool_server.connections"]
    for c in saved:
        if c["info"]["id"] == "mcpo-time":
            c["headers"] = {**c["headers"], "X-Team": "blue"}
    owui.config["tool_server.connections"] = saved
    configure(owui, mcpo, HEADERS=json.dumps({"X-Mcpo-Key": "{{user.variables.key}}"}))
    got = synced(owui)
    assert got["mcpo-time"]["headers"] == {"X-Team": "blue", "X-Mcpo-Key": "{{user.variables.key}}"}
    assert got["mcpo-other"]["headers"] == {"X-Mcpo-Key": "{{user.variables.key}}"}
    configure(owui, mcpo, HEADERS="")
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
        configure(owui, mcpo, HEADERS=value)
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


def persisted(owui, plugin, existing, prune=True, synced_ids=("mcpo-time",)):
    owui.config["tool_server.connections"] = existing
    plugin.instance.valves.PRUNE_MANAGED = prune
    owui.run(plugin.instance.persist([connection(i, "mcpo_sync") for i in synced_ids]))
    return [c["info"]["id"] for c in owui.config["tool_server.connections"]]


def test_an_admins_grants_stay_and_an_entry_without_grants_gets_the_default(owui, plugin):
    """A synced server whose connection has an access_grants list keeps it, even an empty one
    (admin-only). A connection without the key, such as one that version 0.4.0 wrote, gets the
    grants of this sync.

    By hand: in Connectors, limit mcpo-time to one group and save. Sync again: the group stays.
    Clear the grants of mcpo-other and sync: it stays admin-only.
    """
    group = [{"principal_type": "group", "principal_id": "g1", "permission": "read"}]
    owui.config["tool_server.connections"] = [
        {**connection("mcpo-time", "mcpo_sync"), "config": {"access_grants": group}},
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
    assert got == {"mcpo-time": group, "mcpo-other": [], "mcpo-old": PUBLIC, "mcpo-new": PUBLIC}


GROUP = [{"principal_type": "group", "principal_id": "g1", "permission": "read"}]


def saved_grants(owui):
    return {id_: c["config"]["access_grants"] for id_, c in synced(owui).items()}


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
    configure(owui, mcpo)
    assert saved_grants(owui)["mcpo-other"] == PUBLIC

    (copy / "config.yaml").write_text(
        json.dumps({"servers": {"other": {"access_grants": declared}}})
    )
    instance = owui.load(copy).instance
    for _ in range(2):  # the second time, over a change made in Connectors
        caplog.clear()
        with caplog.at_level(logging.INFO):
            configure(owui, mcpo)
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
        changed = owui.config["tool_server.connections"]
        for c in changed:
            if c["info"]["id"] == "mcpo-other":
                c["config"]["access_grants"] = PUBLIC
        owui.config["tool_server.connections"] = changed


def test_the_defaults_for_all_servers_do_not_replace_saved_grants(owui, copy, mcpo):
    """The top-level access_grants: and the PUBLIC_READ valve are for new servers. A server with no
    access_grants: of its own keeps its saved grants when they change.

    By hand: sync, so that every server is public. Put a top-level `access_grants: []` in
    config.yaml, deploy, turn PUBLIC_READ off and sync. Every server is still public.
    """
    (copy / "config.yaml").write_text("servers:\n  time: {name: Clock}\n")
    owui.load(copy)
    configure(owui, mcpo)
    before = saved_grants(owui)
    assert before["mcpo-time"] == PUBLIC

    (copy / "config.yaml").write_text("access_grants: []\nservers:\n  time: {name: Clock}\n")
    owui.load(copy)
    configure(owui, mcpo, PUBLIC_READ=False)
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
    configure(owui, mcpo)
    want = {"mcpo-other": [], "mcpo-time": GROUP, "mcpo-filesystem": PUBLIC}
    for _ in range(2):  # the second time, over a change made in Connectors
        saved = owui.config["tool_server.connections"]
        for c in saved:
            extra = GROUP if c["info"]["id"] == "mcpo-time" else []
            c["config"]["access_grants"] = PUBLIC + extra
        owui.config["tool_server.connections"] = saved
        caplog.clear()
        with caplog.at_level(logging.INFO):
            configure(owui, mcpo, DENY_PUBLIC_SERVERS="time|other")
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
            configure(owui, mcpo, DENY_PUBLIC_SERVERS="other")
            assert saved_grants(owui)["mcpo-other"] == PUBLIC


def edit(owui, server, **config):
    """Change a synced connection's config, as an admin does in Connectors."""
    saved = owui.config["tool_server.connections"]
    for c in saved:
        if c["info"]["id"] == f"mcpo-{server}":
            c["config"].update(config)
    owui.config["tool_server.connections"] = saved


def test_what_an_admin_set_on_a_connection_stays(owui, copy, mcpo, monkeypatch):
    """A sync keeps the off switch, the function filter list and any other config that an admin set
    on a synced connection. The top-level enable: is only for a server that is new.

    By hand: sync, so that `other` is on. In Connectors, set its function filter list to `read_file`,
    turn it off and save. Sync again: the list is there and `other` is off. Set
    MCPO_SERVERS_ENABLED=false in the container, restart, and add a server to mcpo: the new server is
    off, and `time` is still on.
    """
    (copy / "config.yaml").write_text("enable: ${MCPO_SERVERS_ENABLED:-true}\n")
    owui.load(copy)
    mcpo["routes"] = ["time", "other"]
    configure(owui, mcpo)
    mine = {"enable": False, "function_name_filter_list": "read_file", "a_later_key": 1}
    edit(owui, "other", **mine)

    monkeypatch.setenv("MCPO_SERVERS_ENABLED", "false")
    mcpo["routes"] = ["time", "other", "new"]
    configure(owui, mcpo)
    got = {id_: c["config"] for id_, c in synced(owui).items()}
    assert got["mcpo-other"] == {**mine, "access_grants": PUBLIC}
    assert got["mcpo-time"]["enable"] is True
    assert got["mcpo-new"]["enable"] is False


@pytest.mark.parametrize("declared", [True, False])
def test_a_servers_own_enable_is_set_on_every_sync(owui, copy, mcpo, declared):
    """A server's own enable: in config.yaml replaces the switch in Connectors on every sync, and
    the other settings of the connection stay.

    By hand: put `enable: false` for `other` in config.yaml, deploy and sync. Turn it on in
    Connectors and sync: it is off again. Do the same with `enable: true`.
    """
    (copy / "config.yaml").write_text(json.dumps({"servers": {"other": {"enable": declared}}}))
    owui.load(copy)
    configure(owui, mcpo)
    edit(owui, "other", enable=not declared, function_name_filter_list="read_file")
    configure(owui, mcpo)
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
    configure(owui, mcpo, DENY_PUBLIC_SERVERS="other")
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
    ones.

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


def test_without_adopt_markers_another_syncs_entries_are_kept(owui, plugin):
    """By default nothing is adopted: an earlier sync's entries stay unless their id collides
    with a synced server.

    By hand: with no `adopt_markers` in plugin.yaml, sync. Entries another sync wrote are still listed,
    except one with the same id as a synced server, which is replaced.
    """
    existing = [connection("old-gone", "mcpo-sync"), connection("mcpo-time", "mcpo-sync")]
    assert persisted(owui, plugin, existing) == ["old-gone", "mcpo-time"]
