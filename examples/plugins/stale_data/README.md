# Stale Data Dashboard

An event function that serves a read-only page at `/stale-data` listing chats, notes, files, canvases and artifacts older than `STALE_THRESHOLD_HOURS` (default 1), with owner, size and the chats a file is attached to. Adapted from a hand-written flat file; it now mounts through the `routes` library (`include: [routes]`), so a saved edit replaces its own route and a changed `DASHBOARD_PATH` drops the old one.

It is **admin-only**, and that is marked on the route, not coded: the handler takes `user: PluginAdmin`, which the `routes` library enforces, because the page lists every user's chat titles, notes and file names. Without a session it answers 401, to a signed-in non-admin 403, and 404 once the function is disabled. There is no valve to open it up, and no public option at all. The earlier flat file had no check.

**Archived users.** Open-WebUI v0.14.1 lets an admin archive a user. The user can no longer sign in, but their data stays. The page lists each archived user, with the date and the number of chats, notes, files, canvases and artifacts that they still own, of any age. In the other tables, an archived owner shows as "Name (archived)". Canvases and artifacts also came in v0.14.1, so the function needs Open-WebUI v0.14.1 or newer.

Valves: `DASHBOARD_PATH`, `STALE_THRESHOLD_HOURS`. Not a global function: event functions do not use `global`.

## Test

- `owpp check stale_data` bundles it exactly as the deploy does, compiles it and lists names it uses but never defines (the function and any tool it embeds).
- `owpp bundle stale_data out.py` writes the deployed code to read or diff.
- `owpp test stale_data` runs `tests/` against the real Open-WebUI, in process (docs/testing.md).
- On a live Open-WebUI: open `/stale-data` as an admin (the tables fill in), then in a private window (the sign-in page), and as a user who is not an admin (403).

## Deploy

- Function type: **event**.
- `owpp deploy --only stale_data --dry-run`, then without `--dry-run`. A single-plugin deploy never prunes.
