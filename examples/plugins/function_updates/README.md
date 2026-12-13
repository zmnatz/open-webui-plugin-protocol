# Function Updates

An **event** function that checks every other function on the Open-WebUI instance that names a git repository for updates on a schedule, and serves an admin-only status page at `/function-updates` with **Check now**, per-row **Force update** buttons, and **Pull upstream** for the functions `owpp` deployed.

It shows three patterns together:

- **Scheduled sync (`PluginScheduledSync`)**: runs at startup, when the function is enabled or its valves are saved, and then every `SYNC_INTERVAL_MINUTES` (default 360, on one worker; `0` checks only on lifecycle events). The interval default comes from `FUNCTION_UPDATES_MINUTES` in the Open-WebUI container's environment (`jobs:` in `plugin.yaml`).
- **Admin-only routes (`include: [routes]`)**: mounts `templates/index.html` and its action endpoints with `plugin_mount(..., access="admin")` and `user: PluginAdmin`. A signed-out request is redirected to `/auth` (or answered `401` on API calls), a signed-in user who is not an admin gets `403`, and disabling the function answers `404`.
- **An updater outside Open-WebUI (`OWPP_UPDATE_URL`)**: only `owpp` can rebuild a bundle, so a function it deployed is updated by a job that runs `owpp`, not by this one.

## Which functions it checks

On each check, it reads every installed function except itself:

- **Header keys (`REPO_KEYS`)**: checks the function's docstring header (`manifest`) for the comma-separated keys in `REPO_KEYS` (default `git_url, repository, source_url`). The first key with a value wins. GitHub (`/blob/`, `/raw/`), GitLab (`/-/blob/`), Gitea/Forgejo (`/src/branch/`) file URLs and direct `.py` URLs are fetched; a URL that does not end in a `.py` file is listed as `no file` with no **Force update** button.
- **Functions deployed by `owpp`**: a function with `meta.managed_by` (default `open-webui-plugin-protocol` or a custom `OWPP_MANAGED_BY` marker) and pinned commits in `meta.sources` is checked against each repository's default-branch `HEAD`. Newer commits are reported as `owpp`, and the row offers **Pull upstream** when `OWPP_UPDATE_URL` is set ([Pulling owpp-deployed functions](#pulling-owpp-deployed-functions)). The check compares the whole repository, so a commit outside the plugin's folder, or a plugin that follows a tag, also shows as `owpp`.
- **`owpp` functions without pins**: a function with `meta.managed_by` and no `meta.sources` that names a repository is listed as `skipped`. Its file is never fetched, because it would replace the bundle.

The page lists functions by name, without regard to case, and then by id.

When both the installed and upstream headers parse as PEP 440 versions, a higher upstream version is an update. When either has no version, normalized upstream code (`upgrade_source`) that differs from the installed code counts as an update.

## Allow and block lists, and update mode

- **`ALLOW_FUNCTIONS` and `BLOCK_FUNCTIONS`**: comma-separated function IDs or glob patterns (`vision_*`, `pinned_*`). `BLOCK_FUNCTIONS` wins over `ALLOW_FUNCTIONS`. Excluded functions are listed as `skipped`, are never fetched, and are refused by **Force update** (`409`).
- **`AUTO_UPDATE`** (default `false`): when off, updates stay listed as `update available` and, with `NOTIFY_ADMINS` on (and Open-WebUI's notifications enabled), each admin receives one inbox message per new upstream version. When on, each fetchable update is installed through Open-WebUI's own `update_function_by_id` (preserving valves and version history).

**More than one worker or replica**: check state is stored in Open-WebUI's `Config` (`<id>.status`). With `ENABLE_PERSISTENT_CONFIG=false`, each replica stores state in memory, so `every_replica()` returns `True` and each replica runs its own scheduled check.

## Pulling owpp-deployed functions

`owpp` deploys a plugin as one bundle: a header, the runtime libraries it includes, and the plugin's own files with their `{{file:NAME}}` tokens filled in. The upstream file alone is not that bundle. Rebuilding one needs the plugin folder, the bundler and `git`, none of which is in the Open-WebUI process, so this function does not try. It asks an updater that runs `owpp` instead.

Set `OWPP_UPDATE_URL` to an updater for the instance: a job with the checkout and `owpp`, which runs `owpp pull` and then `owpp deploy`. Each `owpp` row then offers **Pull upstream**. The button sends:

```http
POST <OWPP_UPDATE_URL>
Content-Type: application/json
Authorization: Bearer <OWPP_UPDATE_TOKEN>

{"function": "stale_data", "repositories": {"https://github.com/zmnatz/open-webui-plugin-protocol.git examples/plugins/stale_data": "<pinned commit>"}}
```

The `Authorization` header is only sent when `OWPP_UPDATE_TOKEN` is set. `OWPP_UPDATE_BODY` adds its keys to that object; GitHub's workflow dispatch needs `{"ref": "main"}`. A `2xx` answer marks the row `pull requested`. Any other answer marks it `error`, and the button answers `502`.

Only the button sends the request. A scheduled check reads and never calls the updater, because a call at each sync would ask for a pull that no one reviewed. The updater keeps its own review step, such as a pull request that a person merges before the deploy.

Valves: `PAGE_PATH` (default `/function-updates`), `REPO_KEYS` (default `git_url, repository, source_url`), `ALLOW_FUNCTIONS`, `BLOCK_FUNCTIONS`, `AUTO_UPDATE` (default `false`), `OWPP_UPDATE_URL` (default empty: report only), `OWPP_UPDATE_TOKEN`, `OWPP_UPDATE_BODY` (default `{}`), `NOTIFY_ADMINS` (default `true`), `REQUEST_TIMEOUT` (default `15`), `SYNC_INTERVAL_MINUTES` (default `360`, or `FUNCTION_UPDATES_MINUTES`).

## Test

- `owpp check function_updates --strict` bundles it as `owpp deploy` does, compiles it and checks every name it uses.
- `owpp bundle function_updates out.py` writes the bundled file to inspect.
- `owpp test function_updates` runs `tests/` against the real Open-WebUI in process with a stand-in HTTP git host ([testing](../../../docs/testing.md)).
- On a live Open-WebUI:
  - Install a function whose header has `git_url:` pointing to a `.py` file with a newer upstream version, and a function without a repository URL.
  - Open `/function-updates` as an admin and press **Check now**: only the repository-backed function is listed (`update available`), with installed and upstream versions.
  - Press **Force update** on that row and confirm: the row updates to `updated` and the function's code in **Admin Settings > Functions** matches upstream.
  - Set `BLOCK_FUNCTIONS` to that function's ID and save: the row becomes `skipped` with no **Force update** button.
  - Set `OWPP_UPDATE_URL` to an updater and press **Pull upstream** on an `owpp` row: the row becomes `pull requested`, and the page says the updater took it.
  - Open `/function-updates` in a private window (redirects to sign in) and as a user who is not an admin (`403`).

## Deploy

- Function type: **event**.
- `owpp deploy --only function_updates --dry-run`, then without `--dry-run`. A single-plugin deploy never prunes.
