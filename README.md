# Open-WebUI plugin protocol

Write, test and deploy [Open-WebUI](https://github.com/open-webui/open-webui) plugins from a git repository.

A **plugin** is a folder: a function (the parent), plus an optional tool and skills that are installed when the function is enabled and removed when it is disabled. Shared libraries cover what every plugin ends up re-implementing: HTTP routes that survive reloads, scheduled jobs that run on one worker, data stored with a chat, static files. A CLI (`owpp`) checks, bundles and deploys them, from a laptop or a GitHub Action.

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
protocol: "0.7"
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
uvx owpp version --markdown                      # the same as a table, crediting who made each plugin
uvx owpp version excalidraw minor                # a new version, with a CHANGELOG.md entry
uvx --python 3.12 --from 'owpp[test]' owpp test  # each plugin's tests/, on the real Open-WebUI
uvx --from 'owpp[live]' owpp live                # live/ tests, on a throwaway Open-WebUI in Docker
uvx owpp deploy --only excalidraw --dry-run
uvx owpp pull                                    # move plugins taken from git to their latest commit, for review
uvx owpp deploy --dry-run --latest               # what that would change on the live instance, by version
```

## Examples

[`examples/plugins/`](examples/plugins) holds working plugins. A plugin adapted from someone else's code, or taken from their repository, links to the original and says who made it. [NOTICE.md](NOTICE.md) has their licences.

<!-- examples-table:start (tools/examples_table.py) -->

| Plugin | Version | Description |
| --- | --- | --- |
| [clear_thinking_tags](https://github.com/Haervwe/open-webui-tools/blob/main/filters/clean_thinking_tags_filter.py) | 0.2.2 | **Adapted from Clear thinking tags by Haervwe.** Checks if the thinking tag was not closed in the final message and puts the thinking content as a message instead of leaving it as an incomplete thought. |
| excalidraw | 3.3.0 | A shared Excalidraw drawing per chat, opened in the Artifacts side panel. |
| &nbsp;&nbsp;&nbsp;&nbsp;tool excalidraw | (no version) | Show, read and change the shared Excalidraw drawing of the chat. |
| [inline_visualizer](https://github.com/Classic298/open-webui-plugins/tree/917c88f3029c0c6500139ba7b7b061f358d8aaea/inline-visualizer-v2) | 1.0.0 | **From Classic298/open-webui-plugins.** Installs the Inline Visualizer tool and its visualize skill from Classic298/open-webui-plugins; disabling this function removes both. |
| &nbsp;&nbsp;&nbsp;&nbsp;tool inline_visualizer | (the upstream's) |  |
| &nbsp;&nbsp;&nbsp;&nbsp;skill visualize | (the upstream's) |  |
| litellm_model_sync | 0.3.0 | Open-WebUI Event function that syncs LiteLLM gateway model metadata (display names, hidden non-chat models, vision, tags, context compaction thresholds) into Open-WebUI's model configs. |
| mcpo_sync | 0.3.0 | Open-WebUI Event function that syncs the mcpo servers into Open-WebUI as OpenAPI tool servers. |
| [page_banners](https://github.com/Classic298/open-webui-plugins/tree/main/better-banners) | 0.1.0 | **Adapted from Better Banners by Classic298.** Shows the admin banners in every chat, at the top of the page or above the message input, and keeps open tabs in step. |
| stale_data | 1.3.0 | A read-only admin page listing chats, notes and files older than a threshold. |
| [theme_designer_pro](https://github.com/silentoplayz/theme-designer-pro-presets) | 1.23.0 | **Adapted from Theme Designer Pro by G30.** Instance-wide theme designer for Open WebUI. Replaces the built-in dark, light, OLED, and her modes with fully custom themes for all users, and optionally lets each user design a personal theme of their own. Registers an interactive UI at /api/v1/theme-designer, also opened from a Themes tab in Open WebUI's Admin Settings, and persists themes server-side, publishing them through the Shared Assets Protocol so every user sees the admin's theme from the first paint. |
| &nbsp;&nbsp;&nbsp;&nbsp;tool theme_designer_pro_launcher | 2.1.2 | Builds a theme someone describes in a chat (palette, accents, gradient, frosted glass, custom CSS, and an animated Canvas FX background from the catalog or newly written by the chat model) and shows it as a card with a live preview, Apply and Undo. Also opens the designer inside a chat when asked. Users get their own personal theme when the event function's Allow Personal Themes valve is on; admins can also change the instance theme. Adapted from Theme Designer Pro Launcher by G30. |
| &nbsp;&nbsp;&nbsp;&nbsp;skill theme-designer-pro | (no version) | Design a new Open WebUI theme from a description and hand it to the Theme Designer Pro Launcher's create_theme tool, which shows it in the chat as a card the user can preview and apply. Covers choosing the palette and accents, gradients, frosted glass, custom CSS, and writing a new animated Canvas FX background when the catalog has nothing that fits the idea. |
| [vision_router](https://github.com/open-webui/functions/tree/main/functions/filters/dynamic_vision_router) | 0.1.7 | **Adapted from Dynamic Vision Router by open-webui and atgehrhardt.** Sends a message with a picture to the model in the vision_model_id valve. |

<!-- examples-table:end -->

## Why

Open-WebUI stores each function and tool as **one code blob**, edited in the admin UI. That makes it hard to review changes, share code between plugins, keep a tool in step with the function it belongs to, or pin third-party code. This project:

- **bundles a folder into the single file Open-WebUI stores**, in a fixed order, with vendored libraries and code pulled from any git repo at a pinned commit;
- **makes the function the parent**: its tool and skills come and go with it;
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

## Deploy from GitHub Actions

```yaml
- uses: actions/checkout@v5
- uses: zmnatz/open-webui-plugin-protocol@v0.9.3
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

## Status

0.9.3, written against Open-WebUI v0.13.5, the one version it pins and mirrors ([owpp mirrors Open-WebUI](docs/testing/harness.md#owpp-mirrors-open-webui)). The bundler, runtime and libraries are tested on the real Open-WebUI v0.13.5, run in the test process ([the test harness](docs/testing/harness.md)), and so is each example plugin (`owpp test`). The examples have been deployed and photographed on a real Open-WebUI v0.13.5 ([screenshots](docs/screenshots.md)), and checked there on every change by an end-to-end run with aimock as its models ([the live suite](docs/testing/live.md#this-repositorys-live-suite)). See [status and limits](docs/README.md#status-and-limits).

## Development

```sh
uv sync
uv run pytest -n auto                              # owpp's tests, in parallel
uv run owpp test --dir examples/plugins -- -n auto  # every example plugin's tests/
uv run ruff check . && uv run ruff format --check .
uv run owpp check --strict --dir examples/plugins
uv run python tools/examples_table.py              # after a change to an example's plugin.yaml: refresh the table above
```

## Licence

MIT ([LICENSE](LICENSE)). Third-party code: Classic298's Shared Assets Protocol (vendored, BSD-3-Clause), the `page_banners` example (a variant of Classic298's Better Banners) and the `clear_thinking_tags` (Haervwe, MIT), `vision_router` (open-webui, Open WebUI License) and `theme_designer_pro` (silentoplayz/G30, MIT) examples. Notices and licences: [NOTICE.md](NOTICE.md).

This project contains no Open WebUI code: it talks to Open WebUI's API and produces plugins that run inside it. It is an independent project, **not affiliated with or endorsed by Open WebUI Inc.**; "Open WebUI" is used only to say what it works with. Open WebUI itself is under the [Open WebUI License](https://github.com/open-webui/open-webui/blob/main/LICENSE).
