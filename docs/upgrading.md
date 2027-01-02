# Upgrading owpp

owpp copies the runtime and the libraries into each bundle, so a new owpp changes the code that you deploy. Do the upgrade on a branch, check it, and review the report of a dry run. Then deploy from the merged change.

## Steps

Caution: move all the pins before you migrate (CI, the action, your own computer). An older owpp refuses a manifest with a newer protocol.

1. **Move the pin.** Change the version in each place where you run owpp: `uvx owpp@0.13.4`, `uv tool install owpp==0.13.4`, or the action's `uses: zmnatz/open-webui-plugin-protocol@v0.13.4`.
2. **See what the migration changes:** run `uvx owpp@0.13.4 migrate --dry-run`.
3. **Migrate the manifests:** run `uvx owpp@0.13.4 migrate`. To migrate only some plugins, give their ids.

    ```sh
    uvx owpp@0.13.4 migrate --dry-run
    uvx owpp@0.13.4 migrate
    ```

4. **Check:** run `uvx owpp@0.13.4 check --strict`. It bundles each plugin as the deploy does.
5. **Do a dry run:** run `owpp deploy --dry-run` against your instance. It shows the functions, tools and skills that the new bundles will update.
6. **Give a new version to each plugin whose code changed.** The report of the dry run names it: `code changed, still 1.0.0` or `changed, still 1.0.0`.
    - For the function, run `owpp version <id> patch -m "Built with owpp <version>"`.
    - For a tool that has its own version, also run `owpp version <id> patch --tool`. The version of the function must change too.
    - If the report shows `would update` with no changed part, do nothing. Only [the guide](bundling.md#the-guide-at-the-top) or the data that the deploy records changed.
7. **Commit** the pin, the manifest changes and the new versions together.
8. **Deploy.**

`migrate` changes only what each version step changes, and it keeps comments and layout. It lists each file that it writes, and it does not change a manifest that is already at the current version.

`check` gives a note for each manifest that is still on an older protocol. It gives a warning for a manifest with no `protocol:` key, and `--strict` makes that warning a failure.

## 0.13 -> 0.14

- **Nothing to migrate.** The protocol does not change, and `protocol: "0.10"` stays. Banjo 1.0 does not need a newer protocol.
- **New `tools:` key under `artifacts:`.** An older owpp refuses a manifest with this key. Move all the pins before you use it ([tools of an artifact](runtime.md#tools-of-an-artifact)).
- **The sync removes tools that somebody added by hand to a plugin's artifact.** To keep them, name them in `plugin.yaml`.
- **Repo Board is now Banjo, with a new id.** Your boards do not move by themselves ([from Repo Board to Banjo](#from-repo-board-to-banjo)).
- **Theme Gallery is a legacy example.** If you take it from git, change its `path:` to `examples/legacy/theme_gallery` when you move its `ref:`.
- **Your own compose file for live tests can need a change.** If it sets `DEFAULT_INTERFACE_SETTINGS`, add `"showChangelog": false` to it.

### From Repo Board to Banjo

[Banjo](../examples/plugins/banjo/README.md) 1.0 replaces the example plugin Repo Board. Its id was `repo_board`, and is now `banjo`. Open-WebUI sees a new plugin, so your boards, valves and webhooks do not move to it. Your issues and labels are on your repository's site, and stay.

1. Let the agents finish, and merge or close their pull requests. Banjo does not know the chats and the pull requests of the old boards.
2. Ask in a chat to remove the webhook of each board.
3. Write down the valves that you changed.
4. If you deploy with owpp, remove the folder `repo_board` from your plugins. Import or [pin](plugin-format.md#a-whole-plugin-from-git) `examples/plugins/banjo` in a folder with the name `banjo`.

    **Caution:** the next step removes the tool, the prompts and the skill of Repo Board too.

5. Delete the function `repo_board` in **Admin Panel > Functions**. A full `owpp deploy` also deletes it, if it deployed it.
6. Deploy `banjo`, and set its valves again. The valve `WORK_ANY_ISSUE` is gone: assign an issue to yourself to let an agent work it.
7. Type `/banjo` to make each board again, in a new folder.
8. If your repository's site can reach Open-WebUI, ask in a chat to connect the webhook of each board.
9. Delete the old folders.

If you use one of these names yourself, change it:

| Repo Board | Banjo |
| --- | --- |
| the prompts `/repo-board`, `/repo-board-plan`, `/repo-board-map` | `/banjo`, `/banjo-plan`, `/banjo-map` |
| the skill `repo-board` | `banjo` |
| the tool methods `create_repo_board`, `sync_repo_board`, `repo_board_status` | `create_board`, `sync_board`, `board_status` |
| the variable `REPO_BOARD_SYNC_MINUTES` | `BANJO_SYNC_MINUTES` |
| the variables `REPO_BOARD_TITLE`, `REPO_BOARD_BODY`, `REPO_BOARD_ASSIGN` of your own tracker | `BANJO_TITLE`, `BANJO_BODY`, `BANJO_ASSIGN` |
| the webhook address `/repo_board/github/` | `/banjo/github/` |
| the temporary folders `/tmp/repo-board-…` and the Docker label `com.open-webui.repo-board` | `/tmp/banjo-…` and `com.open-webui.banjo` |

## 0.13.0 -> 0.13.1

- **Nothing to migrate.** The protocol does not change.
- **A plugin taken whole from git can have a local `models:` key.** owpp 0.13.0 refused it ([a whole plugin from git](plugin-format.md#a-whole-plugin-from-git)).
- **`knowledge:` takes names.** An entry that is no ID on the instance is now looked up as a name. Your IDs work as before ([knowledge](plugin-format.md#knowledge)).
- **The deploy report warns about a model that was not installed.** Set the valve that it names ([the base model](runtime.md#the-base-model)).
- **Stale Data Dashboard 1.5.0 shows each user only their own data.** The page with the data of all users is gone, and so is its list of archived users. The `STALE_THRESHOLD_HOURS` valve is now `STALE_AFTER_DAYS` ([Stale Data Dashboard](../examples/plugins/stale_data/README.md)).

## 0.12 -> 0.13

- **Nothing to migrate.** The protocol does not change.
- **New `prompts/` folder and `models:` key.** A plugin can install prompts and workspace models. The runtime picks each model's base model on the instance ([prompts](plugin-format.md#prompts-the-prompts-folder), [models](plugin-format.md#models)).
- **`owpp check` refuses a folder that it ignored before in one case.** If your plugin has a `models/` folder with `.md` files, each file needs an entry in `models:`. If your plugin has a `prompts/` folder with `.md` files, owpp now installs them as prompts. Rename the folder if you use it for something else.
- **Deploy all plugins once.** A model finds a plugin that an older owpp built only every 5 minutes. After a deploy with 0.13, it finds the plugin at once.
- **Each tool gets a new version in its history**, because the runtime in it changed.

## 0.11 -> 0.12

- **Nothing to migrate.** The protocol does not change.
- **The tests run a newer Open-WebUI.** `owpp test` and `owpp live` use it ([owpp mirrors Open-WebUI](testing/harness.md#owpp-mirrors-open-webui)). The `test` extra installs the packages of its slim image.
- **The slim image has fewer packages.** It no longer has `orjson`, `aiocache`, `pytz`, `black` or the `langchain` packages. If your tests import one of them, add it to your own test dependencies.
- **Four valve methods raise for a missing row.** `update_function_valves_by_id` and `update_user_valves_by_id_and_user_id` of `Functions`, and the same two methods of `Tools`, raise `ValueError`. In v0.14.0, they returned `None`. If your code checks for `None`, catch the error.
- **`owpp check` knows the names that Open-WebUI removed.** It gives a note for the built-in tools `create_tool` and `view_note`. It warns about the paths `/api/v1/folders/shared` and `/api/v1/utils/code/format` ([Open-WebUI names](commands/check.md#open-webui-names)).
- **`owpp check` and `owpp migrate` know the session names that Open-WebUI renamed.** Open-WebUI reworked sessions and tokens. `JWT_EXPIRES_IN` is now `BROWSER_SESSION_MAX_AGE`, `SESSION_EXPIRES_IN` is now `SESSION_MAX_AGE`, and `refresh_chat_access` and `refresh_note_access` are now `refresh_access`. A name with no 1:1 replacement, such as `invalidate_token` and `is_valid_token`, gets a line that says what to change by hand ([Open-WebUI names](commands/check.md#open-webui-names)).
- **Some arguments changed, and `owpp check` does not find this.** Change these calls by hand:

    | Call | Now |
    | --- | --- |
    | `Notes.get_pinned_notes_by_user_id(user_id, permission)` | The second argument is `filter`, and it is required. |
    | `Notes.get_tag_counts(filter)` | The first argument is `user_id`. |
    | The built-in tool `generate_video`, with `image_url` | It takes the list `image_urls`. |

- **`owpp migrate` renames `ENABLE_ORJSON` to `ENABLE_JITER`** in an `open_webui.env` import ([Open-WebUI renames](commands/migrate.md#open-webui-renames)).
- **New `artifacts:` key and `artifacts/<id>/` folders.** The protocol does not change. The runtime installs them as Open-WebUI artifacts, saves a SHA-256 in `meta.owpp`, and warns before it replaces files changed in Open-WebUI ([artifacts](runtime.md#artifacts)). `plugin_artifact_state()` saves the data a page reads ([saving artifact state](runtime.md#saving-artifact-state)). Artifacts need Open-WebUI v0.14.1; on an older version the runtime logs a warning and skips them. `owpp import` restores them.
- **Each tool gets a new version in its history.** At its first sync, the runtime records the SHA-256 of each tool's code. Open-WebUI keeps that as a new version. The code does not change ([a tool changed in Open-WebUI](runtime.md#a-tool-changed-in-open-webui)).
- **Stale Data Dashboard 1.4.0 needs Open-WebUI v0.14.1.** It reads canvases, artifacts and archived users.
- **Function Updates 0.2.0 needs Open-WebUI v0.14.1.** It adds an artifact page and Home widget ([Function Updates](../examples/plugins/function_updates/README.md)).
- **Excalidraw is a legacy example.** Open-WebUI v0.14.1 has shared canvases, which do the same work. owpp does not keep this copy current ([examples](examples/index.md)).

## 0.11.2 -> 0.11.3

- **Nothing to migrate.** The protocol does not change.
- **The first deploy reports a change to each function.** `owpp deploy` now records the plugin folder of a clean git checkout in the function's `meta.origin` ([origin](libraries.md#origin)).

## 0.11.0 -> 0.11.1

- **Nothing to migrate.** The protocol does not change.
- **`owpp check` fails for a missing Open-WebUI name.** It looks for each `open_webui` import, and each table method, in Open-WebUI 0.14.0 ([Open-WebUI names](commands/check.md#open-webui-names)). It warns about an old settings key or API path.
- **`owpp migrate` changes the names that Open-WebUI 0.14.0 renamed.** It does this at every protocol version. Run it, and review what it writes ([Open-WebUI renames](commands/migrate.md#open-webui-renames)).

## 0.10 -> 0.11

The protocol stays at 0.10, so there is nothing to migrate.

Caution: before you deploy, disable each sync function that you turned off with its `ENABLE` valve. That valve no longer exists, so the sync runs again.

- **No `ENABLE` valve on a scheduled sync.** The `jobs` library no longer adds it. If your code reads `self.valves.ENABLE` in a sync plugin, delete that check, or define the valve yourself.
- **A deploy does not enable an existing function.** A disabled function stays disabled, also with `global: true`.
- **Some bundles change.** A function whose class has a base gets [the community site line](bundling.md#the-community-site-line). The next deploy updates it.

## 0.9 -> 0.10

- **Protocol 0.10.** `owpp migrate` sets `protocol: "0.10"` and renames the events below in your code. It lists each file that it writes.
- **A function with a new event name needs Open-WebUI 0.14.0 or newer.** The `assets`, `jobs` and `live_reload` libraries listen for the new names. On an older Open-WebUI, their bundle never gets those events. So `owpp deploy` stops for it ([what a deploy does](commands/deploy.md#what-a-deploy-does)). To deploy to an older Open-WebUI, stay on owpp 0.9.
- **Bundles with those libraries change.** The next deploy updates them. A plugin without them is unchanged.
- **Five examples need Open-WebUI 0.14.0.** `litellm_model_sync`, `mcpo_sync`, `page_banners`, `stale_data` and `theme_designer_pro` set `required_open_webui_version: 0.14.0`. Open-WebUI refuses to load them on an older version.
- **Open-WebUI renamed events.** A handler with an old name never fires. The new names are:

    | Old name | New name |
    | --- | --- |
    | `function.enable_started` | `function.enabling` |
    | `function.disable_started` | `function.disabling` |
    | `chat.finished` | `chat.response_completed` |
    | `chat.failed` | `chat.response_failed` |
    | `chat.deleted_all` | `chat.all_deleted` |
    | `channel.message` | `channel.message_posted` |
    | `file.deleted_all` | `file.all_deleted` |
    | `feedback.deleted_all` | `feedback.all_deleted` |
    | `auth.signup` | `auth.signed_up` |
    | `auth.login` | `auth.logged_in` |
    | `auth.logout` | `auth.logged_out` |
    | `calendar.alert` | `calendar.alert_triggered` |
    | `notification.test` | `notification.test_sent` |
    | `notification.manual` | `notification.sent` |
    | `config.terminal_servers.updated` | `config.machines.updated` |

- **`migrate` replaces each old name** in `function.py`, `tool.py` and `shared.py`. It changes a whole string only: in `@on(...)`, in a constant, or in a call that sends the event. It leaves comments and longer texts as they are. It does not change code taken from git (`source:`).
- **Bundling refuses an old name** and suggests the new one. `owpp check` and `owpp deploy` stop until you migrate or rename it ([events](libraries.md#events)).
- **Change your tests.** A test that sends an old name with `owui.emit()` must send the new name. `migrate` does not change the `tests/` folder.
- **A new library, `pubsub`, is opt-in.** Add it to `include:` to tell open pages and streams that something changed ([pubsub](libraries.md#pubsub)). Excalidraw 3.4.0 uses it, and needs no change from you.
- **Theme Designer Pro is a legacy example.** G30 still maintains the original. owpp does not keep this copy current ([examples](examples/index.md)).

## 0.9.1 -> 0.9.2

- **Nothing to migrate.** The protocol does not change.
- **`owpp check` has a new warning.** A tool method or a function hook written as `def` gets a warning, and `--strict` makes it a failure. Write the method as `async def` ([async def](commands/check.md#async-def)).

## 0.8 -> 0.9

- **Nothing to migrate.** The protocol does not change, and no manifest key changes.
- **Every bundle changes**, because two libraries are now always on: `identity` (the bundle's kind and id as `PLUGIN_KIND`, `PLUGIN_ID`, `PLUGIN_FUNCTION_ID` and `PLUGIN_TOOL_ID`) and `managed` (`managed_plan`, the keep/add/replace/remove decision for a collection a plugin owns). The next deploy updates every plugin to add them ([libraries](libraries.md#identity)).
- **`plugin_function_id()` is gone.** It returned the function id by looking the module up at call time. Use the constant `PLUGIN_FUNCTION_ID` instead, which is the same value fixed when the bundle loads. Outside Open-WebUI each identity constant is `None`, so an ownership guard that cannot tell what it owns does nothing.
- **A deploy can keep the instance's newer versions.** `owpp deploy --warn-on-downgrade` (action input `warn-on-downgrade`) writes nothing for a function whose version goes back, warns for it, and deploys the rest, so the run ends normally. `--force` stays the deliberate rollback, and a deploy refuses the two together ([deploying an older version](commands/deploy.md#deploying-an-older-version)).

## 0.7 -> 0.8

- **Nothing to migrate.** The protocol does not change. For most plugins, the bundles that a deploy writes are the same.
- **A header value is deployed as you write it** ([`function:`](plugin-format.md#function)). owpp 0.7 changed some values: `version: 1.0` became `1`, and `True` became `true`. If you wrote such a value by hand, the next deploy updates that function.
- **owpp keeps git sources in your project**, in [`.owpp/`](bundling.md#the-owpp-folder). Add `.owpp/` to your `.gitignore`.
- **The tests run the real Open-WebUI.** `owpp test` runs each plugin on the [test harness](testing/harness.md): Open-WebUI v0.13.5 in the test process, in place of the mock ([why](adr/0004-unit-tests-run-the-real-open-webui.md)). The `owui` fixture keeps its calls.
- **owpp runs on Python 3.12**, the Python of Open-WebUI v0.13.5 ([owpp mirrors Open-WebUI](testing/harness.md#owpp-mirrors-open-webui)). Add `--python 3.12` to `uvx` for the tests. Without it, uv can pick a newer Python. In a repository that installs owpp with uv, run `uv python pin 3.12`. With pip, use Python 3.12. The `test` extra now installs the packages of Open-WebUI's slim image, at Open-WebUI's versions. Your own test dependencies must agree with those versions.
- **The first run downloads Open-WebUI** (about 110 MB) to [`OWPP_CACHE_DIR`](environment-variables.md#owpp_cache_dir). Later runs use the cache. In CI, cache that folder.
- **Some tests need a change**, because Open-WebUI does what the mock did not:
    - The rows in `owui.tools`, `owui.models` and the other tables are copies. A change to a row, or `owui.tool_valves[...] = ...`, does not go into the database. Use `owui.set_tool_valves()`, Open-WebUI's models in `owui.run(...)`, or its API through `owui.client(owui.admin)` ([the rows are copies](testing/harness.md#state-to-set-up-and-assert-on)).
    - Access grants are Open-WebUI's `AccessGrantModel`s. Compare them with `grants(row)` from `owpp.testing`.
    - `owui.load()` switches the function on through Open-WebUI's API, so the function gets `function.enabling` when it loads, as on a deploy.
    - Valves that Open-WebUI refuses raise `OwppError` with `HTTP 400`, not a `ValueError`.
    - `owui.client()` is an `httpx.Client`, not a Starlette `TestClient`.
    - The model is aimock: a test that sets `owui.model_reply` needs Bun, Node or Docker. A model id other than `mock-model` needs `owui.serve_model(id)`. `owui.completions` holds the requests as Open-WebUI sent them, without `metadata` ([the model](testing/harness.md#the-model-aimock)).
    - `owui.load()` runs `owpp deploy` itself: a filter is made global as a deploy makes it, and an update with unchanged code writes nothing (change the code to test an update). Its `valves=` and `content=` arguments are gone. `owui.emit()` no longer sends a function its own `enabling` event: use `owui.enable(id)`.
    - `plugin.call("action")` runs Open-WebUI's `chat_action`: a user can press an action only on a model that offers it (`owui.add_model(id, actions=[...])`), and a page reaches the chat as an `embeds` event. `plugin.call("pipe")` returns the completion that the chat gets (`owui.stream_text()` reads a streamed one). `tool.call()` runs through Open-WebUI's `get_tools`, which checks the user's access.
    - `plugin.inlet()` and `plugin.outlet()` run the filter with Open-WebUI's own code. `__model__` is the model as Open-WebUI lists it, `__user__` has the user's valves in `valves`, and a filter does not get `__app__`, as on an instance. `owui.send(user, text)` runs the whole chat pipeline.
    - `MockOpenWebUI` and `Record` are gone. Outside pytest, use `with Harness() as owui:` from `owpp.testing`.
- **The `open_webui` type stubs are gone.** An editor finds `open_webui` in the cached wheel: `owpp test --editor` gives its folder ([in an editor](testing/harness.md#in-an-editor)).

## 0.6 -> 0.7

- **Protocol 0.7.** `owpp migrate` sets `protocol: "0.7"` and changes nothing else. 0.7 changes no key, so a manifest that stays at 0.5 has the same meaning. `owpp check --strict` only gives a note for it. owpp 0.6 refuses a 0.7 manifest (see the caution in [steps](#steps)).
- **Live tests, if you want them.** [`owpp live`](commands/live.md) runs the `live/` tests of a repository on a throwaway Open-WebUI in Docker. Nothing changes for a repository without a `live/` folder. Tests in the browser need the `live` extra: run `playwright install chromium`, then `uvx --from 'owpp[live]' owpp live` ([live tests in your repository](testing/live.md#live-tests-in-your-repository)).
- **The deploy records `requires:`** in the `meta.requires` of each function, for [`owpp import --instance`](commands/import.md#what-owpp-put-into-it-taken-back-out). The deploy does not update a deployed function only for this key: the function gets it on its next update.
- **The Excalidraw example** (3.1.1) does not send a CORS header from its scene API now. A copy taken from this repository changes only if you `owpp pull` it.

## 0.5 -> 0.6

- **Nothing to migrate.** Manifests stay at `protocol: "0.5"`. 0.6 adds a key and removes none. The bundles that a deploy writes are the same as those of 0.5.0, unless a plugin uses the new key.
- **`tool: templates:`** lists the files of `templates/` that a tool embeds (`[launcher/]`). Without it, a tool that includes templates embeds all of them ([plugin format](plugin-format.md#tool)).
- **From 0.6.1, owpp refuses a plugin that edits `app.routes`** (`app.routes.insert(...)`, `app.routes[:] = ...`, `del app.routes[0]`, ...). Such a plugin added routes that the sign-in guard did not protect. `owpp check` gives the line. Mount those routes with `plugin_mount` ([libraries](libraries.md#routes)).
- **`asset_vars()` values are filled in one pass.** Thus a value that holds the text of another placeholder is served as it is written.
- **Plugin tests:** `owui.emit` also takes the subject itself, for events about users and models. The mock has `decode_token`, and the chat pipeline that a plugin calls to ask a model (`owui.model_reply`, `owui.completions`). A test that patched those stand-ins continues to work. It can use the stand-ins of the mock. (owpp 0.8 replaced the mock with the [test harness](testing/harness.md).)

## 0.4 -> 0.5

- **Each file imports what it uses** ([why](adr/0002-plugin-source-is-python.md)). Before 0.5, the libraries and the names of `shared.py` were already in scope in `function.py`, `tool.py` and `shared.py`. Now each file imports them, with `from owpp.lib import ...` and `from shared import ...`, and the bundler removes those lines ([bundling](bundling.md#imports-between-the-files)).
- **This release has no compatibility period.** owpp refuses a file that uses a name and does not import it. Run `owpp migrate`. Its 0.3 -> 0.5 step does these changes:
    - It writes the imports into each file.
    - It moves the imports that `shared.py` had for `function.py` and `tool.py` into those files.
    - It makes the `from __future__` lines the same in the three files.
    - It sets `protocol: "0.5"`.
- **`migrate` reports each name that it cannot put in place**, and exits with 1. Import those names yourself. Then run `ruff check --fix` (or your formatter) to sort the imports as you want them.
- **Code taken from git stays as it is.** owpp refuses a plugin that pins a 0.3-style commit after its `plugin.yaml` says 0.5. Use `owpp pull` to move it to a commit that the upstream migrated. This repository's examples are migrated from 0.5.0.
- **Renamed:** the runtime's `_plugin_ensure()` is now `plugin_ensure()`. `migrate` renames the calls.
- **Editors:** install owpp as a development dependency (`uv add --dev 'owpp[test]'`), so that an editor finds `owpp.lib` and `open_webui` ([adopting](adopting.md#a-new-repository)).
- **`include: [static]`** now brings in `routes`, which it needs to mount the files.

## 0.3 -> 0.4

- **Nothing to migrate.** Manifests stay at `protocol: "0.3"`. The bundles that a deploy writes are the same as those of 0.3.1, so the first deploy changes nothing on the instance.
- **Plugin tests:** a filter that a test calls through the mock now gets `__model__`. The value is `{"id": "mock-model", ...}`, unless the test gives `model=`. A filter that got `None` for `__model__` before now gets a model.

## 0.2 -> 0.3

- **Manifests:** `source: track:` is now `branch:` or `tag:`, as the repository shows the name. Other tools that follow a git ref use the same keys.
- **`owpp migrate` changes the key.** It asks the repository (`git ls-remote`), changes the key and keeps its value and comment, and sets `protocol: "0.3"`. If it cannot get to the repository, or the name is not a branch or a tag, it tells you and does not change that manifest. Then write `branch:` or `tag:` yourself.
- **A 0.2 manifest with `track:`** continues to work with owpp 0.3 until you migrate it. owpp refuses a 0.3 manifest with `track:`.
- **Renamed:** `owpp sync` is now `owpp pull`, and `owpp deploy --dry-run --sync` is now `--dry-run --latest`. The action's `sync` input is now `latest`. The old names are removed, with no aliases: change your scripts and workflows.

## 0.1 -> 0.2

- **Manifests:** add `protocol: "0.2"`. That is the full step, and `owpp migrate` does it. All else that 0.2 added is optional. owpp reads a manifest with no key as 0.1, so it continues to deploy. But `owpp check` gives a warning, and `owpp check --strict` fails, until the manifest has the key.
- **First deploy:** a function that takes its code from a `source:` is updated one time. The reason is that the deploy now records the upstream commit in the function's meta (`meta.sources`). The deploy keeps its valves and its active and global state.
- **New refusals:** `owpp deploy` refuses to put back an older version than the instance runs, unless you give `--force` (action input `force`). If a dry run gives a warning about this, make sure that you are on the correct branch.

The [changelog](../CHANGELOG.md) has the full list of changes.

## How versions relate

`protocol:` in `plugin.yaml` is a quoted major.minor version that follows owpp's major.minor. A release moves it when it changes the meaning of a manifest key, removes a key, or changes how the code must be written (0.5, 0.10). 0.7 moved it only to match the release. A patch release never moves it, so a patch release never needs a migration. An owpp that is older than the protocol of a manifest refuses it: upgrade owpp first. See [the protocol key](plugin-format.md#protocol).
