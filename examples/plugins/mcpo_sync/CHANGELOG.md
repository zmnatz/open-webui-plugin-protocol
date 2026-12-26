# mcpo Sync changelog

## 0.6.0 (2026-12-26)

- **Each server gets its own description.** The sync reads the instructions of the MCP server from mcpo. Before, each description was "`<server>` MCP server via mcpo (OpenAPI)". A `description` in `config.yaml` still replaces it ([names and descriptions](README.md#names-and-descriptions)).

## 0.5.3 (2026-12-26)

- **A server that fails to start keeps its connection, with its grants.** Before, the sync removed the connection, and added it again as new when the server was back. So a server that an admin had restricted in Connectors could come back public. Now a sync removes a connection only when mcpo answers that it does not have the server ([when a sync removes a connection](README.md#when-a-sync-removes-a-connection)).
- **A sync keeps what an admin set on a connection in Connectors.** Before, each sync removed the function filter list, and turned on a server that an admin had turned off.
- **The sync waits for an mcpo that is starting.** mcpo refuses connections until its servers have started. Before, a sync gave up, and the next one was after an interval (60 minutes). Now it asks again every `EMPTY_RETRY_SECONDS`, up to 9 times.
- mcpo's `--path-prefix` works. Before, the sync found no servers.
- A server with a slash in its name, such as `org/x`, is synced. Before, the sync left it out with no message. A name with `:` or `|`, which Open-WebUI cannot use, is now in the log.
- **The top-level `enable` (`MCPO_SERVERS_ENABLED`) is only for a server that is new**, as its comment says. If you change it, the servers that are already synced stay as they are. To set one on every sync, use its own `enable` ([what a sync sets](README.md#what-a-sync-sets-and-keeps)).

## 0.5.2 (2026-12-24)

- **`DENY_PUBLIC_SERVERS` applies to servers that are already synced.** Before, it applied only when a server was new. Now each sync removes the public grant of a server that it matches, and keeps the grants of groups and users ([who may use a server](README.md#who-may-use-a-server)).
- **A server's own `access_grants` in `config.yaml` apply on every sync.** Before, a server that was already public stayed public after you declared it admin-only (`access_grants: []`) or limited it to a group. If you changed the grants of such a server in Connectors, the next sync replaces them.

## 0.5.1 (2026-12-22)

- A sync whose first run fails now starts its schedule, so it tries again at the next interval.
