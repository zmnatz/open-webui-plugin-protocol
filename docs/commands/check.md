# owpp check

```
owpp check [id ...] [--strict] [--since ref] [--dir FOLDER]
```

`owpp check` bundles each plugin exactly as [`owpp deploy`](deploy.md) does. Then it compiles the function and each tool that the function embeds. It lists each name that the code uses, but that is not defined or imported where Python looks for it. The cause can be a typo, or a library that the plugin does not `include`. A variable of a different function does not count.

The check also looks for each [Open-WebUI name](#open-webui-names) that the code uses, and loads each tool in [Open-WebUI's tool sandbox](#tool-sandbox).

With no ids, the command checks every plugin. It reads the files that a `source:` takes from git, so it checks the real upstream code. For where owpp keeps them, see [the `.owpp/` folder](../bundling.md#the-owpp-folder).

The [GitHub Action](../tooling.md#github-action) runs this check before it deploys the plugins folder. It skips the check with `check: "false"`, and when it deploys a build (`from:`).

```
$ owpp check
ok    excalidraw (99239 chars)
ok    tool excalidraw (31664 chars)
env   EXCALIDRAW_ASSETS_URL (default empty)
ok    mcpo_sync (24227 chars)
warn  mcpo_sync/function.py:40: valve TIMEOUT has no description: the admin UI shows it
env   MCPO_SYNC_MINUTES (default 60)
1 warning(s)
```

## What each line means

The first word of a line gives its kind:

| Line | Meaning |
| --- | --- |
| `ok` | The bundle compiles, and every name in it is defined. |
| `FAIL` | Something is wrong with a bundle, or a change has no new version. |
| `warn` | A problem to correct. It makes the check fail only with `--strict`. |
| `note` | Information for you. It never makes the check fail. |
| `env` | An environment variable that the `jobs:` or `config.yaml` of a plugin reads, with its default. |

The check warns about these:

- A valve with no `description`. The admin UI shows each valve with its description.
- A tool method with no docstring, a parameter with no type hint, or a parameter with no `:param name:` line in the docstring. Open-WebUI builds the tool spec for the model from these. The check ignores injected parameters such as `__user__` and `__metadata__`.
- A tool method or a function hook written as `def`, not `async def` ([async def](#async-def)).
- A name that the plugin defines and that a library in its bundle also defines. The bundle is one module, so the plugin's definition replaces the library's.
- In a plugin with a `shared.py`, a `from __future__` line that is not in all of `shared.py`, `function.py` and `tool.py`. In a bundle, these lines move to the top, so they apply to the other files too.
- A deprecated `{{file:NAME}}` ([bundling](../bundling.md#filename-deprecated)).
- A `CHANGELOG.md` with no entry for the current version of the function ([`CHANGELOG.md`](version.md#changelogmd)).
- A `plugin.yaml` with no `protocol:` key ([upgrading](../upgrading.md)).
- A settings key or an API path that Open-WebUI renamed ([Open-WebUI names](#open-webui-names)).

The warnings about code come from the plugin's own files: `function.py`, `tool.py`, `shared.py`, or a loose `<id>.py`. They give the real file and line. A plugin with a `source:` gets no warnings about code, because upstream code is not yours to correct. It gets a note for a method that is not `async def`.

The check writes a `note` for these:

- A manifest with an older [protocol version](../plugin-format.md#protocol). The note names [`owpp migrate`](migrate.md).
- A place where the plugin serves people who are not signed in: a `public` mount, or `static: {access: public}`.
- A mount whose access the code computes, so the check cannot tell if it is public.
- In a plugin with a `source:`, a tool method or a function hook written as `def` ([async def](#async-def)).
- A tool that cannot load in Open-WebUI's tool sandbox ([tool sandbox](#tool-sandbox)). This applies to every plugin, also to a plugin with a `source:`.
- A string that is the name of a built-in tool that Open-WebUI renamed ([Open-WebUI names](#open-webui-names)).
- A page script that sends `localStorage.token` as `Authorization: Bearer` with no fallback ([browser sessions](#browser-sessions)).

## Open-WebUI names

The check reads each `open_webui` import in each bundle. It looks for the module and the name in the pinned Open-WebUI. If it does not find one, the line is `FAIL`. Open-WebUI cannot load a function with a missing import.

The check also reads these attributes:

- An attribute of a module that the code imports, such as `open_webui.config.TASK_MODEL`.
- A method of an Open-WebUI table, such as `Chats.get_chat_tasks_by_id`.

A table is a class without a base class, or an instance of one. The check does not read the attributes of other classes, because a base class can supply them.

When Open-WebUI renamed the name, the line gives the new name:

```
FAIL  my_filter: `open_webui.tasks.stop_task` is not in Open-WebUI 0.14.3: it is `open_webui.runs.stop_run` now (task_id= -> run_id=): run `owpp migrate`
FAIL  my_filter: `Chats.count_chats_by_folder_id_and_user_id` (`open_webui.models.chats`) is not in Open-WebUI 0.14.3: use `Chats.count_chats_by_folder_ids_and_user_id`, by hand: it takes a list of `folder_ids`
```

[`owpp migrate`](migrate.md#open-webui-renames) changes each name that has a 1:1 replacement. For the other names, the line tells you what to change.

The check ignores these names, because the code can work without them:

- A name that an import in a `try` block imports, when the block catches `ImportError`, `ModuleNotFoundError` or `Exception`. The code has a fallback.
- A name that the `except` block of such a `try` block imports, when the `try` block imports from Open-WebUI. This import is the fallback.
- An attribute in a `try` block that catches `AttributeError` or `Exception`.
- A name that the file binds more than one time, for example an import and a parameter with the same name.
- A name that starts with `_`.

The check does not import Open-WebUI. It uses a list of the names in each module of the pinned Open-WebUI. owpp contains this list, so the check works offline.

The check gives a `warn` for a string that the pinned Open-WebUI does not know:

| String | Now |
| --- | --- |
| A settings key that starts with `task.`, such as `task.model.default` | It starts with `system_model.`, such as `system_model.default`. |
| A path to a System Model route, such as `/api/v1/tasks/title/completions` | It starts with `/api/v1/system_model/`. `/api/v1/tasks/` is now the API of the tasks in project folders. |
| The path `/api/tasks` | The runs API: `/api/v1/runs`, `/api/v1/chats/{id}/runs` and `/api/v1/runs/{run_id}/cancel`. Its responses changed, so change the code by hand. |
| The path `/api/v1/folders/shared` | `/api/v1/folders/` lists your folders and the shared folders. Read `write_access` in place of `permission`. Change the code by hand. |
| The path `/api/v1/utils/code/format` | No route. Open-WebUI no longer formats code. |

A string that is the name of a renamed built-in tool, such as `calculate_timestamp` or `create_tool`, gives a `note`. A plugin that defines a function with that name gets no note.

### Browser sessions

Open-WebUI v0.14.2 keeps a browser session in an HTTP-only cookie. A page has no token in `localStorage`, so a script that sends `localStorage.token` as `Authorization: Bearer` sends an empty header.

The check gives a `note` for a string that does this: a script that builds the header from `localStorage.token`, or from a variable that holds it, with no test for an empty value. A script that sends the header only when it has a token needs no change. It falls back to the cookie.

The [Theme Designer Pro](https://github.com/zmnatz/open-webui-plugin-protocol/tree/main/examples/legacy/theme_designer_pro) example gives this note when you run `owpp check --dir examples/legacy`. It is a legacy example, and owpp does not update it, so the note stays.

To change the code by hand, call Open-WebUI's own address with `credentials: 'same-origin'` and no `Authorization` header. The request carries the session cookie. A site on another origin cannot do this. It needs an API key.

## async def

Open-WebUI requires `async def` for each tool method and each function hook ([open-webui#35240](https://github.com/open-webui/open-webui/pull/35240)). It refuses to load a plugin with a `def` one, with HTTP 400: `Methods must be defined with async def`.

The check looks at these methods, in a class at the top of the module:

| Class | Methods |
| --- | --- |
| `Tools` | Each method whose name does not start with `_` |
| `Pipe`, `Filter`, `Action`, `Event` | `pipe`, `pipes`, `inlet`, `request`, `outlet`, `stream`, `action`, `event` |

Newer Open-WebUI changes most `def` methods to `async def` when it loads the plugin. It does not change a method with a decorator, or a method that the plugin calls as `self.name()`. Open-WebUI builds between the two changes refuse every `def` method. Thus write each of these methods as `async def`.

A `def` method that blocks (a network call, `time.sleep`) blocks Open-WebUI's event loop when it becomes `async def`. Move the blocking call into `await asyncio.to_thread(...)`.

`owpp test` cannot find a problem like this: it loads with a sandbox off and runs the upgrade automatically, so a `def` entry point is rewritten to `async def` before it loads. It is refused only when it cannot be rewritten (decorated, or called as `self.name()`). `owpp check` is the place for this check.

## Tool sandbox

Open-WebUI can run each workspace tool in a sandbox (`ENABLE_TOOL_SANDBOX=true`). The sandbox runs the tool in Monty, which supports less Python than CPython. When Monty cannot load a tool, Open-WebUI fails when you save the tool. Then the deploy fails.

The check loads each bundled tool in Monty, in the way that Open-WebUI does. It uses the version of `pydantic-monty` that Open-WebUI pins. The check reads the bundled tool, which is the code that Open-WebUI saves. The bundled tool includes its [libraries](../bundling.md) and the [runtime](../runtime.md). The check does not load the function, because the sandbox runs only tools.

A tool with [`sandbox: auto`](../plugin-format.md#sandbox-auto) has two bundles. The check loads its stub, which it names `tool <id> (stub)`. It does not load the real tool, because Open-WebUI installs that tool only while the sandbox is off.

When the load fails, the check writes a `note` with the error of Monty:

```
note  tool excalidraw: does not load in the tool sandbox: NotImplementedError: The monty syntax parser does not yet support class inheritance and metaclasses
```

The sandbox is off by default, and the check cannot tell if your Open-WebUI uses it. Thus the problem is a `note`. A `note` never makes the check fail, also with `--strict`.

The note gives the first error only. The error has no line, because the line is in the bundle, not in your file. Correct the error. Then run the check again. These are the causes of an error:

- `requirements:` in the header. The sandbox cannot install packages.
- An `import` of a module that Monty does not have, such as `uuid`, `logging`, `types`, `urllib.parse`, `fastapi`, `aiohttp` or `open_webui`. A submodule such as `collections.abc` does not exist.
- A class with a base class, or a class inside a class. The `Valves` and `UserValves` classes of `Tools` are the exception.
- A method with a decorator, such as `@staticmethod`.
- A `from __future__` import. The sandbox puts its own code before it.
- A default of a valve or of a tool method that is not a literal. A default can be `Field(...)` with literal arguments.
- An assignment to `__doc__`. The sandbox reads each docstring from the source.

An `import` in a `try` block with `except ImportError` is fine. An `import` inside a tool method fails when the tool calls the method, not when Open-WebUI loads the tool. An `import` inside `__init__` fails when Open-WebUI loads the tool. A tool method that is `def` has its own finding ([async def](#async-def)).

## Exit status

The command exits 1 in these cases:

- A bundle fails, or the command cannot bundle a plugin.
- `--since` finds a change without a new version.
- You give `--strict`, and there is a warning.
- An id is not in the plugins folder. The error is `no plugin <id> in <folder>`.

## Options

| Option | Meaning |
| --- | --- |
| `id ...` | The plugins to check. Default: all. |
| `--strict` | Fail on warnings too, for example in CI. |
| `--since ref` | Also fail when a plugin changed since this git ref (for example `origin/main`), but its version did not. See [below](#a-change-needs-a-new-version). |
| `--dir FOLDER` | The plugins folder. Default [`$OWPP_PLUGINS_DIR`](../environment-variables.md#owpp_plugins_dir), else `./plugins`. |

## A change needs a new version

```sh
owpp check --since origin/main
FAIL  viz: changed since origin/main but its version is still 1.0.0 (run `owpp version viz patch`)
FAIL  tool viz: changed since origin/main but its version is still 1.0.0 (run `owpp version viz patch --tool`)
```

The check bundles every plugin as it was at that git ref (with `git archive`) and as it is now. It compares the code of the two bundles as the deploy compares code (see [what a deploy does](deploy.md#what-a-deploy-does)). It does not compare the meta. It fails for each change that has no new version:

- A **tool or skill that has a version** must get a new one when it changes.
- The **plugin** (the function's version) must get a new one in these cases:
    - Its own code changed.
    - A tool or skill was added or removed.
    - A tool or skill without a version changed.
    - The commit of its `source:` moved. [`owpp pull`](pull.md) gives the new version for you.

A plugin that did not exist at that ref needs nothing.

The owpp that runs the check builds the two bundles. So the check does not find a change that comes from an upgrade of owpp ([upgrading](../upgrading.md#steps)).

The upstream sets the version of code that a plugin takes verbatim from a `source:`. In a plugin with a `source:`, these parts are verbatim:

- The function or the tool, when its section has `file:`.
- A skill, when its [`skills:`](../plugin-format.md#skills) entry has `file:` or `dir:`.
- Every part of a [whole plugin from git](../plugin-format.md#a-whole-plugin-from-git).

The check treats the parts as follows:

- A change to a verbatim tool or skill counts as a change of the plugin.
- If the function is verbatim, the plugin needs no new version.
- All other tools and skills follow the rules above.

The check needs the `git` CLI. To use it in CI:

1. Check out the repository with `fetch-depth: 0`.
2. Pass the base branch, for example `since: origin/${{ github.base_ref }}` on a pull request.

To give a plugin its new version, use [`owpp version`](version.md).

## Examples

```sh
owpp check                          # every plugin
owpp check my_plugin --strict       # one, failing on warnings
owpp check --strict --since origin/main
```

## Related

- [`owpp version`](version.md): give a changed plugin a new version.
- [`owpp test`](test.md): run the unit tests of the plugins.
- [`owpp bundle`](bundle.md): read the bundle that the check compiled.
- [Authoring a plugin](../authoring.md): what makes a plugin pass.
