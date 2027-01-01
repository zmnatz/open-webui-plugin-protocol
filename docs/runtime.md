# Runtime: the function is the parent

owpp appends the plugin runtime (`src/owpp/runtime/plugin_runtime.py`) to the bundle of each plugin that declares a tool, skills, artifacts, prompts or models. With the runtime, the function installs them when you enable it. It removes them when you disable or delete it.

If such a plugin has no `function.py`, owpp generates the parent function: a **global Filter** that only installs and removes. Thus there is always a function to switch on or off.

## Ownership markers

The runtime marks what it installs:

| Object | Marked with |
| --- | --- |
| Tool | `meta.manifest.parent_function_id = <function id>`, and `meta.manifest.owpp_content_sha256`: the SHA-256 of the code it installed |
| Skill | tag `plugin:<function id>` |
| Artifact | `meta.owpp.parent_function_id = <function id>`, and `meta.owpp.owpp_content_sha256`: the SHA-256 of its title, files and tools. Its id is a [UUID](#artifacts) |
| Prompt | `meta.owpp.parent_function_id = <function id>`, and `meta.owpp.owpp_content_sha256`: the SHA-256 of its name, text and tags |
| Model | `meta.owpp.parent_function_id = <function id>`, and what the plugin wrote in the model: the names of the settings, the references and their SHA-256 |

The runtime updates or removes only objects that have its function's marker. It does not change a tool, skill, artifact, prompt or model with the same id that someone made by hand.

## When it syncs

A sync **installs and updates** the items while the function is enabled. It **removes** them when the function is disabled or deleted. The runtime acts at these times:

- when Open-WebUI loads the function, which for a global function is at startup;
- on each of these function events, through `EVENT_SINKS`: `function.enabled`, `.disabled`, `.updated` and `.deleted`;
- when an admin saves the function's valves (`function.valves_updated`), so the [valves](#valves-on-the-parent) apply on save. A user who saves their own UserValves does not start a sync;
- when the function's `inlet` calls `plugin_ensure()` (`from owpp.lib import plugin_ensure`). This tries a failed startup sync again, at most once in 10 seconds;
- when the tool's module loads (`_plugin_check_parent`). If the function was disabled during a restart, the tool then removes what the plugin installed. With the [tool sandbox](commands/check.md#tool-sandbox), the tool does not do this, because Open-WebUI does not run the tool's module on the server.

## Artifacts

The runtime installs each `artifacts/<id>/` folder as an Open-WebUI artifact (`[artifacts:](plugin-format.md#artifacts)`). Artifacts need Open-WebUI v0.14.1 or newer. On an older version the runtime logs a warning and does not install them.

A sync installs an artifact owned by the admin whose function it is. Its id is a UUID made from the function id and the artifact id, the same at every sync. Open-WebUI's UI opens no other form of id. Its files go in as a new version with the commit message `owpp: installed by the function <id>`. When the plugin's files change, the sync writes a new version. Files that the plugin no longer has are removed. The state that the page saved and the access grants stay as they are. When the plugin removes an artifact, or the function is disabled or deleted, the sync deletes it.

An artifact with `access: public` gets Open-WebUI's `user:*` read grant when it is first installed. Without it, only admins (and the owner) can open it, and each admin gets a read grant at each sync, with no valve. Admins get no write grant, because a later sync replaces an edit to the files. Later changes to the grants from the UI stay.

The runtime compares an artifact's title, file hashes and tools with the SHA-256 in its `meta.owpp` marker. If one of these was changed in Open-WebUI, the sync logs a warning and puts the plugin's version back. Open-WebUI keeps the earlier version in the artifact's history.

## Saving artifact state

To give an artifact's page data, the function calls `plugin_artifact_state(artifact_id, changes)` (`from owpp.lib import plugin_artifact_state`):

```python
from owpp.lib import plugin_artifact_state


async def check():
    await plugin_artifact_state("updates", {"summary": {"count": 2}})
```

`changes` is a JSON object of keys to set; a value of `None` removes a key. The function returns the whole state after the change, or `None` when the artifact is not installed. Open-WebUI sends the change to each open page. The page reads it with `openwebui.get(key)` and `openwebui.watch(key, callback)`.

`plugin_artifact_id(artifact_id)` returns the Open-WebUI id of the plugin's artifact.

An artifact page runs in Open-WebUI's sandbox. It can read its files and state without a tool call.

## Tools of an artifact

The state of an artifact is the same for each person who opens it. To show a person their own data, the page calls a built-in tool of Open-WebUI. Name the tool in [`plugin.yaml`](plugin-format.md#artifacts):

```yaml
artifacts:
  updates:
    tools: [builtin.search_tasks]
```

The page then calls it with `openwebui.call`:

```js
const tasks = await openwebui.call('builtin.search_tasks', { assignee: 'me', count: 50 });
```

These rules come from Open-WebUI:

- The tool runs as the person who opens the page. It gives only what that person can see.
- The person must allow the tools on the page of the artifact. Before that, `openwebui.call` fails in the page and in the Home widget. Show the message of the error.
- Open-WebUI asks again for each call of a tool that changes something. It does not ask again for a tool that only reads the person's own data, such as `search_tasks`, `search_notes` and `search_chats`.
- A page with tools can load only the files in its folder. It cannot open a link, or load a script from a CDN.
- An admin can turn off a feature, such as Tasks. Then its tools are not available.

owpp accepts only the built-in tools of Open-WebUI, `builtin.<name>`. It does not check that Open-WebUI has the tool. For an example, see [Banjo](examples/banjo.md).

## Prompts

A sync installs each `prompts/<command>.md` file as a prompt ([the format](plugin-format.md#prompts-the-prompts-folder)). When the file changes, the sync writes a new version. A prompt that the plugin no longer has is removed.

If a person changed the prompt in Open-WebUI, the next sync logs a warning and puts the plugin's text back. The change stays in the prompt's history. Changes to the access grants stay.

## Models

A sync installs each entry of [`models:`](plugin-format.md#models) as a workspace model. The plugin and the admin each own a part of it:

| The plugin owns | The admin owns |
| --- | --- |
| The name, the description, the system prompt and the suggestions | The base model |
| The `params`, `capabilities` and `tags` that it sets | All other parameters, capabilities and tags |
| The references that it added | The references that a person added |
| | The access grants, after the first install |
| | The on/off switch |

If a person changes a part that the plugin owns, the next sync logs a warning and puts it back. The change stays in the model's history.

### The base model

The runtime picks the base model in this order:

1. The model in the `MODEL_BASE_<ID>` valve. The valve is a list of the instance's models.
2. The base that the model already has. Thus a base that an admin chose in the model editor stays.
3. The first model that matches [`base.prefer`](plugin-format.md#base), in the order of the patterns.
4. The first of the instance's default models. The runtime skips this step with `base.required: true`.

Steps 3 and 4 skip a model that is off or hidden, or that does not have what `base.needs` lists. They also skip other workspace models and router models.

If no step gives a model, the runtime does not install the workspace model. It logs a warning that names the valve. The [report of the deploy](commands/deploy.md#what-a-deploy-does) also has a warning.

The runtime never replaces a base by itself, because another base changes the cost and the answers. If the base is not available, it logs a warning and keeps it: the provider can be down.

Open-WebUI also checks a user's access to the base model. If a public model has a base that is not public, the runtime logs a warning. It never changes the access of a base model.

### What a model uses

At each sync, the runtime looks for the items of the plugins in [`uses:`](plugin-format.md#uses), by their [ownership markers](#ownership-markers). It adds the ones that it finds to the model. When a plugin's items go, it removes the references that it added. Thus the order in which you install the plugins does not matter.

If a `required` plugin is not there, the runtime does not install the model. If the model is already installed, the runtime switches it off, and switches it on again when the plugin is back. A model that an admin switched off stays off.

The runtime also updates the models at these times:

- when another plugin in `uses:` finished its own sync, or its function was switched on or off;
- when a base model or a knowledge base comes or goes, or a knowledge base gets another name or other access;
- every 5 minutes, or every 30 seconds while a model waits for something. This finds the changes of another server process, and plugins that an owpp before 0.13 built.

It logs each problem of a model once, when the problem starts.

### Knowledge bases

The runtime adds the knowledge bases of [`knowledge:`](plugin-format.md#knowledge), and those in the `MODEL_KNOWLEDGE_<ID>` valve. If one is not on the instance, the runtime logs a warning. It adds the knowledge base when it exists. A user needs access to a knowledge base to use it with the model. The runtime does not change that access.

## A tool changed in Open-WebUI

A person can change a tool in Workspace > Tools. Since Open-WebUI v0.14.1, the assistant can also change it, with the built-in tool `manage_tool`. Open-WebUI keeps the tool's marker, so the tool stays the function's.

The plugin's folder is the source of truth. Thus the next sync replaces the change with the plugin's code. A sync occurs, for example, when Open-WebUI restarts. The change is not lost: Open-WebUI keeps each version in the tool's history (Workspace > Tools > the tool > History). The runtime gives its own versions the commit message `owpp: installed by the function <id>`.

To find a change, the runtime compares the tool's code with the SHA-256 in its marker:

- At the sync, the runtime logs a **warning** that names the tool, and then replaces the code.
- [`owpp deploy`](commands/deploy.md#what-a-deploy-does) gives a **warning** in its report before it writes. The deploy continues.

To keep a change, copy it from the tool's history into the plugin, and deploy the plugin.

A tool that an older owpp installed has no SHA-256. The first sync records it, and does not change the code. Open-WebUI then shows a new version of the tool in its history.

## Valves on the parent

Open-WebUI applies a function's valves to its running instance only when a chat runs it. For this reason, the runtime reads the stored valves from the database.

| Valve | Default | Effect |
| --- | --- | --- |
| `INSTALL_TOOLS` | on | If off, the runtime removes only the tools. |
| `INSTALL_SKILLS` | on | If off, the runtime removes only the skills. |
| `INSTALL_ARTIFACTS` | on | If off, the runtime removes only the artifacts. |
| `INSTALL_PROMPTS` | on | If off, the runtime removes only the prompts. |
| `INSTALL_MODELS` | on | If off, the runtime removes only the models. |
| `MODEL_BASE_<ID>` | empty | One for each model: its [base model](#the-base-model). `<ID>` is the model id in capitals, with `_` for `-`. |
| `MODEL_KNOWLEDGE_<ID>` | empty | One for each model: the names or IDs of more [knowledge bases](#knowledge-bases), separated by commas. |
| `ACCESS_GROUPS` | empty | Group names that get a `group` read grant on each item: a comma-separated list for all items, or JSON `{"<item id or *>": ["group"]}`. It adds to `access:`, and a name with no group is logged and skipped. |
| `SHARE_WITH_ADMINS` | off | Gives each admin user a read grant on each tool, skill, prompt and model that is not `access: public`. Open-WebUI has no admin group, so the runtime lists the admins at each sync. Admins promoted later get the grant at the next sync. Artifacts do not need this valve ([artifacts](#artifacts)). |
| `TOOL_VALVES` | `{}` | JSON `{"<tool id>": {"<valve>": value}}`. The runtime sets these on the tool's valves. They win over the manifest's `tool.valves`. |

The bundler declares these valves (those for what the plugin installs) on every parent. A generated parent has them all. For a plugin with its own function code, it adds the ones that the function's `Valves` class does not declare, and a function with no `Valves` class gets one (it needs `from pydantic import BaseModel, Field`). A valve that the function declares keeps its own default and description. A plugin that installs nothing gets none.

On every sync, the runtime sets the tool valves that `tool.valves` or `TOOL_VALVES` declares. All other valves keep the values that the admin set. First, the runtime checks the new values against the tool's `Valves` class. If the class rejects them, the runtime logs a warning and does not change that tool's valves.

## Public tools and skills

An item with `access: public` gets Open-WebUI's `user:*` read grant, so every signed-in user can use it. The runtime adds the grant when it first installs the item, and keeps later changes from the UI. Without `access: public`, only admins can use the item.

Earlier copies of the runtime (in portainer, before it moved to owpp) granted `public` items to Open-WebUI's `anyone:*` audience. Open-WebUI uses that no-auth audience for shared chats, and its tool and skill access checks ignore it. Thus only admins could use those items. On the next sync of a `public` item that it installed, the runtime replaces exactly that grant with `user:*`. It does not change any other grant.

## What it never does

- It does not create knowledge bases, or load files into them.
- It does not install or enable another plugin.
- It does not change a base model, or who can use it.
- It does not create or delete the function itself: the deploy does that.

## Source of truth

The runtime is `src/owpp/runtime/plugin_runtime.py` in this package. Change it there, never in a deployed copy. Its tests are in `tests/plugin_runtime_test.py` (Python, with a stand-in for Open-WebUI), `tests/test_artifacts.py` and `tests/test_models.py` (against the real Open-WebUI in the test harness).

## Extra grants: groups and admins

At every sync the runtime adds read grants to each installed item: those that `ACCESS_GROUPS` names, and those for admins (`SHARE_WITH_ADMINS`, and always on [artifacts](#artifacts)). It only adds grants: it never removes one, so a grant that you take away in the UI comes back at the next sync while the valve still names it. Clear the valve to stop.
