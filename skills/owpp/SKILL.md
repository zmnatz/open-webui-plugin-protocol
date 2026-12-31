---
name: owpp
description: Open-WebUI plugins kept in git with owpp, the Open-WebUI plugin protocol CLI. Use when creating, changing, testing, versioning or deploying an Open-WebUI function, tool or skill; when a repository has plugin folders with a plugin.yaml; when moving a plugin taken from another git repository to a newer commit; or when the user mentions owpp.
---

# Open-WebUI plugins with owpp

A **plugin** is a folder, `plugins/<id>/`, with a `plugin.yaml`: a function (the parent) and, optionally, a tool, skills, artifacts, prompts and workspace models that the function installs when it is enabled and removes when it is disabled. `owpp` bundles the folder into the single file Open-WebUI stores, tests it against the real Open-WebUI in the test process, and deploys it.

Run it as `uvx owpp <command>` (in scripts and CI, pinned: `uvx owpp@0.13.5`). `uvx owpp <command> --help` is the reference for every flag, and each command has a page at https://zmnatz.github.io/open-webui-plugin-protocol/commands/<command>/. The full documentation is at https://zmnatz.github.io/open-webui-plugin-protocol/, and its whole text, for reading in one go, at https://zmnatz.github.io/open-webui-plugin-protocol/llms-full.txt.

Every command takes `--dir`: the plugins folder, default [`$OWPP_PLUGINS_DIR`](https://zmnatz.github.io/open-webui-plugin-protocol/environment-variables/#owpp_plugins_dir), else `./plugins`.

## Pick the branch

| The task | Go to |
| --- | --- |
| A new plugin | [Create](#create) |
| Change a plugin that exists | [Change](#change) |
| See an unreleased change work on a running Open-WebUI | [Try a change live](#try-a-change-live) |
| A plugin that takes its code from another git repository, or moving it to a newer commit | [From git](#from-git) |
| Write or fix a plugin's tests | [references/testing.md](references/testing.md) |
| Tests on a real Open-WebUI (Docker, with aimock as its models): over its API or in the browser | `uvx --from 'owpp[live]' owpp live` runs `live/` (https://zmnatz.github.io/open-webui-plugin-protocol/testing/live/#live-tests-in-your-repository) |
| Put plugins on an Open-WebUI instance | [Deploy](#deploy) |
| A function or plugin that already exists (pasted into Open-WebUI, a `.py` file, someone else's repository) | `uvx owpp import --instance <id>`, `uvx owpp import <file>` or `uvx owpp import <git URL>` writes its folder (https://zmnatz.github.io/open-webui-plugin-protocol/commands/import/); its tests: the `test-existing-plugin` skill (`npx skills add zmnatz/open-webui-plugin-protocol@test-existing-plugin`) |

## Create

1. **Pick the type.** It decides the function's one class:
   - **filter**: changes chat requests or replies (`inlet`, `request`, `stream`, `outlet`);
   - **action**: a button under a message;
   - **pipe**: appears as a model;
   - **event**: reacts to Open-WebUI itself (startup, saved settings), runs on a schedule, or serves its own pages;
   - **installer**: no code of its own, only a tool and/or skills, which the generated function installs.
   - Code from another repository: [from git](#from-git).
2. **Describe it in a spec and create it**: write the spec ([references/spec.md](references/spec.md)) to a file, then `uvx owpp create --spec <file>`. It writes the folder, with stubs, tests, a README and a CHANGELOG, and runs `owpp check --strict` on it. (`owpp create` with no `--spec` is a wizard for a person at a terminal: it waits for typed answers.)
3. **Fill in the stubs**: the work goes in `function.py`, `tool.py`, `skills/<name>/SKILL.md` and the pages, following [the rules](#the-rules-owpp-and-open-webui-hold-the-code-to). Test every behaviour, in the plugin's `tests/`: [references/testing.md](references/testing.md).

**Prompts and workspace models** are added by hand; `create` does not write them:

- `prompts/<command>.md`: a prompt. Optional front matter: `name`, `tags`, `access: public`.
- `models: {<id>: {...}}` in `plugin.yaml`, with the system prompt in `models/<id>.md`. Never name a base model: use `base: {prefer: ["claude-sonnet-*"], needs: [vision]}`, and the instance picks. `uses: [self, other_plugin]` gives the model those plugins' tools, skills, filters and actions. `knowledge: ["<name or id>", "${KB_DOCS}"]` refers to knowledge bases that exist; of several with one name, the public one wins. All keys: https://zmnatz.github.io/open-webui-plugin-protocol/plugin-format/#models

Done when `uvx owpp check <id> --strict` reports no `FAIL` and no `warn`, and `uvx --python 3.12 --from 'owpp[test]' owpp test <id>` passes.

## Change

1. Make the change, test first ([references/testing.md](references/testing.md)).
2. **Give it a new version**: `uvx owpp version <id> patch|minor|major -m "<what changed, for the people who use it>"`. Its tool's version: `--tool`; a skill's: `--skill <name>`. `uvx owpp version` lists them all.

Done when `owpp check <id> --strict` and `owpp test <id>` pass, and `uvx owpp check --since origin/main` (or the branch the change will merge into) reports no `FAIL`: it fails on anything that changed without a new version, and says which `owpp version` command to run.

## Try a change live

The shortest way from an edit to a running Open-WebUI. It needs no commit, CI run, release or new pin.

1. **Choose the instance, never production** (the one people use). Default to a throwaway: `uvx --from 'owpp[live]' owpp live --up` (needs Docker) deploys the plugins and prints the address, the accounts and the two `OPEN_WEBUI_*` variables for `owpp deploy`. If a stack already runs, `owpp live` reuses it: ask first, it may be someone else's. Deploy to any other instance only when the user names it as a test instance.
2. **Check `OPEN_WEBUI_URL`** before every session of deploys: the shell may hold a real instance's, and the report does not name the instance. Set the variables on the command itself.
3. **Loop**: edit, `uvx owpp check <id>`, `uvx owpp deploy --only <id> --dry-run`, then the same without `--dry-run`, reload the page, look. Keep the version as it is: the report's `code changed, still 1.2.0` is right here, and a new version makes the way back need `--force`. `--only` prunes nothing, but it bundles the whole folder, so an error in another plugin stops it.
4. **Go back**: `uvx --from 'owpp[live]' owpp live --down` for the throwaway. On the user's test instance, deploy the released code from a second checkout: `git worktree add --detach ../released <tag or branch>`, then `uvx owpp@<the version that deploys it> deploy --dir ../released/plugins --only <id>`, dry run first. `--force` only if the dry run says the release is `OLDER than the live version`. A plugin with no release: delete its function in Admin Panel > Functions. Valves changed by hand and data the plugin wrote stay.

**Plugins pinned in another repository**: the pin does not change, and that repository's next deploy puts the pinned code back, which is also the way back (its deploy workflow, or `owpp deploy --only <id>` from its checkout). Use its marker (`OWPP_MANAGED_BY`), so its next full deploy removes a plugin it does not pin. A newer version on the instance than the pin stops that repository's whole deploy. Its local settings (`function.valves`, `global`, `tool:`, `models`, `config.yaml`) are not in your checkout: deploy a copy of the plugin that has them, or the instance's valves can be overwritten.

Done when the change was seen working, the instance is back on the released version (or the user wants to keep the change there), and the plugin then goes through [Change](#change), step 2.

## From git

A plugin may take its function, tool or skills from another repository, pinned to a full 40-character commit SHA in `plugin.yaml`'s `source:` (with the files named by `file:` and `dir:` entries). That code runs with admin rights in Open-WebUI, so the commit only ever moves in a reviewed change.

- **To add one**, `uvx owpp import <URL of the folder or file>` finds the function, tool and skills there and pins them. To choose the parts yourself, write a spec with a `source:` ([references/spec.md](references/spec.md#from-git)). Resolve a branch or tag to its SHA first: `git ls-remote <url> <branch>`; put the branch in `branch:` (or the tag in `tag:`).
- **To take a whole owpp plugin** (a folder with a `plugin.yaml`, such as this repository's examples), write `plugin.yaml` by hand with `source: {git, path, plugin: true}` and no `ref:`, then run `uvx owpp pull <id>` to pin it. The local manifest may only set `function: {valves, global}`, `tool: {id, access, valves}`, and any setting in `models: {<id>: {...}}` for a model the upstream has (`base`, `params` and `capabilities` merge key by key, the rest replaces). A local `models/<id>.md` replaces that model's system prompt. The instance's own knowledge bases go there, not in the upstream plugin. Skills are the upstream's.
- **To move it to the latest commit**: `uvx owpp pull <id>`. It rewrites `ref:`, bumps the plugin's version and adds a changelog entry, and lists the upstream files that changed, with a compare link. Show the user that list and link: they review the upstream diff before the change is committed. `uvx owpp deploy --dry-run --latest` shows what the upgrade would change on the instance first, writing nothing.

Done when the user has seen the files that changed, and `owpp check <id> --strict` passes.

## Deploy

1. **Credentials** come from the environment: [`OPEN_WEBUI_URL`](https://zmnatz.github.io/open-webui-plugin-protocol/environment-variables/#open_webui_url), then one of [`OPEN_WEBUI_API_KEY`](https://zmnatz.github.io/open-webui-plugin-protocol/environment-variables/#open_webui_api_key); [`OPEN_WEBUI_USERNAME`](https://zmnatz.github.io/open-webui-plugin-protocol/environment-variables/#open_webui_username) and [`OPEN_WEBUI_PASSWORD`](https://zmnatz.github.io/open-webui-plugin-protocol/environment-variables/#open_webui_password); [`OPEN_WEBUI_OIDC_TOKEN`](https://zmnatz.github.io/open-webui-plugin-protocol/environment-variables/#open_webui_oidc_token); or none, where the instance signs in without them. Every variable owpp reads: https://zmnatz.github.io/open-webui-plugin-protocol/environment-variables/ The account must be an admin. Leave them in the environment: ask the user to set them, and keep them out of files, commands and messages.
2. **Dry run**: `uvx owpp deploy --dry-run` (add `--only <id>` for one plugin). Read the report to the user: what is created or updated, each version change, and every warning.
3. **Deploy** only once the user says to: `uvx owpp deploy` (with the same `--only`).
   - A **downgrade warning** (the instance runs a newer version than the repository) means the wrong branch, most of the time: stop and ask. `--force` is for a rollback the user asks for by name. `--warn-on-downgrade` keeps the instance's newer versions and deploys the rest: use it only when the user says one plugin is older on purpose.
   - `--latest` goes with `--dry-run` only: the latest upstream commits reach an instance through `owpp pull` and a reviewed commit.

Done when the deploy's report lists every plugin as the user expected, and the README's `## Test` steps are handed to the user for the checks on the live instance.

## The rules owpp and Open-WebUI hold the code to

- **One function class** at the top level of `function.py`: `Filter`, `Action`, `Event` or `Pipe`. The header (`title`, `version`, `description`, ...) lives under `function:` in `plugin.yaml`, one line per value, never in a docstring of `function.py`.
- **Ids** are `[a-z_][a-z0-9_]*`: the folder name is the function id, so no hyphens.
- **Every file imports what it uses**, as ordinary Python. Library names come from `from owpp.lib import plugin_mount, PluginAdmin, on, ...`, and a `tool.py` or `function.py` takes the plugin's own shared code with `from shared import NAME`. The bundler removes those two kinds of import, so write them only at the top level and without `as`; `function.py` and `tool.py` never import each other. A large plugin splits its code into `shared/` (in place of `shared.py`; `from shared.board import NAME`) and `events/` (one class of `@on` handlers in each file, which `function.py` imports and names as bases: `class Event(Cards, Comments)`). A file that nothing imports is not in the bundle, files cannot import each other in a circle, and two files cannot use one name for two things. A library name also needs its library in the bundle: `include: [routes, jobs, events, chat_data]` in `plugin.yaml`, while `static/`, `templates/`, `assets/` and `config.yaml` bring theirs in by being there. The bundler says which one is missing. Library reference: https://zmnatz.github.io/open-webui-plugin-protocol/libraries/
- **Open-WebUI's own modules** (`open_webui.*`) are imported inside the function that uses them, so `plugin_source()` can import the plugin's files without Open-WebUI.
- **Valves** are `UPPER_SNAKE`, each a `Field(default=..., description="...")`. A valve's description is what the admin sees.
- **Tool methods** are what the model sees: a type hint on every parameter, a docstring that says when to call it, and one `:param name:` line per parameter. Helpers start with `_`.
- **A tool for Open-WebUI's tool sandbox** (`ENABLE_TOOL_SANDBOX=true`, which runs tools in Monty) sets `tool: {sandbox: true}` in `plugin.yaml`. `tool.py` stays the real tool: it may import `shared` and `owpp.lib` and use `tool.include`. owpp installs a stub of it (same methods, parameters, docstrings and valves; each method answers that its call is recorded), and the function makes the calls with the real `tool.py` (the `tool_calls` library). The function must be a Filter that is `class Filter(PluginToolCalls)`, or that calls `plugin_tool_calls(body, ...)` in its `request` hook and `plugin_tool_results(body, ...)` in its outlet; without `function.py`, the generated one does it. Annotations, defaults and valves in `tool.py` may use only builtins and names imported from `typing` or `pydantic`, because the stub keeps nothing else. Tools that return HTML (`HTMLResponse`) do not work this way. Test the calls with `owpp.testing.Talk`.
- **Routes** are mounted with `plugin_mount(app, router, prefix)` only; it puts the sign-in guard on them. A route that needs more than a signed-in user is marked on its handler (`user: PluginAdmin`, `chat_id: WritableChat`). Public (`access="public"`) is per mount, and only for what must serve people who are not signed in.
- **Event handlers** use `@on("event.name", own=True)` on a `class Event(PluginEvents)`.
- **HTML lives in files**: `static/` for files served as they are, `templates/` for pages the function fills in (`plugin_template_text("page.html")`).
- **Tests** live in the plugin's `tests/` and use the `owui` and `plugin` fixtures. Each test's docstring says what it checks, then `By hand:` the steps to see the same on a live Open-WebUI ([references/testing.md](references/testing.md)).
- **Code that is not the plugin's own** is used as it is: the libraries owpp inserts (vendored, byte for byte) and code taken from git at a pinned commit (`source:`). Changes go in the plugin's own files.
