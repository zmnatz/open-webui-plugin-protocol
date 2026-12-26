# mcpo Sync

An **event** function that writes the servers an [mcpo](https://github.com/open-webui/mcpo) proxy serves into Open-WebUI as OpenAPI tool servers, so the tool list follows mcpo's config instead of being typed into the admin UI.

It shows the scheduled-sync pattern: `class Event(PluginScheduledSync)` from the `jobs` library (the `jobs:` section of `plugin.yaml`) runs `sync()` at startup, when the function is enabled or its valves are saved, and then every `SYNC_INTERVAL_MINUTES` (default 60, on one worker; 0 turns the repeat off). It only touches tool-server entries it created (marked `managed_by` with this function's own id) and [removes stale ones](#when-a-sync-removes-a-connection) when `PRUNE_MANAGED` is on. mcpo refuses connections while it starts, so the sync asks again every `EMPTY_RETRY_SECONDS` (default 30), up to 9 times. It asks an mcpo that lists no servers again once. If mcpo still lists none, nothing changes: to remove every synced server, delete them in the admin UI.

Per-server overrides ship in `config.yaml`, read with `plugin_config()` (the `config` library, added automatically by the file): a display `name`, a `description`, or `enable` for each server, and a global `enable` for new servers. `access_grants` sets [who may use the servers](#who-may-use-a-server), for all of them or for one. They are structured data, so they are a file rather than valves; change them and redeploy.

Two settings can come from the Open-WebUI container's environment, written as templates in the files: `MCPO_SYNC_MINUTES` (the interval valve's default, `jobs:` in `plugin.yaml`, default 60) and `MCPO_SERVERS_ENABLED` (`enable:` in `config.yaml`, default `true`). They are read when the plugin loads inside the container, never when it is deployed. `owpp check mcpo_sync` lists them.

Valves: `MCPO_BASE_URL` (default `http://mcpo:8000`), `MCPO_API_KEY` (empty uses the container's `MCPO_API_KEY` environment variable), `INCLUDE_SERVERS`, `EXCLUDE_SERVERS`, `NAME_SUFFIX`, `PUBLIC_READ`, `ALLOW_PUBLIC_SERVERS`, `DENY_PUBLIC_SERVERS`, `HEADERS`, `PRUNE_MANAGED`, `REQUEST_TIMEOUT`, `EMPTY_RETRY_SECONDS`, `SYNC_INTERVAL_MINUTES`.

### Names and descriptions

**Names.** The tool list shows each server as `<server> (mcpo)`. `NAME_SUFFIX` sets the text after the name, and an empty value adds none. A `name` in `config.yaml` is used as it is. A change applies to all synced servers at the next sync.

**Descriptions.** The sync takes the first of these that is there:

1. The `description` of the server in `config.yaml`.
2. What mcpo says about the server: the `instructions` of the MCP server, or "`<name>` MCP Server" with its own name if it has none.
3. "`<server>` MCP server via mcpo (OpenAPI)".

At each sync, it reads the `openapi.json` of all servers at the same time. If it cannot read one, that server keeps the description that it has, and the log names it.

From `config.yaml` come only the settings that mcpo does not have: other names, grants and `enable`.

### Who may use a server

Open-WebUI 0.14.0 keeps a connection with no grants admin-only. With `PUBLIC_READ` on (the default), each synced server gets a public read grant, so users who are not admins can use it. Two valves narrow this, as `ALLOW_MODELS` and `DENY_MODELS` do in [LiteLLM Model Sync](../litellm_model_sync/README.md#allow-and-deny-lists):

- `DENY_PUBLIC_SERVERS` lists the servers that are never public. A server that it matches is admin-only, unless you give it to a group or a user in Connectors.
- `ALLOW_PUBLIC_SERVERS` keeps each server that it does not match admin-only. An empty value matches all.

Each valve is one regular expression, searched for anywhere in the mcpo server name, ignoring case, such as `filesystem|^test-`.

To make a server admin-only, add its name to `DENY_PUBLIC_SERVERS`. To limit it to a group, also add the group to its connection in Connectors.

With `ENABLE_PERSISTENT_CONFIG=false`, Open-WebUI forgets a group that you set in Connectors when it restarts. Then declare the grants in `config.yaml`, which also works with persistent config:

```yaml
servers:
  filesystem:
    access_grants: []   # admin-only
  fetch:
    access_grants:      # only the members of this group, and admins
      - {principal_type: group, principal_id: <group id>, permission: read}
```

Where the grants are set decides when the sync applies them:

- **A server's own `access_grants`** apply on every sync. They replace the saved grants, so a change in Connectors lasts until the next sync.
- **`DENY_PUBLIC_SERVERS`** applies on every sync. It removes the public grant, and keeps the grants of groups and users.
- **The top-level `access_grants`, `PUBLIC_READ` and `ALLOW_PUBLIC_SERVERS`** apply only when a server is new. After that, the sync keeps the saved grants, even an empty list.

Both kinds of `access_grants` replace the valves, also `DENY_PUBLIC_SERVERS`. The log names each server whose saved grants the sync changed.

If you remove a server from `DENY_PUBLIC_SERVERS`, or remove its own `access_grants`, its saved grants stay. Change them in Connectors.

### What mcpo must have

- **A config file** (`--config`). An mcpo that runs one server from its command line publishes no list of servers, so there is nothing to sync.
- **An API key** (`--api-key`). Without one, anyone who can reach mcpo can use each server, whatever its grants are. The sync does not run without a key.
- **No `:` or `|` in the name of a server.** Open-WebUI cannot use such a tool server. The sync leaves it out, and the log names it.

`MCPO_BASE_URL` is mcpo's address without its `--path-prefix`. The sync reads the prefix from mcpo's list.

### Which tools a server has

To hide a tool, use `disabledTools` in mcpo's own config, not this plugin. Then mcpo does not serve the tool to any client:

```json
"mcpServers": {
  "time": {
    "command": "uvx",
    "args": ["mcp-server-time"],
    "disabledTools": ["convert_time"]
  }
}
```

- It applies to all users, also to admins. To give more tools to some users, put the server in mcpo's config two times, with two names and different `disabledTools`. Then set [who may use](#who-may-use-a-server) each one.
- It hides only the names in the list. When an upgrade of the server adds a tool, mcpo serves it. To make a server read-only, also limit its own credentials, such as its API key.
- Restart mcpo after each change to its config, also with `--hot-reload`. mcpo makes its list of servers only when it starts, so a sync does not see a server that a hot reload added. In some versions, a hot reload also keeps a tool that you disabled.

The function filter list of a connection in Connectors hides tools only in Open-WebUI.

### What a sync sets and keeps

| On each synced connection | What a sync does |
| --- | --- |
| URL, key, name and description | Sets them on every sync. |
| On or off | Sets a server's own `enable` in `config.yaml` on every sync. If it has none, the switch in Connectors stays. |
| Access grants | See [who may use a server](#who-may-use-a-server). |
| Headers | See [headers](#headers-and-other-settings). |
| The function filter list, and all other `config` settings | Keeps them. |

### When a sync removes a connection

With `PRUNE_MANAGED` on, a sync removes the connections of servers that are not in mcpo's config, or that `INCLUDE_SERVERS` or `EXCLUDE_SERVERS` leaves out.

mcpo does not list a server that failed to start, for example because its service is down. Before a sync removes a connection, it asks mcpo for that server. Only a 404 answer removes it. If mcpo gives any other answer, or none, the connection stays with all its settings, and the log names the server. Its tools are back after you repair the server, restart mcpo and sync.

### Headers and other settings

**Headers for each user.** `HEADERS` is a JSON object of headers that the sync puts on every synced server. Open-WebUI fills in its templates each time a user calls a tool:

- `{{user.variables.NAME}}` is a variable that each user sets in **Settings > Profile**. If a user has not set it, Open-WebUI sends an empty value.
- `{{USER_ID}}`, `{{USER_EMAIL}}`, `{{USER_NAME}}`, `{{USER_ROLE}}` and `{{USER_GROUPS}}` describe the user.

For example, `{"X-User": "{{USER_EMAIL}}"}` tells a proxy in front of mcpo who calls. An `Authorization` header replaces the mcpo key, so each user can send their own key: `{"Authorization": "Bearer {{user.variables.mcpo_key}}"}`. Tell your users the name of each variable to set.

A header that an admin adds in Connectors stays at each sync. A header that the sync wrote follows `HEADERS`. If you remove a name from `HEADERS`, the next sync removes that header. To change a header that `HEADERS` sets, change the valve, not Connectors.

**The tool list.** After it writes the connections, the sync rebuilds the tool list that Open-WebUI caches. You do not have to save the Connectors page.

**More than one worker or replica** needs Redis, so that each one reads the same tool list. With `ENABLE_PERSISTENT_CONFIG=false`, each replica keeps its own connections in memory and runs its own sync, and these limits apply:

- A new or removed server reaches all replicas within one sync interval.
- If you enable the function after startup, restart the other replicas.
- Set grants with the valves or `config.yaml`, and a group only with `config.yaml`. A grant set in Connectors stays on one replica, until it restarts.

**Moving from another sync.** Entries an earlier sync wrote carry its marker, not this function's id, so they are never pruned (only one whose id collides with a synced server is replaced). Name that marker in `plugin.yaml` and deploy, and they are treated as this function's own from the next sync on:

```yaml
jobs:
  adopt_markers: [mcpo-sync]   # an earlier sync's managed_by markers
```

It is part of the plugin's definition, not a valve: which sync this one succeeds is fixed by the deployment, not changed in the UI ([plugin format](../../../docs/plugin-format.md#jobs)).

## Test

- `owpp check mcpo_sync` bundles it exactly as the deploy does, compiles it and lists names it uses but never defines (the function and any tool it embeds).
- `owpp bundle mcpo_sync out.py` writes the deployed code to read or diff.
- `owpp test mcpo_sync` runs `tests/` against the real Open-WebUI, in process (docs/testing.md).
- On a live Open-WebUI: save the valves, then Admin Settings > Integrations > External Tool Servers lists the mcpo servers, and the log shows `mcpo Sync: N server(s) synced`.

## Deploy

- Function type: **event**.
- `owpp deploy --only mcpo_sync --dry-run`, then without `--dry-run`. A single-plugin deploy never prunes.
