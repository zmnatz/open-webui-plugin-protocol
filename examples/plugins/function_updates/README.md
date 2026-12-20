# Function Checker

Checks the functions installed from a git repository and tells you which are out of date. **Checking is safe: out of the box it only reads upstream files and version numbers, and installs nothing.**

> ## ⚠️ DANGER: the `ALLOW_UPDATES` valve
>
> ![Jeff Goldblum in Jurassic Park: "Your scientists were so preoccupied with whether or not they could that they didn't stop to think if they should"](https://media.tenor.com/6Yul1dcO4kkAAAAM/ian-malcom-jurassic-park.gif)
>
> **`ALLOW_UPDATES` is off by default. Turn it on only if you accept this: the function then installs code from the internet into your Open-WebUI, and that code runs on your server with admin rights.** It can read and change your chats, users, keys and files.
>
> - **Anyone who can push to a listed repository can run code on your server** once you install their change. This includes a person who takes over their account.
> - **The buttons show no diff.** Read the change in the repository before you press **Force update** or **Update**.
> - **Keep `AUTO_UPDATE` off.** With `ALLOW_UPDATES` on, it replaces a single-file function with no review.
> - **There is no test step.** A bad update can break chats for every user. To go back, use the function's version history in Open-WebUI.
> - **An update replaces your local edits** to the function.
> - **The first Update installs `owpp` from PyPI** into Open-WebUI's Python environment.
>
> For production, deploy from a repository that you control, with review and tests. Use `ALLOW_FUNCTIONS` to limit what this function can touch.

An **event** function that checks every other function on the Open-WebUI instance that names a git repository for updates on a schedule, and serves an admin-only status page at `/function-updates` with **Check now**. With `ALLOW_UPDATES` on, it also has a **Force update** button for single-file functions and an **Update** button for functions `owpp` deployed.

It shows these patterns together:

- **Scheduled sync (`PluginScheduledSync`)**: runs at startup, when the function is enabled or its valves are saved, and then every `SYNC_INTERVAL_MINUTES` (default 360, on one worker; `0` checks only on lifecycle events). The interval default comes from `FUNCTION_UPDATES_MINUTES` in the Open-WebUI container's environment (`jobs:` in `plugin.yaml`).
- **Admin-only routes (`include: [routes]`)**: mounts `templates/index.html` and its action endpoints with `plugin_mount(..., access="admin")` and `user: PluginAdmin`. A signed-out request is redirected to `/auth` (or answered `401` on API calls), a signed-in user who is not an admin gets `403`, and disabling the function answers `404`.
- **`owpp` installed on demand**: the first **Update** installs `owpp`, so the function can bundle a plugin as `owpp deploy` does. A check does not need it.

With Open-WebUI v0.14.1, the function also installs an admin-only artifact, shared with each admin by `SHARE_WITH_ADMINS` (default on) and with the groups named in `ACCESS_GROUPS`, so they can add its widget to their Home (`artifacts/updates/`, at `/artifacts/owpp-function_updates-updates`). Its page and its `widget.html` Home tile list the functions that need an update. The function saves a summary in the artifact's state with `plugin_artifact_state()` after each check and at startup or enable; the page and widget read that state with `openwebui.get` and `openwebui.watch`. There is no tool call, so the viewer does not approve one. Each admin adds the widget to their own Home. The `/function-updates` page stays for **Check now**, **Force update** and **Update**.

## Which functions it checks

On each check, it reads every installed function except itself:

- **Header keys (`REPO_KEYS`)**: checks the function's docstring header (`manifest`) for the comma-separated keys in `REPO_KEYS` (default `git_url, repository, source_url`). The first key with a value wins. GitHub (`/blob/`, `/raw/`), GitLab (`/-/blob/`), Gitea/Forgejo (`/src/branch/`) file URLs and direct `.py` URLs are fetched; a URL that does not end in a `.py` file is listed as `no file` with no **Force update** button.
- **Functions deployed by `owpp`**: see [Updating owpp-deployed functions](#updating-owpp-deployed-functions).
- **`owpp` functions with no recorded origin and no pins**: a function that names a repository is listed as `skipped`. Its file is never fetched, because it would replace the bundle.

The page lists functions by name, without regard to case, and then by id.

When both the installed and upstream headers parse as PEP 440 versions, a higher upstream version is an update. When either has no version, normalized upstream code (`upgrade_source`) that differs from the installed code counts as an update.

## Allow and block lists, and update mode

- **`ALLOW_FUNCTIONS` and `BLOCK_FUNCTIONS`**: comma-separated function IDs or glob patterns (`vision_*`, `pinned_*`). `BLOCK_FUNCTIONS` wins over `ALLOW_FUNCTIONS`. Excluded functions are listed as `skipped`, are never fetched, and are refused by **Force update** (`409`).
- **`ALLOW_UPDATES`** (default `false`): off, the function only reports. The page has no **Update** or **Force update** buttons, their route answers 403, and `AUTO_UPDATE` does nothing. Turn it on to let admins install updates from the page.
- **`AUTO_UPDATE`** (default `false`, needs `ALLOW_UPDATES`): when off, updates stay listed as `update available` and, with `NOTIFY_ADMINS` on (and Open-WebUI's notifications enabled), each admin receives one inbox message per new upstream version. When on, each fetchable update is installed through Open-WebUI's own `update_function_by_id` (preserving valves and version history).

**More than one worker or replica**: check state is stored in Open-WebUI's `Config` (`<id>.status`). With `ENABLE_PERSISTENT_CONFIG=false`, each replica stores state in memory, so `every_replica()` returns `True` and each replica runs its own scheduled check.

## Updating owpp-deployed functions

`owpp deploy` records each plugin folder in the function's `meta.origin`: the repository, the path, and a digest of the files. **When the plugin pins a `source:`, the check reads that pinned source and never the repository that deployed the function**: it compares each pinned commit with the default branch of its repository, and a private deploying repository needs no `REPO_TOKEN`. Only a function that pins nothing is checked against `meta.origin`: this function downloads the repository's default branch as an archive and compares the digest.

| Row status | Meaning |
| --- | --- |
| `up to date` | The folder has the recorded digest. |
| `update available` | The folder changed. The row has an **Update** button. |
| `owpp` | The folder is the same, but an upstream repository that it pins has newer commits. Run `owpp pull`. |

**Update** downloads the folder, bundles it with `owpp`, and installs it. A `source:` in `plugin.yaml` is read at its pinned commit.

Warning: with `ALLOW_UPDATES` on, **Update** installs code that runs with admin rights. `AUTO_UPDATE` never installs these functions.

The limits are:

1. `owpp deploy` records no origin for a folder with uncommitted changes, or with no `origin` git remote.
2. A function that an older `owpp` deployed has no origin. Deploy it again.
3. The comparison is with the default branch. If you deployed from another branch, **Update** replaces that code.
4. A private repository needs `REPO_TOKEN`, and only GitHub accepts it.
5. The Open-WebUI container needs access to the repository host, and to PyPI for the first **Update**.
6. With `OFFLINE_MODE=true`, or `ENABLE_PIP_INSTALL_FRONTMATTER_REQUIREMENTS=false`, Open-WebUI does not install `owpp`. **Update** then fails, and the checks still work.

Valves: `PAGE_PATH` (default `/function-updates`), `REPO_KEYS` (default `git_url, repository, source_url`), `ALLOW_FUNCTIONS`, `BLOCK_FUNCTIONS`, `ALLOW_UPDATES` (default `false`), `AUTO_UPDATE` (default `false`), `REPO_TOKEN` (default empty), `NOTIFY_ADMINS` (default `true`), `REQUEST_TIMEOUT` (default `15`), `SYNC_INTERVAL_MINUTES` (default `360`, or `FUNCTION_UPDATES_MINUTES`).

## Test

- `owpp check function_updates --strict` bundles it as `owpp deploy` does, compiles it and checks every name it uses.
- `owpp bundle function_updates out.py` writes the bundled file to inspect.
- `owpp test function_updates` runs `tests/` against the real Open-WebUI in process with a stand-in HTTP git host ([testing](../../../docs/testing.md)).
- On a live Open-WebUI:
  - Install a function whose header has `git_url:` pointing to a `.py` file with a newer upstream version, and a function without a repository URL.
  - Open `/function-updates` as an admin and press **Check now**: only the repository-backed function is listed (`update available`), with installed and upstream versions.
  - Press **Force update** on that row and confirm: the row updates to `updated` and the function's code in **Admin Settings > Functions** matches upstream.
  - Set `BLOCK_FUNCTIONS` to that function's ID and save: the row becomes `skipped` with no **Force update** button.
  - Deploy a plugin from a clean checkout, push a change to its folder, and press **Check now**. Then press **Update**: the row becomes `updated`.
  - Open `/function-updates` in a private window (redirects to sign in) and as a user who is not an admin (`403`).

## Deploy

- Function type: **event**.
- `owpp deploy --only function_updates --dry-run`, then without `--dry-run`. A single-plugin deploy never prunes.
