# Changelog

## Unreleased

### New Features

- **Repo Board is now Banjo, and it is 1.0.** The sheepdog for your issues also works with GitLab, Forgejo and Gitea. It calls you when an agent needs you, lets the agent repair failed checks, waits out usage limits and prepares your reviews. Banjo has a new id, so your boards do not move by themselves: follow [the steps](docs/upgrading.md#from-repo-board-to-banjo) ([Banjo](examples/plugins/banjo/README.md), [what is new](examples/plugins/banjo/README.md#new-since-repo-board-concept), [the blog post](docs/blog/banjo.md), [#448](https://github.com/zmnatz/open-webui-plugin-protocol/issues/448)).

- **A repository to copy, for people who only want to install plugins.** It lists other people's plugins, also those that do not use owpp. It deploys them after each change, and opens a pull request when one has a new version. It works with GitHub Actions, or with a small service beside an Open-WebUI in a private network, for example in Portainer ([installing other people's plugins](docs/install-plugins.md), [#348](https://github.com/zmnatz/open-webui-plugin-protocol/issues/348)).

- **An artifact can show each person their own data.** Name the built-in tools of Open-WebUI that its page can call, for example `tools: [builtin.search_tasks]`, under `artifacts:` in `plugin.yaml`. The tool runs as the person who opens the page. The guide at the top of a bundle lists these tools ([tools of an artifact](docs/runtime.md#tools-of-an-artifact), [#399](https://github.com/zmnatz/open-webui-plugin-protocol/issues/399)).

- **Two new helpers in the `jobs` library.** `plugin_claimed` holds a claim for a block of code, and `plugin_background` runs many jobs at the same time ([jobs](docs/libraries.md#one-at-a-time), [#442](https://github.com/zmnatz/open-webui-plugin-protocol/issues/442)).
- **A plugin test can wait for work in the background.** `owui.settle()` waits for the background jobs of the plugins, and `owui.until(check)` runs Open-WebUI until `check()` is true ([calling the plugin](docs/testing/harness.md#calling-the-plugin), [#442](https://github.com/zmnatz/open-webui-plugin-protocol/issues/442)).

### Fixes

- **The tools of two plugins could block each other's claims.** With Redis, `plugin_claim` now keeps the claims of each id apart, and a function and a tool with the same id share them ([jobs](docs/libraries.md#jobs), [#442](https://github.com/zmnatz/open-webui-plugin-protocol/issues/442)).
- **The workflow in the docs that opens a pull request for each upgrade hid some problems.** It now fails when `owpp pull` fails, commits a new `CHANGELOG.md`, and shows the result of `owpp check`. The page also names the GitHub setting that it needs. Copy the workflow again if you use it ([`owpp pull`](docs/commands/pull.md#a-pull-request-for-each-upgrade)).
- **A live test could fail because the What's New dialog covered the page.** `owpp live` now turns the dialog off with `DEFAULT_INTERFACE_SETTINGS`. An admin's sign-in also no longer waits for it. If your own compose file sets `DEFAULT_INTERFACE_SETTINGS`, add `"showChangelog": false` to it ([#422](https://github.com/zmnatz/open-webui-plugin-protocol/issues/422)).
- **A live test could fail with `KeyError: 'messages'` after an earlier test had a long chat.** aimock does not keep the body of a request larger than 64 KB, and `aimock.requests()` returned a marker in its place. It now leaves out these requests ([the fixtures](docs/testing/live.md#the-fixtures)).

### Changes

- **The sync removes tools that somebody added by hand to a plugin's artifact in Open-WebUI.** It logs a warning, as for changed files. Name the tools in `plugin.yaml` to keep them ([tools of an artifact](docs/runtime.md#tools-of-an-artifact)).
- **CI takes no screenshots when `main` merges back into `develop`.** A release takes them on its own branch ([taking them](docs/screenshots.md#taking-them), [#346](https://github.com/zmnatz/open-webui-plugin-protocol/issues/346)).
- **CI runs fewer tests for a change to one example, or only to the docs.** For an example, it tests only that one. For the docs, it runs only the tests that read them ([what to run before you push](docs/contributing.md#what-to-run-before-you-push), [#373](https://github.com/zmnatz/open-webui-plugin-protocol/issues/373)).
- **Theme Gallery is now a legacy example.** [Theme Designer Pro](https://silentoplayz.github.io/theme-designer-pro-presets/) by silentoplayz has a Themes widget built in, so use that. Thank you for the amazing work! The example moved to `examples/legacy/`, and owpp does not test or update it. If you take the plugin from git, change its `path:` to `examples/legacy/theme_gallery` when you move its `ref:` ([Theme Gallery](examples/legacy/theme_gallery/README.md), [#396](https://github.com/zmnatz/open-webui-plugin-protocol/issues/396)).
- **CI tests each example in a job of its own.** The tests of Banjo run in four parts, as they took up to 25 minutes in one job ([what to run before you push](docs/contributing.md#what-to-run-before-you-push), [#422](https://github.com/zmnatz/open-webui-plugin-protocol/issues/422)).
- **The test harness loads a large plugin with less work.** Open-WebUI compiles a plugin's code each time it loads the plugin. The harness now keeps the result and uses it again for the same code ([#422](https://github.com/zmnatz/open-webui-plugin-protocol/issues/422)).
- **The tests that `owpp create` and `owpp import` write have no `By hand:` steps.** Only a live test has them ([describe every test](docs/testing/writing.md#describe-every-test), [#442](https://github.com/zmnatz/open-webui-plugin-protocol/issues/442)).

## 0.13.4 (2026-12-30)

### Fixes

- **A plugin test sometimes failed with `database is locked`.** This could occur in a test that gives `owui.add_file`, `add_chat`, `add_note` or `grant_chat` something that Open-WebUI sets itself, such as `created_at`. The harness now lets a background task of Open-WebUI finish first ([#325](https://github.com/zmnatz/open-webui-plugin-protocol/issues/325)).
- **A test that stopped during a chat with a coding agent took 5 seconds to close.** Now it takes about half a second.
- **Each test run left folders in the temp directory.** The test harness now removes its `owpp-open-webui-*` and `owpp-aimock-*` folders when the test process ends, also with `-n auto`. You can delete the ones that earlier runs left ([#330](https://github.com/zmnatz/open-webui-plugin-protocol/issues/330)).

### Changes

- **How to try a change on a running Open-WebUI in seconds.** A new page gives the steps from an edit to a test instance with `owpp deploy --only`, with no CI run and no new pin. It also gives the way back to the released version, also when a different repository pins the plugins. The `owpp` skill tells agents the same ([trying a change live](docs/testing/try-a-change.md), [#328](https://github.com/zmnatz/open-webui-plugin-protocol/issues/328)).
- **A plugin whose bundled code changes gets at least a new patch version, also when only owpp changed it.** This replaces what 0.13.3 said. A release of owpp now does this for the example plugins. For your own plugins, the steps to upgrade owpp tell you which ones need it. A change of only the guide at the top of a bundle needs no new version ([upgrading](docs/upgrading.md#steps), [#329](https://github.com/zmnatz/open-webui-plugin-protocol/issues/329)).

## 0.13.3 (2026-12-28)

### New Features

- **Every function and tool starts with a guide to its own code.** Open a function in Open-WebUI, and the first lines say what it does, which parts are the plugin's own code, what it adds to Open-WebUI, and where it uses `subprocess`, `https://`, `eval(` and other texts to check. owpp writes the guide, so plugin authors do nothing. A tool gets a shorter one ([the guide](docs/bundling.md#the-guide-at-the-top), [how to use it](docs/reviewing.md#read-the-guide-of-a-bundle), [#322](https://github.com/zmnatz/open-webui-plugin-protocol/issues/322)).

### Changes

- **Your functions and tools show as changed on the first deploy after this upgrade.** Each one gets the guide, and a comment above each of its files (`# ---- function.py ----`). The code that runs is the same, so you do not have to give them a new version. A later upgrade of owpp also updates each function, because the guide names the owpp version.

## 0.13.2 (2026-12-27)

### New Features

- **Organize a plugin's event handlers in files of their own.** An `events/` folder holds them, for example one file for each subject: `events/cards.py`, `events/comments.py`. `function.py` combines their classes, so each handler is short and easy to find. In the same way, `shared/` can replace `shared.py` when it gets long. The bundle is still one file, and plugins without these folders work as before ([code in folders](docs/bundling.md#code-in-folders), [#318](https://github.com/zmnatz/open-webui-plugin-protocol/issues/318)).
- **New example: Repo Board 0.1.0.** It shows a GitHub repository's issues as a board in Open-WebUI, and lets your coding agent work them ([Repo Board](examples/plugins/banjo/README.md), [the blog post](docs/blog/banjo.md), [#316](https://github.com/zmnatz/open-webui-plugin-protocol/issues/316)):
    - The columns are the issue labels. Drag a card, and the label changes on GitHub. Comments go both ways.
    - An agent works each ready issue in its own worktree and chat, and the board opens the pull request. You merge.
    - Agents start by themselves, or each issue waits in a prepared chat for your "start". Waiting is the default.
    - `/repo-board-plan` turns an idea into tickets that wait for each other. A chat that makes a ticket moves to the board and does the work.
    - A canvas shows the architecture, with the tickets in work on the parts that they change.
    - It is also the example of a plugin with its code in `events/` and `shared/`.

### Fixes

- **`caplog` was empty in the first test that started Open-WebUI.** Open-WebUI removes every log handler when it starts. The test harness now puts pytest's back.

### Changes

- `owpp check` refuses two files of a plugin that use one name for two different things in more cases: also when `shared.py` imports a name that `function.py` or `tool.py` defines, and when they import it from different modules. One silently replaced the other in the bundle.

## 0.13.1 (2026-12-26)

### Fixes

- **You could not change the models of a plugin taken whole from git.** With `source: {plugin: true}`, owpp 0.13.0 refused a local `models:` key, so you could not add your own knowledge bases or choose a base model. Now the local `plugin.yaml` can override every setting in `models:`, and a local `models/<id>.md` replaces the system prompt ([a whole plugin from git](docs/plugin-format.md#a-whole-plugin-from-git)).
- **A deploy did not say when a model was not installed.** If no base model on the instance fits, the plugin does not install its model. Only Open-WebUI's log said so. Now the report of `owpp deploy` has a warning that names the model and the valve to set ([what a deploy does](docs/commands/deploy.md#what-a-deploy-does)).

### New Features

- **Give a model its knowledge bases by name.** `knowledge:` and the `MODEL_KNOWLEDGE_<ID>` valve take a name as well as an ID, so one plugin works on each instance. If several have the name, the public one wins ([knowledge](docs/plugin-format.md#knowledge)).
- The deploy report shows each artifact, prompt and model that is new, removed or changed ([the report](docs/commands/deploy.md#the-report-what-changes-in-versions)).
- mcpo Sync example 0.6.0: each server gets its own description from mcpo ([mcpo Sync](examples/plugins/mcpo_sync/README.md#names-and-descriptions)).
- Canvas Helper example 0.1.0: a Svelte Flow skill and seven prompts that help any model draw on Open-WebUI's canvases. It has no code ([Canvas Helper](examples/plugins/canvas_helper/README.md)).
- Stale Data Dashboard example 1.5.0: a tool that finds the user's stale data and archives chats, and three prompts. The page can now archive and delete ([Stale Data Dashboard](examples/plugins/stale_data/README.md)).

### Documentation

- A complete example of a plugin with a custom model ([a complete example](docs/plugin-format.md#a-complete-example)).

### Changes

- **Stale Data Dashboard is now for each user, not for admins.** Each user sees only their own data. The view of all users' data and the list of archived users are gone. The `STALE_THRESHOLD_HOURS` valve is now `STALE_AFTER_DAYS`, with the default 30.

## 0.13.0 (2026-12-26)

**Prompts and workspace models.** A plugin can now install every kind of workspace item, except knowledge bases, which it can refer to. The protocol stays at 0.10, so there is nothing to migrate ([upgrading](docs/upgrading.md#012-013)).

### New Features

- **Workspace models.** `models:` in `plugin.yaml`, with each model's system prompt in `models/<id>.md`. A plugin does not name a base model, because each instance has other models. It says what it prefers and needs, and the runtime picks one there. An admin can choose another with a valve that lists the instance's models, or in the model editor. A base once picked stays ([models](docs/plugin-format.md#models)).
- **A model can use other plugins.** `uses:` names plugins, and the model gets their tools, skills, filters and actions. The references follow the other plugin when it comes, goes or changes, in any order of installation. A model can wait for a plugin that is `required` ([uses](docs/plugin-format.md#uses)).
- **A model can use knowledge bases by ID**, from `plugin.yaml`, a valve or an environment variable, which can be the one that [oikb](https://github.com/open-webui/oikb)'s config uses ([knowledge](docs/plugin-format.md#knowledge)).
- **Prompts.** Each `prompts/<command>.md` is installed as a prompt ([prompts](docs/plugin-format.md#prompts-the-prompts-folder)).
- `owpp check` gives a note when a public model uses a tool or skill that is not public. `owpp deploy` warns when a model requires a plugin that the instance does not have.
- `owpp import` brings a function's prompts and models back as files.

### Changes

- A plugin's `prompts/*.md` files are now installed, and a `models/*.md` file without an entry in `models:` is an error. owpp ignored both folders before.

## 0.12.7 (2026-12-26)

### Fixes

- `owpp check` no longer fails on the fallback of an Open-WebUI import. Code that imports the new name, and imports the old one in `except ImportError`, now passes ([check](docs/commands/check.md)).

## 0.12.6 (2026-12-22)

### New Features

- Theme Gallery example 0.1.0: a Home widget that lists the themes of Theme Designer Pro and applies one with a click. It holds no themes: it reads them from their repository, or from a folder on the server. It shows how a sandboxed artifact page can ask the Open-WebUI page to act ([Theme Gallery](examples/legacy/theme_gallery/README.md)).

## 0.12.5 (2026-12-22)

### New Features

- A new `files` library reads a file from the container's disk at run time, such as a mounted config file for a sync or a job: `await plugin_load_file(path)` parses JSON and YAML, and raises on a missing or invalid file before the caller writes ([libraries](docs/libraries.md#files)).
- Stale Data Artifact example 0.1.0: a plugin with no code of its own that installs one artifact ([Stale Data Artifact](examples/plugins/stale_data_artifact/README.md)).

### Fixes

- **A plugin's artifact opens in Open-WebUI.** Its page said **Not found**, because the UI of Open-WebUI v0.14.3 opens only an id that is a UUID. Open-WebUI added that check in [`18568e0a9`](https://github.com/open-webui/open-webui/commit/18568e0a92b9a7b165eca4ea30203de37a764f4b) ([open-webui#36742](https://github.com/open-webui/open-webui/pull/36742)). The next sync replaces each old artifact, so what its page saved and the grants made in the UI are lost. The new address is different ([runtime](docs/runtime.md#artifacts)).
- A `PluginScheduledSync` whose first `sync()` raises now starts its schedule, so it tries again at the next interval. Before, it did not run again until a restart, or until the function was enabled or its valves were saved.
- The test harness no longer fails a test's setup with `database is locked` now and then. It waits for Open-WebUI's own background tasks to finish with the database before it puts it back for the next test.
- **Each admin gets a read grant on a plugin's artifact**, with no valve to set ([runtime](docs/runtime.md#artifacts)).

### Changes

- **owpp runs on Python 3.13 as well as 3.12**, and so does `owpp test`. Open-WebUI's `dev` images now run Python 3.13. The default stays 3.12, the Python of the pinned Open-WebUI v0.14.3 ([owpp mirrors Open-WebUI](docs/testing/harness.md#owpp-mirrors-open-webui)).
- The Inline Visualizer example is removed, because Open-WebUI now has this feature built in. An instance that deploys it from this repository's `examples/plugins/` removes the function, its tool and its skill at the next full deploy.

## 0.12.4 (2026-12-20)

### Fixes

- **Function Checker checks the pinned source, not the repository that deployed the function.** For a function deployed by `owpp` whose plugin pins a `source:`, the check compares each pinned commit with its repository's default branch, and the Repository column shows that source. It no longer downloads the deploying repository, so a private one with no `REPO_TOKEN` is not an error. A function that pins nothing is still checked against `meta.origin`.
- **Function Checker no longer reports "up to date" when a check failed.** Failed checks are in the artifact's summary, and its page and Home widget say "N checks failed". A failed push to the artifact state logs its cause.
- **A plugin with its own `function.py` now has the install valves.** `INSTALL_TOOLS`, `INSTALL_SKILLS`, `INSTALL_ARTIFACTS`, `TOOL_VALVES`, `ACCESS_GROUPS` and `SHARE_WITH_ADMINS` are added to its `Valves` form, for what it installs, except those it declares. Before, only a generated parent had them ([runtime](docs/runtime.md#valves-on-the-parent)).

## 0.12.3 (2026-12-18)

### New Features

- Tab Middle Close example 0.1.0: middle-click a tab in the tab bar to close it, as in a browser. It is only `plugin.yaml` and `assets/loader.js`, a second small example of the `assets/` folder ([Tab Middle Close](examples/plugins/tab_middle_close/README.md)).

## 0.12.2 (2026-12-18)

### Changes

- **Open-WebUI v0.14.3:** the test harness, `owpp live` and the live suite run on it (`ghcr.io/open-webui/open-webui:v0.14.3-slim`). The protocol stays at 0.10, so there is nothing to migrate. v0.14.3 renames and removes no name that `owpp check` or `owpp migrate` knows, and the packages of the `test` extra do not change.

## 0.12.1 (2026-12-18)

### New Features

- **Share plugin items with groups and admins.** The generated parent function has two valves. `ACCESS_GROUPS` names groups, as a comma-separated list or as JSON keyed by item id (`{"<id or *>": ["Group"]}`). The runtime adds a read grant for each named group to the tools, skills and artifacts the plugin installs, and logs a warning for a name that matches no group. `SHARE_WITH_ADMINS` gives each admin a read grant on every item that is not `access: public`, since Open-WebUI has no admin group. Both add to `access:` and never remove a grant, and the admins are listed again at each sync ([runtime](docs/runtime.md)).
- Function Checker example 0.3.0 (before, Function Updates) only reports out of the box: it lists the functions that are out of date, on its page and in its Home widget. Installing is behind a new `ALLOW_UPDATES` valve, off by default. Off, the page has no **Update** or **Force update** buttons, their route answers 403, and `AUTO_UPDATE` installs nothing. Its artifact is not public: `SHARE_WITH_ADMINS` (on by default) shares it with each admin and `ACCESS_GROUPS` with named groups, so they can add the widget to Home. The widget links to the admin functions page and to each function. It has the `ACCESS_GROUPS` and `SHARE_WITH_ADMINS` valves, and it uses the theme's own colors ([Function Checker](examples/plugins/function_updates/README.md)).

### Changes

- The Function Updates example is now called Function Checker. Its id, folder and `/function-updates` page path stay, so a deployed copy updates in place.
- The test harness imports the Open-WebUI models it reads (`users`, `models`, `functions`, `artifacts`) when it starts, so a test never imports one in the middle of a run. This fixes a CI failure, "Table 'user' is already defined".

## 0.12.0 (2026-12-18)

**Open-WebUI v0.14.2.** owpp now pins and tests Open-WebUI v0.14.2, which follows v0.14.1. The protocol stays at 0.10, so there is nothing to migrate. Every current example passes its tests and the live suite. Excalidraw is now a legacy example, because Open-WebUI's own shared canvases do its work ([upgrading](docs/upgrading.md#011-012)).

### Changes

- **Open-WebUI v0.14.2:** the test harness, `owpp live` and the live suite run on it (`ghcr.io/open-webui/open-webui:v0.14.2-slim`). The `test` extra installs the packages of its slim image. That image no longer has `orjson`, `aiocache`, `pytz`, `black` or the `langchain` packages.
- `owpp check` gives a note for the built-in tools `create_tool` and `view_note`, which Open-WebUI v0.14.1 merged into `manage_tool` and `manage_note`. It warns about the removed paths `/api/v1/folders/shared` and `/api/v1/utils/code/format`. It names the replacements for `PinnedNote` and `SharedFolderResponse` ([Open-WebUI names](docs/commands/check.md#open-webui-names)).
- `owpp check` and `owpp migrate` know the names that Open-WebUI v0.14.2 moved in its session rework, such as `JWT_EXPIRES_IN` (now `BROWSER_SESSION_MAX_AGE`) and `refresh_chat_access` (now `refresh_access`). A name with no 1:1 replacement gets a line that says what to change by hand.
- `owpp check` gives a note for a page script that sends `localStorage.token` as a bearer. Open-WebUI v0.14.2 keeps a browser session in an HTTP-only cookie and no token in `localStorage`, so the header is empty. A script that sends the header only when it has a token is not flagged ([browser sessions](docs/commands/check.md#browser-sessions)). The legacy Theme Designer Pro example keeps the pattern on purpose, and shows the note.
- `owpp migrate` renames `open_webui.env.ENABLE_ORJSON` to `ENABLE_JITER` ([Open-WebUI renames](docs/commands/migrate.md#open-webui-renames)).
- The Excalidraw example is now a **legacy** example. Open-WebUI v0.14.1 has shared canvases, which the assistant can draw on. owpp does not keep Excalidraw current with each Open-WebUI version. Its tests, live tests and screenshot script stay as examples, and a run skips them. The examples overview and the docs menu list it with Theme Designer Pro.
- Inline Visualizer example 1.0.1 follows upstream Inline Visualizer 2.2.5. Its notices point to the settings pages of Open-WebUI v0.14, and a downloaded visualization loads the self-hosted libraries.
- Open-WebUI v0.14 calls the Artifacts panel the Preview panel. The docs use the new name.
- The legacy examples, Excalidraw and Theme Designer Pro, moved from `examples/plugins/` to `examples/legacy/`. No test, check or deploy of this repository runs them. Their docs pages and addresses on the site stay the same. Links to their old folders on GitHub need the new path.
- Page Banners reads the banners with the session cookie. Open-WebUI v0.14.2 keeps the browser session in an HTTP-only cookie and no longer stores a token in `localStorage`, so the banners did not show ([Page Banners](examples/plugins/page_banners/README.md)).

### New Features

- Stale Data Dashboard example 1.4.0 lists the users that an admin archived, with the number of chats, notes, files, canvases and artifacts that each still owns. It also lists old canvases and old artifacts. An archived owner shows as "Name (archived)". It needs Open-WebUI v0.14.1 ([Stale Data Dashboard](examples/plugins/stale_data/README.md)).

- A tool that a function installs keeps the SHA-256 of its code in its manifest. Since Open-WebUI v0.14.1, the assistant can change a workspace tool, and the next sync replaces that change. The runtime now logs a warning that names the tool, and `owpp deploy` gives a warning before it writes. Open-WebUI keeps the change in the tool's history ([a tool changed in Open-WebUI](docs/runtime.md#a-tool-changed-in-open-webui)).

- mcpo Sync 0.5.0 has a `HEADERS` valve: a JSON object of headers for every synced server. Open-WebUI fills in its templates for each user, such as `{{USER_EMAIL}}` or a variable from Settings > Profile. An `Authorization` header replaces the mcpo key, so each user can send their own key. Headers that an admin adds in Connectors stay at each sync ([mcpo Sync](examples/plugins/mcpo_sync/README.md)).

- **Artifacts.** A plugin can have `artifacts/<id>/` folders and an `artifacts:` key in `plugin.yaml` ([plugin format](docs/plugin-format.md#artifacts)). The runtime installs each as an Open-WebUI artifact when the function is enabled, updates it when the files change, and removes it when the function is disabled or deleted ([runtime](docs/runtime.md#artifacts)). It records a SHA-256 in `meta.owpp` and warns before it replaces files changed in Open-WebUI. A page reads its files and the state saved by `plugin_artifact_state(id, changes)` ([saving artifact state](docs/runtime.md#saving-artifact-state)). `owpp import` restores artifacts, `owui.artifacts` gives them to plugin tests, and the generated parent has an `INSTALL_ARTIFACTS` valve. Artifacts need Open-WebUI v0.14.1; on an older version the runtime logs a warning and skips them. The protocol stays at 0.10.

- Function Updates example 0.2.0 has an artifact with an admin-only page and a `widget.html` Home widget that list the functions with an update. The function saves a summary in the artifact's state after each check and at startup or enable; the page and widget show it without a tool call. The existing `/function-updates` page stays for **Check now**, **Force update** and **Update**. It needs Open-WebUI v0.14.1 ([Function Updates](examples/plugins/function_updates/README.md)).

### Fixes

- Stale Data Dashboard 1.4.0: a note's title opens the note. Before, it linked to `/n/<id>`, which Open-WebUI does not have.
- The docs, the deploy warning and the example READMEs named Settings > Interface for **iframe Sandbox Allow Same Origin**. Since Open-WebUI v0.14.0, it is under Settings > Preferences.

## 0.11.3 (2026-12-13)

### New Features

- **Warning:** Function Updates installs code from the internet with admin rights. Read [its warning](examples/plugins/function_updates/README.md) before you run it in production.
- Function Updates example 0.1.0 checks other functions that name a git repository (or `owpp` source pins) for updates on a schedule, with allow/block lists, optional `AUTO_UPDATE`, admin inbox notifications, and an admin-only page with **Force update** for single-file functions and **Update** for `owpp` plugins, which it rebuilds from their repository ([Function Updates](examples/plugins/function_updates/README.md)).
- `owpp deploy` records each plugin folder's repository, path and digest in the function's `meta.origin`. A new `origin` library has `plugin_folder_digest` ([origin](docs/libraries.md#origin)).

## 0.11.2 (2026-12-13)

### New Features

- `sandbox: auto` under `tool:` installs the real tool while Open-WebUI's tool sandbox is off, and the stub while it is on ([`sandbox: auto`](docs/plugin-format.md#sandbox-auto)). Excalidraw 3.4.1 uses it, so with the sandbox off the model reads the real result of each call, and `run_program` works.
- mcpo Sync 0.4.2 has a `NAME_SUFFIX` valve for the text after each server name. It is `(mcpo)` by default, and an empty value adds none.
- A scheduled sync can override `every_replica()` to run on each replica, not only on one ([scheduled sync](docs/libraries.md#scheduled-sync)).

### Fixes

- The `tool_calls` library finds the recorded answer inside the list of text parts that Open-WebUI's MCP server returns. Before, a hook or outlet that got such a result did not make the call.
- mcpo Sync 0.4.1 gives each synced tool server an `access_grants` list, read for every user by default. The `PUBLIC_READ`, `ALLOW_PUBLIC_SERVERS` and `DENY_PUBLIC_SERVERS` valves choose which servers are public. Grants that an admin set on a server stay. Open-WebUI 0.14.0 keeps a connection without grants admin-only, so users who are not admins saw no mcpo server in a chat. Set other grants in `config.yaml`, for all servers or for one ([mcpo Sync](examples/plugins/mcpo_sync/README.md)). Seen on Open-WebUI 0.14.0.
- mcpo Sync 0.4.2 rebuilds Open-WebUI's cached tool list after a sync. Before, a new server could be missing until an admin saved the Connectors page. With `ENABLE_PERSISTENT_CONFIG=false`, each replica now runs the sync. Seen on Open-WebUI 0.14.0.

## 0.11.1 (2026-12-12)

### New Features

- `owpp check` fails for an `open_webui` import or a table method that the pinned Open-WebUI does not have, and gives the new name ([Open-WebUI names](docs/commands/check.md#open-webui-names)).
- `owpp check` warns about a settings key or an API path that Open-WebUI 0.14.0 renamed, such as `task.model.default`.
- `owpp migrate` changes each name, keyword argument, settings key and API path that Open-WebUI 0.14.0 renamed 1:1, at every protocol version ([Open-WebUI renames](docs/commands/migrate.md#open-webui-renames)).

### Fixes

- Theme Designer Pro: on Open-WebUI 0.14.0, the AI consultant finds the System Model again, in place of importing two functions that no longer exist.

## 0.11.0 (2026-12-12)

### Breaking

- The `jobs` library no longer adds an `ENABLE` valve to a scheduled sync. Disable the function to stop it. A stored `ENABLE: false` has no effect after the deploy, so disable that function first.
- New plugins from `owpp init` and `owpp create` have no `ENABLE` valve.
- A deploy no longer enables an existing function, even one with `global: true`. It activates only a new function. A disabled function stays disabled.
- LiteLLM Model Sync example 0.4.0 and mcpo Sync 0.4.0 have no `ENABLE` valve. Both declare `SYNC_INTERVAL_MINUTES` in their code, with its default still from `LITELLM_SYNC_MINUTES` and `MCPO_SYNC_MINUTES`.

### New Features

- `owpp.lib` has `plugin_sync_minutes()`, the default sync interval from `jobs:`. A new scheduled sync from `owpp init` or `owpp create` declares its `SYNC_INTERVAL_MINUTES` valve with it.

### Fixes

- The Open-WebUI community site accepts a bundle whose function class has a base, such as `class Event(PluginScheduledSync)` ([the community site line](docs/bundling.md#the-community-site-line)). The next deploy updates each such function once.
- The test harness no longer fails with `database is locked` when an earlier test left a database connection open in the middle of a write.

## 0.10.2 (2026-12-12)

### New Features

- LiteLLM Model Sync example 0.3.2: the `ALLOW_MODELS` and `DENY_MODELS` valves hide models by a regular expression on the gateway's model name ([allow and deny lists](examples/plugins/litellm_model_sync/README.md#allow-and-deny-lists)).

## 0.10.1 (2026-12-10)

### Fixes

- `mcpo_sync` no longer removes every synced tool server when mcpo answers with an empty server list, as it can while it starts or reloads its config. It asks again after `EMPTY_RETRY_SECONDS` (default 30) and leaves the tool servers as they are if the list is still empty.

## 0.10.0 (2026-12-09)

**Open-WebUI v0.14.0, and an Excalidraw that listens.** owpp now pins and tests Open-WebUI v0.14.0, which renamed 15 lifecycle events. A function that listens for an old name never hears the event. So the protocol moves to 0.10, and `owpp migrate` renames the events in your code ([upgrading](docs/upgrading.md#09-010)). Excalidraw 3.4.0 no longer polls: its editor listens to server-sent events, which a new `pubsub` library carries across workers and replicas. Theme Designer Pro is now a legacy example.

### Breaking

- Open-WebUI v0.14.0 renamed events, such as `function.enable_started` to `function.enabling` and `chat.finished` to `chat.response_completed` ([the full list](docs/upgrading.md#09-010)). A handler with an old name never fires. Bundling now refuses an old name, with the new name as a hint.
- The protocol moves to 0.10. `owpp migrate` sets it, and renames the old event names in `function.py`, `tool.py` and `shared.py`. Move all your owpp pins before you migrate: an older owpp refuses a 0.10 manifest ([upgrading](docs/upgrading.md#09-010)).
- A function whose bundle listens for a renamed event needs Open-WebUI 0.14.0 or newer. The `assets`, `jobs` and `live_reload` libraries do. `owpp deploy` reads the instance's version and stops for such a function when the instance is older ([what a deploy does](docs/commands/deploy.md#what-a-deploy-does)). To deploy to an older Open-WebUI, stay on owpp 0.9.
- Five examples now set `required_open_webui_version: 0.14.0`, for the same reason: `litellm_model_sync`, `mcpo_sync`, `page_banners`, `stale_data` and `theme_designer_pro`. The first four go to a new patch version.

### New Features

- Excalidraw 3.4.0: the editor listens to a stream of server-sent events instead of polling every 1.5 s, so a change shows at once. It works with one worker, with several, and with Redis ([changes reach the editor at once](examples/legacy/excalidraw/README.md#changes-reach-the-editor-at-once), [#163](https://github.com/zmnatz/open-webui-plugin-protocol/issues/163)).
- The `pubsub` library tells open pages and SSE streams that something changed, so that a plugin does not poll. A message reaches the subscribers in the process at once, and the other workers and replicas when Open-WebUI has Redis ([pubsub](docs/libraries.md#pubsub), [#221](https://github.com/zmnatz/open-webui-plugin-protocol/issues/221)).
- `owpp check` and bundling know every event that Open-WebUI renamed (15 names). Real events whose names look like a typo of a new name, such as `chat.deleted`, stay accepted.

### Changes

- **Open-WebUI v0.14.0:** the test harness, `owpp live` and the live suite run on it (`ghcr.io/open-webui/open-webui:v0.14.0-slim`). A guided regeneration no longer makes a stopped call, because v0.14.0 puts the new instruction after the revised reply ([the tool_calls library](docs/libraries.md#the-record-of-calls)).
- Open-WebUI v0.14.0 moved the Admin Panel's Functions, Users, Groups, Evaluations and Documents pages under `/settings/admin/`, and gave each Admin Settings tab an address, such as `/settings/admin/integrations`. The screenshot scripts open these pages at their new addresses.
- The Theme Designer Pro example is now a **legacy** example. G30 still maintains the original. The example only shows how to adapt a large plugin to owpp, and owpp does not keep it current with the original or with each Open-WebUI version. Its tests, live tests and screenshot script stay as examples, and a run skips them. The examples overview and the docs menu list it apart.
- The screenshots workflow also runs on a pull request that changes the pinned Open-WebUI version ([screenshots](docs/screenshots.md)). It keeps the failure screenshots as an artifact.

### Fixes

- Excalidraw 3.4.0: a save from an older version no longer brings back the label of a shape that the model removed since.
- The vision router screenshot waits until the picture is uploaded before it sends the message. Before, a slow runner could send it with no picture.

## 0.9.3 (2026-12-05)

**Excalidraw in Open-WebUI's tool sandbox.** Excalidraw 3.3.0 works with `ENABLE_TOOL_SANDBOX=true`. The sandbox cannot run owpp's libraries or reach the database, where the drawing lives. So Open-WebUI installs a stub of the tool, and the plugin's filter runs the real tool in the server process. Each call runs once, and the drawing works the same with the sandbox on or off. Any owpp tool can do the same with `tool: {sandbox: true}` ([tools in the tool sandbox](docs/plugin-format.md#tools-in-the-tool-sandbox)). Drawings also keep each change when Open-WebUI runs several workers or replicas.

The tool sandbox is in Open-WebUI's `dev` branch, not in a tagged release yet. owpp tests it on the `dev-slim` image.

### New Features

- `owpp check` writes a note for each tool that does not load in Open-WebUI's tool sandbox, and never fails the check for it ([tool sandbox](docs/commands/check.md#tool-sandbox), [#196](https://github.com/zmnatz/open-webui-plugin-protocol/issues/196)).
- `tool: {sandbox: true}` in plugin.yaml makes a tool work with Open-WebUI's tool sandbox (`ENABLE_TOOL_SANDBOX=true`). Open-WebUI installs a stub of `tool.py` that loads in the sandbox, and the function makes the calls with the real `tool.py`, which can use `shared.py`, `owpp.lib` and the database ([tools in the tool sandbox](docs/plugin-format.md#tools-in-the-tool-sandbox), [#194](https://github.com/zmnatz/open-webui-plugin-protocol/issues/194), [#197](https://github.com/zmnatz/open-webui-plugin-protocol/issues/197)).
- The `tool_calls` library makes those calls: `class Filter(PluginToolCalls)`, or `plugin_tool_calls()` and `plugin_tool_results()` in the Filter's own hooks. It records each call, so a call is made once ([tool_calls](docs/libraries.md#tool_calls), [#197](https://github.com/zmnatz/open-webui-plugin-protocol/issues/197)).
- `owpp.testing.Talk` runs a chat in which the model calls a tool, as Open-WebUI's tool loop does, to test a `sandbox: true` tool ([a chat that calls a tool](docs/testing/harness.md#a-chat-that-calls-a-tool)).
- Excalidraw example 3.3.0 works with Open-WebUI's tool sandbox on, through `sandbox: true` and the `tool_calls` library ([the tool sandbox](examples/legacy/excalidraw/README.md#the-tool-sandbox), [#194](https://github.com/zmnatz/open-webui-plugin-protocol/issues/194), [#197](https://github.com/zmnatz/open-webui-plugin-protocol/issues/197)).
- `OWPP_LIVE_IMAGE` runs `owpp live` on another Open-WebUI image, such as one with a feature the pinned release lacks ([live in your own repository](docs/commands/live.md#your-own-services-and-settings)).
- `owpp live` prints the Open-WebUI image it runs, and pulls the `OWPP_LIVE_IMAGE` image before each run, so a tag such as `dev-slim` never runs an old copy ([live in your own repository](docs/commands/live.md#your-own-services-and-settings)).
- `plugin_chat_update` in the `chat_data` library no longer loses a write from another `UVICORN_WORKERS` worker or replica ([concurrent changes](docs/libraries.md#concurrent-changes), [#198](https://github.com/zmnatz/open-webui-plugin-protocol/issues/198)).
- In the test harness, `plugin.call("request", body)` runs a filter's `request` hook as Open-WebUI does, with the user's valves ([the test harness](docs/testing/harness.md#calling-the-plugin)).

### Fixes

- A `sandbox: true` tool's stub answers `{"owpp_call": "recorded", "tool": ..., "note": ...}`, not `pending`. A model read "pending" as "not done yet", sent the call again, and the change was made twice ([tool_calls](docs/libraries.md#tool_calls), [#211](https://github.com/zmnatz/open-webui-plugin-protocol/issues/211)).
- A tool with the plugin runtime no longer fails to save in Open-WebUI's tool sandbox with `No module named 'logging'`.
- In the test harness, saving valves (and anything else that runs event functions) waits for their handlers to finish. Before, a handler whose request took longer than 50ms to answer, such as a scheduled sync on a busy CI runner, could still be running when the test checked what it wrote.
- The `chat_data` and `routes` libraries treat Open-WebUI's `temporary:` chat ids as temporary chats. Before, a temporary chat failed with "is not saved yet", and `WritableChat` answered 404 for it.

## 0.9.2 (2026-12-03)

### New Features

- `owpp check` warns for a tool method or a function hook written as `def`: Open-WebUI now requires `async def`, and refuses to load the plugin otherwise. For a plugin with a `source:`, it gives a note, which never fails the check ([async def](docs/commands/check.md#async-def), [#191](https://github.com/zmnatz/open-webui-plugin-protocol/issues/191)).

### Fixes

- `owpp create` writes a pipe's `pipes` method as `async def`.
- Excalidraw example 3.2.1 and Clear thinking tags example 0.2.2: the filter's `outlet` is `async def`, so newer Open-WebUI loads it.

## 0.9.1 (2026-12-03)

### Fixes

- The runtime of a plugin with a tool or skill installs it on Open-WebUI builds where `replace_imports` is now `upgrade_source`. Before, the sync failed with `ImportError: cannot import name 'replace_imports'` ([#187](https://github.com/zmnatz/open-webui-plugin-protocol/issues/187)).

## 0.9.0 (2026-12-02)

### New Features

- `owpp deploy --warn-on-downgrade` (action input `warn-on-downgrade`) answers a version that goes back without refusing the run: each such function keeps its live code and its live valves, the report warns for it, and every other plugin deploys as usual, with exit 0. `--force` stays the deliberate rollback, and a deploy refuses the two together ([deploying an older version](docs/commands/deploy.md#deploying-an-older-version), [#174](https://github.com/zmnatz/open-webui-plugin-protocol/issues/174)).

### Refactor

- Every bundle now knows its kind and id as `PLUGIN_KIND`, `PLUGIN_ID`, `PLUGIN_FUNCTION_ID` and `PLUGIN_TOOL_ID` from the always-on `identity` library, fixed when it loads. The old `plugin_function_id()` lookup is gone, and the scheduled sync, ownership markers, claim keys, stored-valve and token lookups, the runtime and both sync examples use the same values. Outside Open-WebUI the identity is unknown, and the new library's test keeps the derivation in step with the vendored protocol's `ASSET_KEY` and `RELOAD_FUNCTION_ID` ([the identity library](docs/libraries.md#identity), [#175](https://github.com/zmnatz/open-webui-plugin-protocol/issues/175)).
- A new always-on `managed` library holds the keep/add/replace/remove decision for a collection a plugin owns, by entry id. The deploy's function prune and adoption, the runtime's tool and skill install/remove, and mcpo sync's tool-server write use it. Each caller keeps its reads, writes and safety policy, and an empty ownership set changes nothing ([the managed library](docs/libraries.md#managed), [#176](https://github.com/zmnatz/open-webui-plugin-protocol/issues/176)).
- A new `json_fetch` library reads a JSON document over HTTP with an optional bearer key and timeout, logs a non-ok status and raises before the caller writes. mcpo Sync reads its server list through it; parsing the list stays in the example ([the JSON fetch library](docs/libraries.md#json_fetch), [#177](https://github.com/zmnatz/open-webui-plugin-protocol/issues/177)).
- LiteLLM Model Sync reads the gateway through `plugin_fetch_json` and decides which model configs to write and remove through `managed_plan`. Its own rules stay its own: a config someone renamed is left alone unless `ADOPT_EXISTING`, and a config is only deletable when the connection that wrote it answered with models, so an empty or failed answer still deletes nothing ([the example](examples/plugins/litellm_model_sync/README.md), [#178](https://github.com/zmnatz/open-webui-plugin-protocol/issues/178)).

## 0.8.2 (2026-12-01)

### New Features

- LiteLLM Model Sync: syncs `max_input_tokens` from `/model/info` into Open-WebUI's `compact_token_threshold` across all models, controlled by `SET_COMPACTION_THRESHOLD` and `COMPACTION_THRESHOLD_RATIO` ([`litellm_model_sync`](examples/plugins/litellm_model_sync), [#170](https://github.com/zmnatz/open-webui-plugin-protocol/issues/170)).

### Documentation
- The examples split into the ones written here (`excalidraw`, `mcpo_sync`, `stale_data` and `litellm_model_sync`) and the ones sourced from upstream (`clear_thinking_tags`, `vision_router`, `inline_visualizer`, `page_banners` and `theme_designer_pro`), and the README, the docs menu, the examples index and the examples guide ([examples](https://github.com/zmnatz/open-webui-plugin-protocol/blob/develop/docs/agents/examples.md)) list them separately ([#167](https://github.com/zmnatz/open-webui-plugin-protocol/issues/167)).

## 0.8.1 (2026-11-29)

### Fixes

- Excalidraw example: an edit saved in the editor no longer overwrites a change the model made while the user was editing. The editor now sends the version it edits from, the server keeps what changed after that version, and the editor shows the merged drawing.

### Refactor

- Excalidraw example: the filter builds the editor's artifact from the chat id. `show_excalidraw`'s result now holds only `"excalidraw_artifact": true`, so the model no longer sees the iframe HTML.
- Excalidraw example: the editor's element repair moved from the page into `static/elements.js`, which Open-WebUI serves at `/excalidraw/elements.js`. Its tests run it with Node.
- Excalidraw example: the editor page is one template with one import map that the server fills in, so the page imports the same bare names whether React and Excalidraw come from esm.sh or from the self-hosted build. The two head templates and the two editor modules are gone.

## 0.8.0 (2026-11-28)

### New Features

- The `owpp create` wizard now asks for a git skill's path before its id, and suggests the id that `owpp import` would give it; the path no longer has a default ([the skill id](docs/creating.md#the-skill-id-it-suggests), [#149](https://github.com/zmnatz/open-webui-plugin-protocol/issues/149)).
- A `source:` can say `follow: false`: `owpp pull` then keeps the pin and reports `pinned, follows nothing`, and `--latest` builds and dry runs use the pinned commit. `owpp import` and the `owpp create` wizard write it when you give them a full commit SHA; given `HEAD` or no name, both follow the default branch, and `owpp import` now accepts `HEAD`. An existing `source:` with no `branch:`, `tag:` or `follow:` still follows the default branch ([what `owpp pull` follows](docs/plugin-format.md#what-owpp-pull-follows), [#136](https://github.com/zmnatz/open-webui-plugin-protocol/issues/136)).
- owpp keeps what it takes from git in `.owpp/` beside the plugins folder, so it fetches a pinned file once and needs no network for it after that; the folder ignores itself, and you should add `.owpp/` to your `.gitignore` too ([the `.owpp/` folder](docs/bundling.md#the-owpp-folder), [#147](https://github.com/zmnatz/open-webui-plugin-protocol/issues/147)).
- The GitHub Action keeps `.owpp/store/` between runs with its new input `cache: "true"` ([caching the git sources](docs/testing/ci.md#caching-the-git-sources)).
- **Breaking:** `owpp test` runs each plugin against the real Open-WebUI v0.13.5, in the test process, in place of the mock ([the test harness](docs/testing/harness.md), [ADR 0004](docs/adr/0004-unit-tests-run-the-real-open-webui.md), [#126](https://github.com/zmnatz/open-webui-plugin-protocol/issues/126)). owpp now runs on Python 3.12, the Python of that Open-WebUI. `owpp test -- -n auto` runs the tests in parallel, and `@pytest.mark.fresh_open_webui` (or `OWPP_FRESH_OPEN_WEBUI=1`) gives a test a new Open-WebUI. The `test` extra installs Open-WebUI's slim packages at its versions, and the first run downloads Open-WebUI's code to `OWPP_CACHE_DIR`. `MockOpenWebUI`, `Record` and the `open_webui` type stubs are gone: `Harness` takes their place, `grants(row)` reads access grants, `owui.set_tool_valves()` saves a tool's valves, `owui.send()` runs Open-WebUI's whole chat pipeline, `owui.load()` runs `owpp deploy` itself, and a plugin's filter, action, pipe and tool calls go through Open-WebUI's own code (`owui.add_model()` turns an action on for a model), the model is aimock (run with Bun, Node or Docker, whichever is installed; `owui.serve_model()` adds model ids), and `owpp test --editor` gives the folder an editor needs. The rows of `owui.tools`, `owui.models` and the other tables are copies now. [Upgrading](docs/upgrading.md#07-08) lists what a test may need to change.

### Fixes

- A hand-written value such as `version: 1.10` or `title: 007`, in `function:`, `tool:`, a SKILL.md or an `owpp create --spec` file, is now read as written (before, as `1.1` and `7`, and `--spec` could crash), so a header value written `True` now stays `True` instead of becoming `true` ([`function:`](docs/plugin-format.md#function), [#151](https://github.com/zmnatz/open-webui-plugin-protocol/issues/151)).
- A `source:` branch or tag that looks like a number or a YAML word, such as `1.10`, `007` or `True`, is now followed as written, and `owpp create` and `owpp import` write it in quotes; before, `owpp pull` could look up another name (`1.1`), and `owpp create --spec` could crash ([what `owpp pull` follows](docs/plugin-format.md#what-owpp-pull-follows), [#151](https://github.com/zmnatz/open-webui-plugin-protocol/issues/151)).
- owpp refuses a file in `.owpp/` that was changed after owpp wrote it, and a `.owpp/` that git tracks ([troubleshooting](docs/troubleshooting.md#a-file-in-owpp-was-changed)).
- `owpp import` accepts a full commit SHA in the URL or `--ref`, as the `owpp create` wizard does, and pins that commit ([owpp import](docs/commands/import.md), [#137](https://github.com/zmnatz/open-webui-plugin-protocol/issues/137)).
- `owpp check --since` now fails when a local skill changes without a new version in a plugin that takes other code from git ([owpp check](docs/commands/check.md#a-change-needs-a-new-version), [#134](https://github.com/zmnatz/open-webui-plugin-protocol/issues/134)).

### Refactor

- A dry run reports the same steps that `owpp deploy` then does, because the deploy decides each step of a function before it writes ([owpp deploy](docs/commands/deploy.md#what-a-deploy-does), [#132](https://github.com/zmnatz/open-webui-plugin-protocol/issues/132)).
- `owpp check --since` compares the two bundles as the deploy does, so a plugin whose code differs only in an import prefix that Open-WebUI rewrites (`from utils`) no longer needs a new version ([owpp check](docs/commands/check.md#a-change-needs-a-new-version), [#131](https://github.com/zmnatz/open-webui-plugin-protocol/issues/131)).
- A dry run now says what a deploy would do to a new function (`would create, activate, make global`), and no longer reports a tool or skill as changed when Open-WebUI only rewrote its old import prefixes on save ([owpp deploy](docs/commands/deploy.md)).
- The `existing-plugins` experiment is gone (`examples/existing-plugins/` and its page): it measured tests written against the mock, and plugin tests now run on the real Open-WebUI. The `test-existing-plugin` skill stays.

### Documentation

- In the guide, only one page now says what `follow: false` and `.owpp/` do, and the other pages link to it ([writing the guide](docs/contributing.md#writing-the-guide), [#157](https://github.com/zmnatz/open-webui-plugin-protocol/issues/157)).

## 0.7.2 (2026-11-27)

- The documentation site now uses Simplified Technical English: short active sentences, numbered steps, and one full explanation of each thing ([#123](https://github.com/zmnatz/open-webui-plugin-protocol/pull/123)).
- `AGENTS.md` and the contributing guide now give the same writing rules for new docs ([#122](https://github.com/zmnatz/open-webui-plugin-protocol/pull/122)).
- The mock Open-WebUI stores a function as a deploy leaves it: the deploy's `meta` (`managed_by`, the description with its note, `sources`, `requires`) beside `manifest`, and the code with its imports rewritten as Open-WebUI rewrites them; its `replace_imports` rewrites them too. A test that expects `meta.description` to be the header's alone reads `meta.manifest["description"]` instead ([the mock](docs/testing/harness.md)).

## 0.7.1 (2026-11-27)

- `owpp check` finds undefined names scope by scope, as Python does: a name defined only inside another function or class is now reported, and names bound by `match` patterns no longer are.
- `MockOpenWebUI(sources=...)` takes the `Sources` it reads a `source:` plugin's files through. The `owui` fixture still fetches each file once per test run; a mock you make yourself without one now fetches for itself rather than sharing with the run ([the mock](docs/testing/harness.md)).
- `owpp import` writes only the `jobs:` settings that differ from their defaults, as it already did for `static:` and `assets:` ([owpp import](docs/commands/import.md), [#97](https://github.com/zmnatz/open-webui-plugin-protocol/issues/97)).
- `owpp import --instance` takes `--ca-cert`, `--client-cert` and `--client-key`, as `owpp deploy` does ([owpp import](docs/commands/import.md), [#96](https://github.com/zmnatz/open-webui-plugin-protocol/issues/96)).

## 0.7.0 (2026-11-27)

The headline is **live tests**: a plugins repository tests its plugins on a real, throwaway Open-WebUI, over its API and in the browser, with one command, and an agent can write those tests for a plugin that already works.

- **Live tests in your repository: `owpp live`** ([owpp live](docs/commands/live.md), [#84](https://github.com/zmnatz/open-webui-plugin-protocol/issues/84), [ADR 0003](docs/adr/0003-owpp-live-in-owpp.md)). It starts a throwaway Open-WebUI v0.13.5 in Docker with aimock as its models, deploys the plugins, runs the repository's live tests in `live/` and removes it all again; `--up` leaves it running to try things. A `live/compose.yaml` is layered on owpp's stack for a repository's own services and settings, and `live/aimock/` holds what the model answers. Its pytest fixtures: `api`, `user_api`, `aimock` (what Open-WebUI sent the model), and Playwright pages signed in as the admin and a user, or signed out ([live tests in your repository](docs/testing/live.md#live-tests-in-your-repository)). Run it as `uvx owpp live`, or `uvx --from 'owpp[live]' owpp live` for tests in the browser (the `live` extra adds Playwright).
- **`owpp import`** makes a plugin folder from code that already exists ([owpp import](docs/commands/import.md), [#82](https://github.com/zmnatz/open-webui-plugin-protocol/issues/82)). From a git repository (a GitHub or GitLab page of a folder or file, or a clone URL), it finds the function, the tool and the skills in the folder, or takes a whole owpp plugin, and pins them at the branch's current commit, never copying them. From a `.py` file, or a function on Open-WebUI (`--instance <id>`, signed in as the deploy is), it moves the docstring header into `plugin.yaml`, so the bundle is the same code again. What owpp put into a function it deployed comes back out as what it was made from (`include:`, `templates/`, `config.yaml`, the tool and the skills, and `requires:`, which the deploy now records in `meta.requires`), and so do the Shared Assets Protocol's blocks when they are byte-identical to owpp's copy ([what owpp put into it](docs/commands/import.md#what-owpp-put-into-it-taken-back-out)). It then runs `owpp check`. This is how a function written for Open-WebUI is now tested as it is ([#52](https://github.com/zmnatz/open-webui-plugin-protocol/issues/52)).
- **A second agent skill,** [`test-existing-plugin`](skills/test-existing-plugin/SKILL.md): tests for a function or plugin that already works, against the mock, with what looks wrong reported rather than fixed, its live tests with `owpp live`, and in this repository its screenshots ([with an AI agent](docs/ai-agents.md#the-test-existing-plugin-skill)).
- [A plugin that already works](https://github.com/zmnatz/open-webui-plugin-protocol/blob/v0.7.2/docs/testing/existing-plugins.md): the `test-existing-plugin` skill tried on Classic298's Better Banners and on the Excalidraw example, with bugs planted in each to see what the tests catch (14 of 16, 16 of 19). Both are in [`examples/existing-plugins/`](https://github.com/zmnatz/open-webui-plugin-protocol/tree/v0.7.2/examples/existing-plugins), runnable. The skill now asks for a test of hostile markup in every field a plugin shows, and for valve values no constant in the code has.
- **Protocol 0.7**, to match the release: no key changes, so a 0.5 manifest means the same and `owpp migrate` only records the number. owpp 0.6 refuses a 0.7 manifest, so move every pin before migrating ([upgrading](docs/upgrading.md#06-07)).
- The live suite runs on `owpp live`, and drives Open-WebUI's chat page with Playwright too ([tests in the browser](docs/testing/live.md#tests-in-the-browser)). Its first browser test shows the chat page running the tool a model calls, which the API hands back instead.
- [Excalidraw](examples/legacy/excalidraw) 3.1.1: its scene API no longer sends `Access-Control-Allow-Origin: *`, and the editor saves as JSON instead of the text/plain that only avoided a CORS preflight. Both were for an editor running at another origin, but it needs iframe Sandbox Allow Same Origin and so runs at Open-WebUI's own; found by the experiment above. Its test of `SESSION_TOKEN_HOURS` sets 2 hours, not 1, so code that ignored the valve for a fixed hour fails it.
- `owui.load()` refuses a loose `<id>.py` with the `owpp import` that makes a plugin of it, instead of `NotADirectoryError`.
- Fixed: the `open_webui` stubs no longer depend on the Python that writes them (3.15's `json.loads` has an `array_hook`).

## 0.6.3 (2026-11-26)

- Docs: the published docs site counts visits with Google Analytics.
- Docs: each example's page has a **Get the built function** button: a popup with the one file `owpp deploy` stores, a copy button, and a link to the file, an address Open-WebUI's **Import from URL** takes (`.../examples/downloads/<id>.py` on the docs site, as of the latest release).

## 0.6.2 (2026-11-25)

- Open-WebUI v0.13.5: the live suite and the screenshots run on it (`ghcr.io/open-webui/open-webui:v0.13.5-slim`), every example passes there, and the screenshots are retaken. The screenshot scripts type a message with `send()`, which checks the chat input holds all of it: v0.13.5's input takes typing while it loads and can lose what was typed.
- [`theme_designer_pro`](examples/legacy/theme_designer_pro) follows upstream Theme Designer Pro 1.23.0 (commit `34345ea`): its palette sets Open-WebUI v0.13.5's base colours and steps aside for a user's own; the Surfaces tab replaces the Sidebar Transparency and Overlay Transparency valves; Allow Personal Themes and Auto Sync start on. On top of it, one change for v0.13.5, which dropped Open-WebUI's own OLED Dark theme: the designer's OLED mode is kept under a key of its own, so it lasts past the next page load. The change is `adapt/open-webui-0.13.5.patch`, for the next copy taken from upstream ([what changed for v0.13.5](examples/legacy/theme_designer_pro/README.md#what-changed-for-open-webui-v0135)).

## 0.6.1 (2026-11-22)

- Fixed: the `assets` library fills `asset_vars()` placeholders in one pass, so a value that holds another placeholder's text (a valve someone typed) is served as written instead of being filled again ([#69](https://github.com/zmnatz/open-webui-plugin-protocol/issues/69), [libraries](docs/libraries.md#assets)).
- Fixed: `owpp check` and the bundler refuse a function that changes the app's route list itself (`app.routes.insert(...)`, `app.routes[:] = ...`, `del app.routes[0]`, ...), which added routes past the sign-in guard as surely as `include_router` ([#68](https://github.com/zmnatz/open-webui-plugin-protocol/issues/68), [libraries](docs/libraries.md#routes)).
- Docs: Theme Designer Pro is in the Examples menu, and the docs build fails on an example the menu leaves out.

## 0.6.0 (2026-11-22)

- A tool embeds only the templates it lists, with `tool: templates: [launcher/]`, so a function's large page is not copied into its tool ([plugin format](docs/plugin-format.md#tool)).
- The mock sends events about users and models (`owui.emit("user.deleted", {"type": "user", "id": ...})`), has `decode_token`, and answers a plugin that asks a model itself: `owui.model_reply`, with what it was asked in `owui.completions` ([the mock](docs/testing/harness.md)).
- A new example, [`theme_designer_pro`](examples/legacy/theme_designer_pro), adapted from G30's Theme Designer Pro: a 1.3 MB event function broken into templates, routes behind the sign-in guard, `@on` handlers, a tool and a skill, with what changed explained for its author.

## 0.5.0 (2026-11-22)

- Protocol 0.5: a plugin's files import what they use, and the bundler refuses one that does not. `owpp migrate` writes the imports into a 0.3 plugin; a plugin taking 0.3-style code from git is refused until `owpp pull` moves it to a migrated commit ([upgrading](docs/upgrading.md#04-05)).
- A plugin's files are ordinary Python: each imports what it uses, including its shared code (`from shared import NAME`) and the libraries (`from owpp.lib import PluginAdmin, plugin_mount`), so it reads, lints and type-checks on its own. The bundler removes those imports, says which library a name needs in `include:`, and refuses the forms that would break once bundled ([bundling](docs/bundling.md#imports-between-the-files)).
- `owpp create` writes plugins that import the library names they use.
- `{{file:NAME}}` is deprecated, and `owpp check` warns about it: use `templates/` and `plugin_template_text()`. A tool can now read the templates too, with `include: [templates]` under `tool:`; `owpp create` writes a rich-UI tool that way.
- owpp ships type stubs for `open_webui`, written from the mock, so an editor resolves what a plugin imports from Open-WebUI ([the mock](docs/testing/harness.md)).
- `owpp.testing.plugin_source(path)` imports a plugin's files as modules for tests of their logic, each plugin with its own `shared.py` and libraries ([writing a test](docs/testing/writing.md#testing-logic-directly)).
- `owpp check` warns about a plugin name that replaces a library name in its bundle, and about `from __future__` lines that differ between `shared.py` and the files it goes in front of.
- The runtime's `_plugin_ensure()` is now `plugin_ensure()`, imported from `owpp.lib`.
- `include: [static]` brings in `routes`, which it mounts its files with.

## 0.4.1 (2026-11-21)

- Project: releases follow gitflow. Changes merge into `develop`; a release is started from the Actions tab, and merging it into `main` tags it, publishes it and merges `main` back into `develop`. `main` and the docs site are now always the latest release ([contributing](docs/contributing.md#releasing)).

## 0.4.0 (2026-11-21)

- The live suite deploys the examples to a real Open-WebUI v0.13.4 (`-slim`), with [aimock](https://github.com/CopilotKit/aimock) as its models, and checks what the mock cannot, on every pull request ([the live suite](docs/testing/live.md#this-repositorys-live-suite)).
- `tools/screenshots/run.py --up` starts the same Open-WebUI and leaves it running, to try a plugin by hand with no real model and nothing leaving the machine ([trying things out in isolation](docs/testing/live.md#trying-things-out)).
- The mock passes filters `__model__` (`plugin.inlet(..., model=)`, default `"mock-model"`) and has `open_webui.utils.misc.get_last_user_message_item` ([the mock](docs/testing/harness.md)).
- Two filter examples: [`clear_thinking_tags`](examples/plugins/clear_thinking_tags), an outlet adapted from Haervwe's Clear thinking tags, and [`vision_router`](examples/plugins/vision_router), an inlet adapted from open-webui's Dynamic Vision Router.
- Docs: a Testing section (writing a test, recipes for each kind of plugin, the mock, a real Open-WebUI, CI), and the owpp agent skill's [testing steps](skills/owpp/references/testing.md).
- Manifests stay `protocol: "0.3"`, and bundles are the same as 0.3.1's: nothing to migrate ([upgrading](docs/upgrading.md#03-04)).

## 0.3.1 (2026-11-20)

- `owpp build` bundles the plugins into a folder that `owpp deploy --from` deploys elsewhere, with no checkout or git sources ([`owpp build`](docs/commands/build.md)).
- `owpp deploy --no-prune` (the action's `no-prune`) deploys every plugin and deletes nothing.
- Docs: the home page's reading order is a short "Where to start" table.
- Python API (breaking): `owpp.deploy.Options` is gone, split into `Instance` (the instance URL, credentials and TLS) and `Choices` (what to deploy); use `instance_from_env()`/`choices_from_env()` instead of `options_from_env()`, and pass the new inputs to `plugins_for()`, `deploy()`, `iframe_sandbox_warning()` and `run_deploy()` — the CLI and the GitHub Action are unchanged.

## 0.3.0 (2026-11-20)

- Protocol 0.3: `source: track:` is now `branch:` or `tag:`, which `owpp migrate` rewrites by asking the repository ([upgrading](docs/upgrading.md)).
- `owpp sync` is now `owpp pull`, and deploy's `--sync` (the action's `sync` input) is now `--latest` (`latest`) ([upgrading](docs/upgrading.md)).
- Docs: a page for each command, an [environment variables](docs/environment-variables.md) reference, [troubleshooting](docs/troubleshooting.md) and [FAQ](docs/faq.md) pages, a "Why this" section on the home page, and changelog, contributing and license pages under Project.

## 0.2.1 (2026-11-19)

- `source: {plugin: true}` takes a whole owpp plugin folder from git, such as one of the examples, and bundles it with the owpp reading it ([a whole plugin from git](docs/plugin-format.md#a-whole-plugin-from-git)).
- `ref:` can be left out of a `source:` until `owpp sync` adds it; `owpp check` and `owpp deploy` refuse an unpinned source.
- `owpp test --upstream` also runs the tests of plugins taken whole from git, with the `OPEN_WEBUI_*` variables removed.
- Docs: an [upgrading](docs/upgrading.md) page, and one-sentence changelog entries.

## 0.2.0 (2026-11-19)

- `plugin.yaml` declares its format version with `protocol: "0.2"`; newer versions are refused, and a missing key is read as 0.1 with a warning.
- `owpp migrate [id ...] [--dry-run]` brings manifests up to the current protocol, keeping comments and layout.
- Fixed: saving a parent function's valves (`INSTALL_TOOLS`, `INSTALL_SKILLS`, `TOOL_VALVES`) now applies them right away.
- `requires: {iframe_sandbox_allow_same_origin: true}` makes `owpp deploy` warn when the instance is missing that setting.
- `owpp create [id]` is a wizard that scaffolds any kind of plugin, local or from a pinned git `source:`, with tests and a README.
- `owpp sync [id ...] [--dry-run]` moves a git-sourced plugin's pinned commit to the latest on its branch (`source: track:`) and lists the files that changed.
- `owpp deploy` reports version changes for each function, tool and skill, and records a git-sourced plugin's commit in the function's meta.
- `owpp version` lists and bumps plugin versions with a `CHANGELOG.md` entry, and `owpp check --since <ref>` fails on changes with no new version.
- `owpp deploy` refuses to go back a version unless given `--force`.
- Docs: new Install and Getting started pages.
- Docs: the audit trail and decisions pages are gone, and their known limits moved to [status and limits](docs/README.md#status-and-limits).
- `owpp deploy` can sign in with a username and password, an OIDC token or trusted headers instead of an API key.
- For AI agents: an [`owpp` agent skill](skills/owpp/SKILL.md), `owpp create --spec <file>`, and `llms.txt` on the docs site.
- `owpp deploy` takes CA and client TLS certificates (`--ca-cert`, `--client-cert`, `--client-key`).
- `owpp init` now writes what `owpp create` writes with every answer left at its default.
- Fixed: `owpp check` no longer reports a name as undefined when it is only used after `"name" in globals()`.

## 0.1.0 (2026-11-19)

The first standalone release, extracted from a working deployment and published to [PyPI](https://pypi.org/project/owpp/) as `owpp`.

- Plugin folders with a `plugin.yaml` manifest: a parent function plus an optional tool and skills.
- A bundler that turns a plugin folder into one file per function and tool, with git sources pinned by full SHA.
- A runtime with which the function installs, updates and removes its tool and skills.
- Libraries: `assets`, `config`, `core`, `routes`, `jobs`, `chat_data`, `static`, `templates` and the vendored Shared Assets Protocol.
- A `jobs:` manifest section for scheduled syncs, with their interval declared in `plugin.yaml`.
- `${NAME:-default}` environment templates in `jobs:` and `config.yaml`, resolved when the plugin loads, never when bundling.
- `plugin_token` / `plugin_check_token`: signed, expiring tokens for routes that cannot carry a session.
- A page opened with no session tries the no-input sign-ins, then sends the browser to Open-WebUI's login page.
- `owpp check` warns about undocumented valves and tool methods, and `--strict` fails on warnings.
- `SECURITY.md` describes the trust model and how to report a vulnerability.
- Routes need a signed-in user by default, and `access="public"` opts a single mount out.
- Event handlers by decorator: `@on("event.name")` on a `PluginEvents` class.
- A function's type is read from its top-level class, and `global` applies only to filters and actions.
- The `owpp` CLI with `list`, `check`, `bundle`, `deploy` and `init`.
- A composite GitHub Action that runs `owpp`.
- Excalidraw can load its editor from a host you run (`EXCALIDRAW_ASSETS_URL`).
- `owpp test` runs each plugin's tests against a mock Open-WebUI (`owpp[test]`).
- `owpp init` scaffolds a plugin with a passing test.
- Six example plugins, each with unit tests whose docstrings say how to repeat them by hand.
- A documentation site, published to GitHub Pages.
- Screenshots of the examples on a real Open-WebUI, taken by `tools/screenshots/run.py`.
- Known limitation: the Excalidraw editor needs Open-WebUI's **iframe Sandbox Allow Same Origin** setting (issue #6).
- `access: public` on a tool or skill grants it to every signed-in user.
- `global: false` keeps a per-user toggle filter out of global.
- The mock Open-WebUI fetches a `source:` plugin's pinned files when a test gives no `sources=`.
- `jobs: adopt_markers` lets a sync take over the entries of an earlier sync.
