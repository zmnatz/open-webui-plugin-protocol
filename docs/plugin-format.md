# Plugin format

## Folder

```
plugins/<id>/
  plugin.yaml      required
  function.py      the function (omit it for a plugin that is only a tool and skills)
  tool.py          the tool
  shared.py        code that both use: each does `from shared import NAME`
  shared/          in place of shared.py, when it gets large: see "Code in folders" in Bundling
  events/          the function's event handlers, in files of their own
  skills/<id>/     SKILL.md plus any supporting files, installed as a whole folder
  artifacts/<id>/  a page and files installed as an Open-WebUI artifact; index.html is required
  prompts/<command>.md   a prompt, which a user starts with /<command>
  models/<id>.md   the instructions of a workspace model in `models:`
  static/          files served as they are; index.html is the plugin's page
  templates/       files that the plugin renders itself; embedded, never served
  assets/          loader.js and custom.css: this plugin's fragments of the shared /static files
  config.yaml      structured settings that ship with the plugin; read with plugin_config()
  README.md        required in practice: see "Documentation" in the authoring guide
```

A plugin can also be a single file, `<id>.py`: a function with no tool, skills or artifacts.

The **function id** is the name of the folder, or the name of the file without `.py`. owpp makes it lowercase. The id must match Open-WebUI's rule, `[a-z_][a-z0-9_]*`, and `owpp deploy` refuses any other id. Hyphens are not allowed: use the name `my_plugin`, not `my-plugin`.

## `plugin.yaml`

A tool, skills, artifacts, prompts or models need a `function:` section, because the function is their parent. All other sections are optional. The current protocol version is `0.10`.

At the top level of `plugin.yaml`, owpp accepts only the keys that this page describes. Any other key is an error, so a typing mistake cannot hide a setting. If the key is close to a known one, the error suggests it. owpp ignores keys that start with `x-`.

### `protocol:`

```yaml
protocol: "0.10"   # the version of the plugin format this manifest was written for
```

The value is a quoted major.minor string that follows owpp's major.minor version. A release moves the protocol version when it does one of these:

- changes what a manifest key means;
- removes a key;
- changes how you must write the plugin's code (0.5: every file imports what it uses; 0.10: some events have new names).

owpp 0.7 also moved it, to match the release. 0.7 changes no key, so a 0.5 manifest means the same in 0.7. There is no 0.4 or 0.6: those releases did not change the version. 0.8 and 0.9 did not change it either.

`owpp init`, `owpp create` and the examples in this repository use `protocol: "0.10"`. It is only a manifest key: unlike the keys of `function:`, owpp does not copy it into the deployed header.

- **Write the quotes.** owpp refuses an unquoted `0.5`, which is a YAML number. It also refuses a patch version such as `"0.5.0"`.
- owpp refuses a version that is **newer** than its own, because the keys can mean something else. Upgrade owpp first.
- owpp accepts an **older** version. `owpp check` prints a note that points to the migration.
- A manifest with **no key** is a 0.1 plugin, from before the key existed. `owpp check` warns about it, and `owpp check --strict` fails.

[`owpp migrate`](commands/migrate.md) brings old plugins up to 0.10, one version step at a time ([upgrading owpp](upgrading.md)):

| Step | What it does |
| --- | --- |
| 0.1 -> 0.2 | Adds the `protocol:` line. |
| 0.2 -> 0.3 | Changes `source: track:` into `branch:` or `tag:`. |
| 0.3 -> 0.5 | Adds the imports that each file now needs. |
| 0.5 -> 0.7 | Changes only the version. |
| 0.7 -> 0.10 | Renames the events that Open-WebUI renamed ([upgrading](upgrading.md#09-010)). |

### `function:`

owpp writes the keys of `function:` into the docstring header, which Open-WebUI reads as the function's manifest. It writes one `key: value` line for each key, in the order that you give. It does not write `valves` into the header.

| Key | Meaning |
| --- | --- |
| `title`, `author`, `author_url`, `funding_url`, `version`, `license`, `description`, `required_open_webui_version`, ... | owpp writes them into the header unchanged. Each value must fit on one line. |
| `global` | Controls whether the function is global (see below). |
| `valves` | `{name: value}`. Each deploy sets these valves. All other valves keep their values. |
| `file` | With `source:`, owpp takes the function from the git repository unchanged, header included. The only other keys allowed are then `global` and `valves`. |

`global` applies to filters and actions only. owpp refuses `global: true` on an event or a pipe.

| `global` | What a deploy does |
| --- | --- |
| `true` | Makes the function global, on every run. A disabled function stays disabled. |
| `false` | Never makes it global, and removes it from global on every run. Use this for a filter that each user switches on (a toggle). |
| not set | Makes a new filter global once, on its first deploy, because a filter that is not attached to a model does nothing. |

Open-WebUI reads the header line by line and splits each line at the first colon. The header is not YAML. Open-WebUI stores a block value such as `description: >` as `>`, and the lines below it are lost. owpp refuses such a header. In a header, `author: @someone` is valid. In `plugin.yaml`, which is YAML, put that value in quotes.

owpp reads each header value as you write it, so `version: 1.10` stays `1.10`. This applies to `function:`, except `global`, and to `tool:`, except `sandbox`. It also applies to `name`, `description` and `version` in a SKILL.md. An older owpp can read such a value as a number, so put quotes around it.

### Function type

A function has one type. owpp finds it as Open-WebUI does, from the class at the top level of the code: `class Pipe`, `class Filter`, `class Action` or `class Event`. If the code defines none of them, or more than one, that is an error. `owpp list` and the deploy report show the type. The type controls whether `global` applies:

| Type | Runs | `global` | Typical use |
| --- | --- | --- | --- |
| **filter** | On every chat completion (`inlet`/`outlet`/`stream`), for its attached models, or for all models when global. It can be a user toggle (`self.toggle = True`). | yes | Change the request or reply, add artifacts, attach files |
| **action** | A button under a message | yes | User-triggered operations |
| **event** | On Open-WebUI lifecycle events (`system.startup.completed`, `function.enabling`, `function.valves_updated`, ...), not tied to a chat | **no** | Sync jobs, schedulers, routes, dashboards |
| **pipe** | Appears as a model | no | Custom model backends |

### `tool:`

| Key | Meaning |
| --- | --- |
| `id` | The tool id. Default: the plugin id. |
| `title`, `description`, and other header keys | The header of the tool bundle. Its code is `tool.py`. |
| `file` | With `source:`, owpp takes the tool from the git repository unchanged. |
| `from: function` | Installs the function's own bundle as the tool: one module is both. |
| `access` | `public` lets every signed-in user use the tool. Without it, only admins can. See [public tools and skills](runtime.md#public-tools-and-skills). |
| `valves` | `{name: value}`, set on the tool. See [valves on the parent](runtime.md#valves-on-the-parent). |
| `include` | Libraries for the tool bundle. The function's `include:` does not apply to the tool. |
| `templates` | The files of `templates/` that the tool embeds. It needs `include: [templates]`. Each entry is a path, or a folder with a final `/` (`[launcher/]`). Without this key, the tool embeds every template. owpp refuses an entry that matches no file. |
| `sandbox` | `true` installs a stub of `tool.py` that loads in Open-WebUI's tool sandbox, and the function makes the tool's calls. `auto` installs the stub only while the sandbox is on, and the real tool while it is off. See [tools in the tool sandbox](#tools-in-the-tool-sandbox). |

#### Tools in the tool sandbox

A usual owpp tool bundle does not load in Open-WebUI's [tool sandbox](commands/check.md#tool-sandbox). The sandbox cannot run shared.py, owpp's libraries or the plugin runtime. A tool in the sandbox also cannot reach the server, such as the database.

With `sandbox: true`, `tool.py` is the real tool, as in any plugin. It can import `shared` and `owpp.lib`, and use `tool.include`. owpp then bundles two things:

- **The stub tool.** This is the tool that Open-WebUI installs. owpp writes it from `tool.py`. It has the same methods, parameters, docstrings and valves. Each method only returns `{"owpp_call": "recorded", "tool": "<tool id>", "note": ...}`. The stub loads in the sandbox, and also without it.
- **The real tool.** owpp bundles `tool.py` as any tool, without the runtime, and puts it in the function. The [`tool_calls`](libraries.md#tool_calls) library runs its methods in the server process.

The function must be a Filter that makes the calls. Use one of these:

- `class Filter(PluginToolCalls)`, which gives the Filter a `request` hook and an outlet.
- `plugin_tool_calls()` in your own `request` hook, and `plugin_tool_results()` in your own outlet.

Without `function.py`, the generated function makes the calls. Make the function global, or turn it on for each model that uses the tool.

The stub keeps from `tool.py` only:

- the imports of `typing` and `pydantic`;
- the methods of `Tools` whose names do not start with `_`, as `async def`;
- the `Valves` and `UserValves` classes, and an `__init__` that sets `self.valves`.

A method's arguments that start with `__`, such as `__user__`, are not in the stub. Open-WebUI fills them in.

owpp refuses these:

- an annotation, default or valve that uses a name the stub does not have (a name from `shared.py`, for example);
- a `function.py` that is not a Filter, or that does not make the calls;
- `sandbox: true` or `sandbox: auto` together with `from: function`.

For what a tool without the runtime does not do, see [when it syncs](runtime.md#when-it-syncs). The stub must also obey the sandbox's own rules. `owpp check` writes a note for a stub that breaks them. The [Excalidraw example](examples/excalidraw.md) uses `sandbox: auto`.

#### `sandbox: auto`

With `sandbox: auto`, the runtime installs the tool that fits the instance. It asks Open-WebUI whether the tool sandbox is on each time it syncs:

- **The sandbox is off.** The runtime installs the real tool, bundled as any tool is, with the runtime. Its methods run in the server process and return their real results. A call from a `run_program` program (Programmatic Tool Calling) also gets a real result.
- **The sandbox is on.** The runtime installs the stub, as `sandbox: true` does. The function makes the calls.

A change of the setting reaches the tool at the next sync. A function that calls `plugin_ensure()` in its `inlet` syncs at the next chat message, at most once in 10 seconds ([when it syncs](runtime.md#when-it-syncs)). The function must make the calls, as with `sandbox: true`. While the sandbox is on, the [limits of `tool_calls`](libraries.md#the-record-of-calls) apply.

### `skills:`

```yaml
skills:
  my-skill:
    file: SKILL.md           # or:  dir: skills/my-skill   (the whole folder)
    access: public
```

owpp includes each local skill, a folder `skills/<id>/`, without an entry here. A local skill sets its access in the front matter of its SKILL.md (`access: public`), as `owpp create` writes it.

Use `skills:` for other skills, such as those from a `source:`. Each one is a `file:` (a SKILL.md) or a `dir:` (a whole folder). A skill's `access` works like [a tool's](runtime.md#public-tools-and-skills). If both the entry and the front matter give `access`, the entry wins.

### `artifacts:`

```yaml
artifacts:
  updates:                  # the folder name in artifacts/<id>/
    title: Function Updates  # default: the <title> of index.html, then the id
    access: public           # default: private (admins only)
    tools: [builtin.search_tasks]  # default: none. The tools that the page can call
```

An `artifacts/<id>/` folder is a saved Open-WebUI artifact. It needs a UTF-8 `index.html`. Other files in the folder go with it, such as `widget.html` for a Home widget. The runtime [installs it](runtime.md#artifacts). The `artifacts:` key is optional; it sets the title, the access and the tools of an artifact.

An artifact reads files in its folder, the state that the function saves in it, and the answers of its [`tools`](runtime.md#tools-of-an-artifact). To save state, call `plugin_artifact_state(id, changes)` from the function; the page reads it with `openwebui.get(key)` or `openwebui.watch(key, callback)` ([saving artifact state](runtime.md#saving-artifact-state)).

Artifacts need Open-WebUI v0.14.1 or newer. On an older version the runtime logs a warning and does not install them. See [artifacts in the runtime](runtime.md#artifacts).

### Prompts: the `prompts/` folder

Each `prompts/<command>.md` file is an Open-WebUI prompt. The name of the file is the command. It can have `a-z`, `0-9`, `_` and `-`. The text of the file is the prompt, with Open-WebUI's variables such as `{{CLIPBOARD}}`. Prompts have no key in `plugin.yaml`. The front matter is optional:

```markdown
---
name: Review a diagram   # default: the command
tags: [diagrams]
access: public           # default: private (admins only)
---

Review this diagram: {{CLIPBOARD}}
```

The runtime [installs it](runtime.md#prompts).

### `models:`

```yaml
models:
  diagram-helper:                 # the model id in Open-WebUI
    name: Diagram Helper          # default: the id
    description: Draws diagrams with you
    access: public                # default: private (admins only)
    base:
      prefer: ["claude-sonnet-*", "gpt-*"]
      needs: [vision]
    uses:
      - self
      - excalidraw
      - plugin: web_research
        tools: [search]
        required: true
    knowledge: [Product docs, "${KB_DOCS}"]
    params: {temperature: 0.2}
    capabilities: {web_search: false}
    tags: [diagrams]
    suggestions: [Draw our login flow]
```

Each entry is a workspace model. All its keys are optional. Its system prompt is the file `models/<id>.md`.

| Key | Meaning |
| --- | --- |
| `base` | What the model prefers and needs of its base model (below). |
| `uses` | The plugins whose items the model has (below). Default: `[self]`. |
| `knowledge` | The names or IDs of knowledge bases (below). |
| `params` | Open-WebUI's model parameters, such as `temperature`. The system prompt is not one of them. |
| `capabilities` | `{name: true or false}`, by Open-WebUI's names. |
| `suggestions` | The prompt suggestions of a new chat. |

#### `base:`

A plugin cannot name its base model, because its author does not know the models of each instance. owpp refuses `base_model_id:`. [The runtime picks a base](runtime.md#the-base-model) from these keys:

| Key | Meaning |
| --- | --- |
| `prefer` | Patterns for model ids, the best one first. `*` matches any text, and case does not count. A pattern also matches the part after a provider's prefix: `claude-*` matches `openrouter.anthropic/claude-sonnet-5`. |
| `needs` | Capabilities that the base must have, such as `vision`. Open-WebUI takes a capability that nobody set as present. Thus this key rules out only a model where it is set to off. |
| `required` | `true`: if no pattern matches, wait for an admin to choose. Default: use the instance's default model. |

#### `uses:`

Each entry is a plugin id, or `self` for this plugin. The model gets the plugin's tools and skills. It also gets the plugin's function, if that is a filter or an action that is not global. To take only some items, write a map:

| Key | Meaning |
| --- | --- |
| `plugin` | The plugin id. |
| `tools`, `skills` | The ids to take. |
| `function` | `true` takes the filter or action. |
| `required` | `true`: the model needs this plugin. Default: the model works without it. |

A map with `tools`, `skills` or `function` takes only what it names. An entry never installs the other plugin or switches it on. `uses: []` gives the model nothing. [The runtime keeps the references current](runtime.md#what-a-model-uses).

`owpp check` gives a note when a public model uses a tool or skill that is not public. `owpp deploy` warns when a required plugin is not on the instance.

#### `knowledge:`

Each entry is the name or the ID of a knowledge base that is already in Open-WebUI. A name must match exactly. owpp does not create knowledge bases or load files into them. [oikb](https://github.com/open-webui/oikb) does that.

An ID is different on each instance, so a name is usually the better choice. Names are not unique in Open-WebUI. The runtime finds the knowledge base in this order:

1. The one with this ID.
2. The public one with this name.
3. The private one with this name that an admin owns.

If a step finds more than one, the runtime adds none of them. It logs a warning with their IDs. A private knowledge base of a user who is not an admin is never found by name, because each user of the model could then read from it.

**Caution:** If users can make public knowledge bases on your instance, one of them can use your name. Use the ID there.

An entry can also be `${NAME}` or `${NAME:-default}`, which the plugin reads from the environment of the Open-WebUI container. An oikb config accepts the same form in `kb-id: ${KB_DOCS_ID}`. Give both containers the same variable, and set the ID in one place. `kb-id` takes only an ID. An admin can add more knowledge bases with a [valve](runtime.md#valves-on-the-parent).

#### When to make a model

Make a model for a job that needs its own instructions, knowledge or limits. Users choose it for that job. If the instructions help in each chat, use a [skill](#skills) or a tool. Then users keep the model that they have.

#### A complete example

This example is a support assistant. It answers from a team's own documents. It is not one of owpp's example plugins, so change the names and the text for your use. The plugin has three files:

```text
plugins/support_assistant/
  plugin.yaml
  models/support-assistant.md
  prompts/support-reply.md
```

`plugin.yaml` describes the model:

```yaml
protocol: "0.10"
function:
  title: Support Assistant
  author: you
  version: 0.1.0
  description: A model that answers support questions from our documents.
models:
  support-assistant:
    name: Support Assistant
    description: Answers from our help pages, and says when they have no answer.
    access: public
    base:
      prefer: ["claude-haiku-*", "gemini-*-flash", "gpt-*-mini"]
    knowledge: [Support docs]
    params: {temperature: 0.2}
    capabilities: {web_search: false}
    suggestions:
      - How do I reset my password?
      - What does the Team plan include?
```

`models/support-assistant.md` is the system prompt:

```markdown
You answer support questions from the attached documents only.

- Name the page that each answer comes from.
- If the documents have no answer, say so. Do not guess.
```

`prompts/support-reply.md` is a prompt that users start with `/support-reply`:

```markdown
---
name: Write a support reply
access: public
---

Write a short, friendly reply to this message: {{message | textarea:required}}
```

To install it:

1. Make a knowledge base with the name `Support docs` in Open-WebUI.
2. Run `owpp check support_assistant --strict`.
3. Run `owpp deploy --only support_assistant`.
4. Choose **Support Assistant** in a new chat. The suggestions are below the message box.

If the report of the deploy says that the model is not installed, [choose a base model](runtime.md#the-base-model).

### `source:`

```yaml
source:
  git: https://github.com/owner/repo.git   # https, ssh, or user@host:path
  ref: 917c88f3029c0c6500139ba7b7b061f358d8aaea   # full 40-character commit SHA
  path: subfolder                           # "" for the repo root
  branch: main                              # optional: what `owpp pull` follows (or tag:, or follow: false)
```

With `source:`, owpp reads `function: {file}`, `tool: {file}` and `skills: {<id>: {file|dir}}` from that repository at that commit. For the allowed URLs and the limits, see [bundling: git sources](bundling.md#git-sources). For where owpp keeps the files, see [the `.owpp/` folder](bundling.md#the-owpp-folder).

You can write the manifest without `ref`. [`owpp pull`](commands/pull.md) then looks up the latest commit and adds the line. Until then, `owpp check` and `owpp deploy` refuse the plugin.

#### What `owpp pull` follows

`branch`, `tag` and `follow` tell [`owpp pull`](commands/pull.md) what to move `ref` to. Give one of them, or none:

| Key | `owpp pull` moves `ref` to |
|---|---|
| `branch: main` | The latest commit of that branch. |
| `tag: v1` | The commit of that tag. |
| `follow: false` | No other commit. The pin stays at `ref`. |
| None of them | The latest commit of the default branch of the repository. |

A branch or tag name must be a name that git allows. It can never be a git option.

owpp reads a branch or tag name as you write it, so `tag: 1.10` is the tag `1.10`. An older owpp, and other YAML tools, can read such a name as a number. Thus put quotes around it: `tag: "1.10"`. A bare `null`, or no value, names nothing.

`follow:` takes only `false`. owpp refuses `follow: true`. To follow the default branch, remove the key.

Use `follow: false` to keep a plugin at one commit. `owpp pull` reports the plugin as `pinned, follows nothing`. To move the pin, change `ref` yourself.

[`owpp import`](commands/import.md) and the [`owpp create`](commands/create.md) wizard write these keys from what you give them:

| You give | They write |
|---|---|
| A branch or tag name | `branch:` or `tag:`, as the repository shows |
| A full commit SHA (40 lowercase hex characters) | `follow: false` |
| `HEAD`, or no name to `owpp import` | None of these keys |

A `source:` with a `ref` and none of these keys follows the default branch. Thus `owpp pull` can move the pin to an older commit, or to a commit on a different line of work.

These keys never change what a normal deploy writes: only `ref` does. [`owpp deploy --dry-run --latest`](commands/deploy.md#the-report-what-changes-in-versions) and [`owpp build --latest`](commands/build.md) use them, as `pull` does. For a plugin with `follow: false`, they use the pinned commit. The report of such a dry run then notes `follows nothing, as pinned`.

#### A whole plugin from git

If the folder at `path` is an owpp plugin (it has a `plugin.yaml`, like the [examples](../examples/plugins)), you can take all of it. Set `plugin: true`:

```yaml
protocol: "0.10"
source:
  git: https://github.com/zmnatz/open-webui-plugin-protocol.git
  path: examples/legacy/excalidraw
  plugin: true
# then: owpp pull excalidraw, which adds ref:
```

owpp takes the folder at the pinned commit and bundles it like a local plugin, with the upstream `plugin.yaml`. The owpp that reads your manifest does this ([where it writes the folder](bundling.md#the-owpp-folder)). The name of your local folder is the plugin id. Besides `protocol:`, `source:` and `x-` keys, your local manifest can set only these:

| Key | Effect |
| --- | --- |
| `function: {valves, global}` | owpp merges `valves` into the upstream valves, key by key. `global` replaces the upstream value. |
| `tool: {id, access, valves}` | owpp merges `valves` key by key. `id` and `access` replace the upstream values. |
| `models: {<id>: {...}}` | Any [setting of a model](#models) that the upstream plugin has (below). |
| a `models/<id>.md` file | owpp uses it instead of the upstream system prompt. |
| a `config.yaml` file | owpp uses it instead of the upstream file. |

owpp refuses anything else, `skills:` included: it installs the skills as the upstream wrote them. Also:

- The versions are the upstream's. `owpp version` refuses to change them, and `owpp pull` moves the commit without a new version.
- owpp checks the upstream `protocol:` as it checks a local one.
- The upstream plugin can take files from git itself, and owpp fetches them too. It cannot take a whole plugin.
- When owpp bundles the plugin, it runs nothing in the folder: no build script and no `package.json` script. The upstream `tests/` run only with [`owpp test --upstream`](commands/test.md).

**The settings of a model.** Put what belongs to your instance here, such as your knowledge bases:

```yaml
protocol: "0.10"
source:
  git: https://github.com/owner/repo.git
  path: plugins/diagrams
  plugin: true
models:
  diagram-helper:
    knowledge: [Product docs]
    base: {prefer: ["claude-sonnet-*"]}
    params: {temperature: 0.5}
```

- owpp merges `base`, `params` and `capabilities` into the upstream values, key by key.
- Each other setting replaces the upstream value. Thus `knowledge: []` removes the upstream ones.
- owpp refuses a model that the upstream plugin does not have.
- `access` and `base` apply when the runtime installs the model. After that, [the admin owns them](runtime.md#models). To change the base of an installed model, set its [`MODEL_BASE_<ID>` valve](runtime.md#the-base-model) in `function: {valves}`.

### `include:`

`include:` lists the libraries that owpp puts into the function bundle. You can ask for `core`, `routes`, `jobs`, `events`, `chat_data`, `pubsub`, `json_fetch`, `files`, `origin`, `shared_assets` and `live_reload`, for example `include: [routes, chat_data]`.

Two libraries are in every bundle, and `include:` does not list them: `identity` (the bundle's kind and id) and `managed` (the decision for a collection the plugin owns). See [libraries](libraries.md#identity).

The contents of the plugin turn on some libraries without `include:`, for example a `static/` folder or a `jobs:` section. A library can also add the libraries that it is built on. [Libraries](libraries.md) shows what turns on each library and what it adds.

### `requires:`

```yaml
requires:
  iframe_sandbox_allow_same_origin: true
```

`requires:` names instance settings that the plugin needs but cannot set itself. Before `owpp deploy` writes anything, it reads the instance's admin config. If a setting is missing, the deploy report shows a **warning**. The deploy never changes the setting, and a missing setting never stops the deploy.

`iframe_sandbox_allow_same_origin: true` means that Open-WebUI's **iframe Sandbox Allow Same Origin** must be on. Without it, a sandboxed artifact sends no session to a plugin page. For the reason, the risk and the setup, see [pages in the Artifacts panel](libraries.md#pages-in-the-preview-panel-need-iframe-sandbox-allow-same-origin).

owpp refuses an unknown requirement name, and a value that is not `true` or `false`.

### `jobs:`

```yaml
jobs:
  sync_every_minutes: ${MCPO_SYNC_MINUTES:-60}   # a number, or an environment template
  adopt_markers: [mcpo-sync]                     # optional: an earlier sync's markers
```

`jobs:` configures `PluginScheduledSync`, from the [`jobs` library](libraries.md#jobs), which this key turns on. The library adds the `SYNC_INTERVAL_MINUTES` valve to the function's `Valves`. `sync_every_minutes` is the default interval (60 if you do not set it). With `0`, the sync does not repeat: it runs only at startup, on enable and on a valve change.

Use `adopt_markers` when you **move from another sync**. A sync marks what it writes with its function id (`managed_by`), and it replaces or prunes only entries with that mark. Entries that an earlier sync wrote with a different marker stay behind. If you list that marker here, the sync treats those entries as its own: `plugin_sync_markers()` returns the function id and the listed markers.

**Caution:** List only the markers of the sync that this one replaces. The sync can delete entries that have a listed marker.

The value is a list of exact markers, which `owpp check` validates. Without the key, the sync adopts nothing. After the sync takes over the old entries, you can remove the key or keep it. It does nothing when no entry has the old mark.

The key is in `plugin.yaml`, not in a valve, because the deployment decides in git which sync this one replaces. An admin can change a valve in the UI. A marker typed there by mistake can make the sync prune the entries of another sync.

### Environment templates

Some values are data that the plugin reads: `jobs.sync_every_minutes`, the `knowledge` of a model, and any value in `config.yaml`. Such a value can be `${NAME}` or `${NAME:-default}` instead of a literal. Write it in block style (`key: ${NAME:-60}`), because a `}` ends an inline `{...}` mapping.

- **The plugin reads the variable inside Open-WebUI**, from the container's environment, never when `owpp` bundles or deploys. Set the variable on the Open-WebUI container.
- owpp embeds the template as written. Thus a bundle depends only on the plugin folder. Each machine makes the same bundle, and no variable from CI gets into the code that Open-WebUI stores.
- A value that is one template has a type: `${N:-60}` is the number 60, and `${FLAG:-true}` is a boolean. A template inside a longer string is text. `$${` writes a literal `${`.
- An unset or empty variable uses the default. Without a default, the value is null (empty inside a longer string), and the Open-WebUI log shows a warning.
- The default of the `jobs` interval must be a whole number. If the variable is not a whole number of minutes, the interval is 60, with a warning.
- **Use a template to keep a secret out of git.** In `config.yaml`, write `api_key: ${MY_PLUGIN_API_KEY}`, never the key.
- `owpp bundle` and `deploy` check the syntax, and refuse `${}`, `${N:60}` and similar.
- **`owpp check` lists the variables that a plugin reads**, with their defaults (`env   MCPO_SYNC_MINUTES (default 60)`).
- Templates do not apply to `function.valves`. `owpp deploy` sets those through the API, with the literal value.

### `static:` and the `static/` and `templates/` folders

```yaml
static:
  prefix: /my_plugin        # default: /<id>
  access: admin             # user (default), admin or public
```

The folders and the key are optional. The `static:` key needs a `static/` folder.

**`static/`** holds files that Open-WebUI serves unchanged, at `<prefix>/<path>`. `access` says who can fetch them:

- `user` (the default): signed-in users;
- `admin`: admins only;
- `public`: everyone, signed in or not.

owpp accepts exactly these words, and refuses any other value (`none`, `Public`, `true`, ...). `owpp check` shows a public folder as a `note`.

**`templates/`** holds files that the plugin renders itself, such as a page that it fills in for the signed-in user. owpp embeds them, and nothing serves them, so they need no key. Read one with `plugin_template_text()`. See [libraries: static](libraries.md#static) and [templates](libraries.md#templates).

`public/` and `public:` do not exist now. The folder is `static/`, and the files that `dynamic:` listed go in `templates/`. owpp refuses the old names, with a message that says where everything went. If owpp ignored `public: {access: admin}`, every signed-in user could open the folder.

To set the level of a route, put a marker on its handler: see [libraries: routes](libraries.md#routes). A tool's `access: public` is a different setting: it controls who can use the installed tool.

### `assets:` and the `assets/` folder

```yaml
assets:
  order: 0     # lower composes first; in custom.css later plugins win a conflict (default 0)
  wrap: true   # run loader.js in its own strict-mode function with a try/catch (default true); write only its body
```

The key is optional, and it needs an `assets/` folder. The folder turns on the [`assets` library](libraries.md#assets):

- `assets/loader.js` becomes this plugin's fragment of `/static/loader.js`.
- `assets/custom.css` becomes this plugin's fragment of `/static/custom.css`.

`assets/` can hold only these two files, because the [Shared Assets Protocol](https://github.com/Classic298/open-webui-plugins/tree/main/shared-assets-protocol) has no others. A `function.py` must define `class Event(PluginAssets)`. Without a `function.py`, owpp generates that class. A plugin that also has a tool, skills or artifacts needs the `function.py`.

### `config.yaml`

`config.yaml` holds structured settings that ship with the plugin. The function reads them with `plugin_config()`. See [libraries: config](libraries.md#config).

## Example: a function with a tool and a page

```yaml
protocol: "0.10"
function:
  title: Excalidraw
  author: you
  version: 3.1.0
  global: true
  required_open_webui_version: 0.10.0
  license: MIT
  description: A shared drawing per chat, opened in the Artifacts panel.
tool:
  id: excalidraw
  title: Excalidraw
  include: [chat_data]
  access: public
include: [routes, chat_data]
```

The page is in `templates/viewer.html`, which needs no manifest entry.
