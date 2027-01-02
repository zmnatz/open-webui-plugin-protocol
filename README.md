# Open-WebUI plugin protocol

Write, test and deploy [Open-WebUI](https://github.com/open-webui/open-webui) plugins from a git repository.

A **plugin** is a folder: a function (the parent), plus an optional tool, skills, artifacts, prompts and models that are installed when the function is enabled and removed when it is disabled. Shared libraries cover what every plugin ends up re-implementing: HTTP routes that survive reloads, scheduled jobs that run on one worker, data stored with a chat, static files. A CLI (`owpp`) checks, bundles and deploys them, from a laptop or a GitHub Action.

```
plugins/excalidraw/
  plugin.yaml          function + tool + libraries, in one manifest
  function.py          class Filter: serves the editor, adds it to replies
  tool.py              class Tools: lets the model read and change the drawing
  shared.py            code both need
  templates/viewer.html   the page, kept out of Python strings
  README.md            what it is, how to test it, how to deploy it
```

```yaml
# plugin.yaml
protocol: "0.10"
function:
  title: Excalidraw
  version: 3.1.0
  global: true
tool:
  id: excalidraw
  include: [chat_data]
  access: public
include: [routes, chat_data]
```

```sh
uvx owpp list
#  excalidraw              filter (global)
#  mcpo_sync               event
uvx owpp check                                   # bundle, compile, report undefined names
uvx owpp version                                 # every plugin's versions (and its tool's and skills')
uvx owpp version excalidraw minor                # a new version, with a CHANGELOG.md entry
uvx --python 3.12 --from 'owpp[test]' owpp test  # each plugin's tests/, on the real Open-WebUI
uvx --from 'owpp[live]' owpp live                # live/ tests, on a throwaway Open-WebUI in Docker
uvx owpp deploy --only excalidraw --dry-run
uvx owpp pull                                    # move plugins taken from git to their latest commit, for review
uvx owpp deploy --dry-run --latest               # what that would change on the live instance, by version
```

## Why

Open-WebUI stores each function and tool as **one code blob**, edited in the admin UI. That makes it hard to review changes, share code between plugins, keep a tool in step with the function it belongs to, or pin third-party code. This project:

- **bundles a folder into the single file Open-WebUI stores**, in a fixed order, with vendored libraries and code pulled from any git repo at a pinned commit;
- **makes the function the parent**: its tool, skills, artifacts, prompts and models come and go with it;
- **deploys from git**, updating only what it created (an ownership marker), never hand-made functions.

When it is worth it over pasting functions into the admin UI, and when it is not: [why this](docs/README.md#why-this).

## Install

Requires [uv](https://docs.astral.sh/uv/) (it brings its own Python) and `git` (for remote sources). Nothing to install: `uvx` runs `owpp` straight from PyPI. To have it on your `PATH`, `uv tool install owpp` (or `pipx install owpp`). See [install](docs/install.md) and [getting started](docs/getting-started.md).

```sh
uvx owpp create                      # a wizard: asks what the plugin is, writes plugins/<id>/
uvx owpp import <git URL|file>       # or a plugin from code that exists (--instance <id>: from Open-WebUI)
uvx owpp check
OPEN_WEBUI_URL=https://chat.example.com OPEN_WEBUI_API_KEY=sk-... uvx owpp deploy --dry-run
# or OPEN_WEBUI_USERNAME + OPEN_WEBUI_PASSWORD, OPEN_WEBUI_OIDC_TOKEN, or nothing: docs/commands/deploy.md#signing-in
```

The deploy reads the instance and the credentials from the environment: [`OPEN_WEBUI_URL`](docs/environment-variables.md#open_webui_url), then [`OPEN_WEBUI_API_KEY`](docs/environment-variables.md#open_webui_api_key), [`OPEN_WEBUI_USERNAME`](docs/environment-variables.md#open_webui_username) and [`OPEN_WEBUI_PASSWORD`](docs/environment-variables.md#open_webui_password), [`OPEN_WEBUI_OIDC_TOKEN`](docs/environment-variables.md#open_webui_oidc_token), or nothing ([signing in](docs/commands/deploy.md#signing-in)). Every variable: [environment variables](docs/environment-variables.md).

## Only install plugins

You do not have to write a plugin. [`examples/gitops/`](examples/gitops) is a repository to copy: it lists other people's plugins, deploys them after each change, and opens a pull request when one has a new version. It works with GitHub Actions, or with a service beside Open-WebUI (Docker Compose, Portainer). Steps: [installing other people's plugins](docs/install-plugins.md).

## Deploy from GitHub Actions

```yaml
- uses: actions/checkout@v5
- uses: zmnatz/open-webui-plugin-protocol@v0.13.4
  with:
    url: https://chat.example.com
    api-key: ${{ secrets.OPEN_WEBUI_API_KEY }}
    plugins-dir: plugins
```

## Documentation

Published at **https://zmnatz.github.io/open-webui-plugin-protocol/**, built from `docs/` (`uv run --group docs python tools/build_docs.py serve` to preview it).

| | |
| --- | --- |
| [Install](docs/install.md) | requirements, uvx, pinning, the test extra |
| [Installing other people's plugins](docs/install-plugins.md) | a repository to copy that lists, deploys and upgrades them |
| [Getting started](docs/getting-started.md) | from an empty repository to a plugin deployed from CI |
| [With an AI agent](docs/ai-agents.md) | the owpp agent skill, `owpp create --spec`, llms.txt |
| [Overview](docs/README.md) | concepts, guarantees, status |
| [Creating a plugin](docs/creating.md) | the `owpp create` wizard: code written here, installers, plugins from git |
| [Authoring guide](docs/authoring.md) | function types, conventions, checklist |
| [Plugin format](docs/plugin-format.md) | `plugin.yaml` reference |
| [Bundling](docs/bundling.md) | exactly what gets deployed; git sources |
| [Runtime](docs/runtime.md) | install/remove of tools and skills, parent valves |
| [Libraries](docs/libraries.md) | `core`, `routes`, `jobs`, `events`, `chat_data`, `static`, `templates`, `assets`, Shared Assets |
| [Testing](docs/testing.md) | unit tests per plugin, the test harness, `owpp test` |
| [Tooling](docs/tooling.md) | the CLI, a page per command (deploy settings, signing in, `pull`, versions), GitHub Action, tests |
| [Adopting](docs/adopting.md) | new repositories, migrating existing functions |
| [Upgrading](docs/upgrading.md) | moving to a new owpp, `owpp migrate`, what changed in 0.2 |
| [Security](SECURITY.md) | the trust model, what `owpp` limits, known limits, how to report |

## Examples

[`examples/plugins/`](examples/plugins). The ones written here:

- `excalidraw` (a legacy example: filter + tool + page. Open-WebUI v0.14.1 has shared canvases, which do the same work)
- `canvas_helper` (a Svelte Flow skill and prompts for Open-WebUI's canvases, with no code)
- `function_updates` (scheduled event + admin page that checks git-backed functions for updates; **dangerous in production**, read [its warning](examples/plugins/function_updates/README.md) first)
- `litellm_model_sync` (scheduled event that writes Open-WebUI's model configs from a LiteLLM gateway)
- `mcpo_sync` (scheduled event)
- `banjo` (Banjo connects a repository's issues to your coding agent: it sets up a board, and a worktree and a chat for each ready issue, and opens the pull requests; an event function and a tool, with their code in folders)
- `stale_data` (each user's own old data: a page to archive and delete it, and a tool with prompts)
- `stale_data_artifact` (one artifact, installed by a function with no code of its own)
- `tab_middle_close` (middle-click a tab to close it: one script in `assets/` and an `Event` class with nothing in it)
- `theme_gallery` (a legacy example: an artifact page that asks the Open-WebUI page to act. [Theme Designer Pro](https://silentoplayz.github.io/theme-designer-pro-presets/) has its own widget of themes, which does the same work)

The ones sourced from upstream (adapted or taken whole from another repository, and credited in each plugin's README and in [NOTICE.md](NOTICE.md)):

- `clear_thinking_tags` (outlet filter, adapted from Haervwe's)
- `vision_router` (inlet filter, adapted from open-webui's Dynamic Vision Router)
- `page_banners` (a variant of Better Banners: its script and stylesheet are files in `assets/`)
- `theme_designer_pro` (a legacy example of adapting G30's Theme Designer Pro, which G30 still maintains: a 1.3 MB event function broken into templates, public and admin routes, `@on` handlers, a tool and a skill)

## Status

0.13.4, written against the one Open-WebUI version it pins and mirrors ([owpp mirrors Open-WebUI](docs/testing/harness.md#owpp-mirrors-open-webui)). The bundler, runtime and libraries are tested on the real Open-WebUI, run in the test process ([the test harness](docs/testing/harness.md)), and so is each example plugin (`owpp test`). The examples have been deployed and photographed on a real Open-WebUI ([screenshots](docs/screenshots.md)), and checked there on every change by an end-to-end run with aimock as its models ([the live suite](docs/testing/live.md#this-repositorys-live-suite)). See [status and limits](docs/README.md#status-and-limits).

## Development

```sh
uv sync
uv run pytest -n auto                              # owpp's tests, in parallel
uv run owpp test --dir examples/plugins -- -n auto  # every example plugin's tests/
uv run ruff check . && uv run ruff format --check .
uv run owpp check --dir examples/plugins
```

## Licence

MIT ([LICENSE](LICENSE)). Third-party code: Classic298's Shared Assets Protocol (vendored, BSD-3-Clause), the `page_banners` example (a variant of Classic298's Better Banners) and the `clear_thinking_tags` (Haervwe, MIT), `vision_router` (open-webui, Open WebUI License) and `theme_designer_pro` (silentoplayz/G30, MIT) examples. Notices and licences: [NOTICE.md](NOTICE.md).

This project contains no Open WebUI code: it talks to Open WebUI's API and produces plugins that run inside it. It is an independent project, **not affiliated with or endorsed by Open WebUI Inc.**; "Open WebUI" is used only to say what it works with. Open WebUI itself is under the [Open WebUI License](https://github.com/open-webui/open-webui/blob/main/LICENSE).
