# Runtime: the function is the parent

owpp appends the plugin runtime (`src/owpp/runtime/plugin_runtime.py`) to the bundle of each plugin that declares a tool, skills or artifacts. With the runtime, the function installs its tools, skills and artifacts when you enable it. It removes them when you disable or delete it.

If such a plugin has no `function.py`, owpp generates the parent function: a **global Filter** that only installs and removes. Thus there is always a function to switch on or off.

## Ownership markers

The runtime marks what it installs:

| Object | Marked with |
| --- | --- |
| Tool | `meta.manifest.parent_function_id = <function id>`, and `meta.manifest.owpp_content_sha256`: the SHA-256 of the code it installed |
| Skill | tag `plugin:<function id>` |
| Artifact | `meta.owpp.parent_function_id = <function id>`, and `meta.owpp.owpp_content_sha256`: the SHA-256 of its title and files. Its id is a [UUID](#artifacts) |

The runtime updates or removes only objects that have its function's marker. It does not change a tool, skill or artifact with the same id that someone made by hand.

## When it syncs

A sync **installs and updates** the tools, skills and artifacts while the function is enabled. It **removes** them when the function is disabled or deleted. The runtime acts at these times:

- when Open-WebUI loads the function, which for a global function is at startup;
- on each of these function events, through `EVENT_SINKS`: `function.enabled`, `.disabled`, `.updated` and `.deleted`;
- when an admin saves the function's valves (`function.valves_updated`), so `INSTALL_TOOLS`, `INSTALL_SKILLS`, `INSTALL_ARTIFACTS` and `TOOL_VALVES` apply on save. A user who saves their own UserValves does not start a sync;
- when the function's `inlet` calls `plugin_ensure()` (`from owpp.lib import plugin_ensure`). This tries a failed startup sync again, at most once in 10 seconds;
- when the tool's module loads (`_plugin_check_parent`). If the function was disabled during a restart, the tool then removes what the plugin installed. With the [tool sandbox](commands/check.md#tool-sandbox), the tool does not do this, because Open-WebUI does not run the tool's module on the server.

## Artifacts

The runtime installs each `artifacts/<id>/` folder as an Open-WebUI artifact (`[artifacts:](plugin-format.md#artifacts)`). Artifacts need Open-WebUI v0.14.1 or newer. On an older version the runtime logs a warning and does not install them.

A sync installs an artifact owned by the admin whose function it is. Its id is a UUID made from the function id and the artifact id, the same at every sync. Open-WebUI's UI opens no other form of id. Its files go in as a new version with the commit message `owpp: installed by the function <id>`. When the plugin's files change, the sync writes a new version. Files that the plugin no longer has are removed. The state that the page saved and the access grants stay as they are. When the plugin removes an artifact, or the function is disabled or deleted, the sync deletes it.

An artifact with `access: public` gets Open-WebUI's `user:*` read grant when it is first installed. Without it, only admins (and the owner) can open it, and each admin gets a read grant at each sync, with no valve. Admins get no write grant, because a later sync replaces an edit to the files. Later changes to the grants from the UI stay.

The runtime compares an artifact's title and file hashes with the SHA-256 in its `meta.owpp` marker. If the files were changed in Open-WebUI, the sync logs a warning and replaces them with the plugin's files. Open-WebUI keeps the earlier version in the artifact's history.

## Saving artifact state

To give an artifact's page data, the function calls `plugin_artifact_state(artifact_id, changes)` (`from owpp.lib import plugin_artifact_state`):

```python
from owpp.lib import plugin_artifact_state


async def check():
    await plugin_artifact_state("updates", {"summary": {"count": 2}})
```

`changes` is a JSON object of keys to set; a value of `None` removes a key. The function returns the whole state after the change, or `None` when the artifact is not installed. Open-WebUI sends the change to each open page. The page reads it with `openwebui.get(key)` and `openwebui.watch(key, callback)`.

`plugin_artifact_id(artifact_id)` returns the Open-WebUI id of the plugin's artifact.

An artifact page runs in Open-WebUI's sandbox. It can read its files and state without a tool call. It can call tools only when its saved tools list names them; owpp does not set that list now.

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
| `ACCESS_GROUPS` | empty | Group names that get a `group` read grant on each tool, skill and artifact: a comma-separated list for all items, or JSON `{"<item id or *>": ["group"]}`. It adds to `access:`, and a name with no group is logged and skipped. |
| `SHARE_WITH_ADMINS` | off | Gives each admin user a read grant on each tool and skill that is not `access: public`. Open-WebUI has no admin group, so the runtime lists the admins at each sync. Admins promoted later get the grant at the next sync. Artifacts do not need this valve ([artifacts](#artifacts)). |
| `TOOL_VALVES` | `{}` | JSON `{"<tool id>": {"<valve>": value}}`. The runtime sets these on the tool's valves. They win over the manifest's `tool.valves`. |

The bundler declares these valves (those for what the plugin installs) on every parent. A generated parent has them all. For a plugin with its own function code, it adds the ones that the function's `Valves` class does not declare, and a function with no `Valves` class gets one (it needs `from pydantic import BaseModel, Field`). A valve that the function declares keeps its own default and description. A plugin that installs nothing gets none.

On every sync, the runtime sets the tool valves that `tool.valves` or `TOOL_VALVES` declares. All other valves keep the values that the admin set. First, the runtime checks the new values against the tool's `Valves` class. If the class rejects them, the runtime logs a warning and does not change that tool's valves.

## Public tools and skills

A tool, skill or artifact with `access: public` gets Open-WebUI's `user:*` read grant, so every signed-in user can use it. The runtime adds the grant when it first installs the item, and keeps later changes from the UI. Without `access: public`, only admins can use the item.

Earlier copies of the runtime (in portainer, before it moved to owpp) granted `public` items to Open-WebUI's `anyone:*` audience. Open-WebUI uses that no-auth audience for shared chats, and its tool and skill access checks ignore it. Thus only admins could use those items. On the next sync of a `public` item that it installed, the runtime replaces exactly that grant with `user:*`. It does not change any other grant.

## What it never does

- It does not manage model presets.
- It does not create or delete the function itself: the deploy does that.

## Source of truth

The runtime is `src/owpp/runtime/plugin_runtime.py` in this package. Change it there, never in a deployed copy. Its tests are in `tests/plugin_runtime_test.py` (Python, with a stand-in for Open-WebUI) and `tests/test_artifacts.py` (against the real Open-WebUI in the test harness).

## Extra grants: groups and admins

At every sync the runtime adds read grants to each installed item: those that `ACCESS_GROUPS` names, and those for admins (`SHARE_WITH_ADMINS`, and always on [artifacts](#artifacts)). It only adds grants: it never removes one, so a grant that you take away in the UI comes back at the next sync while the valve still names it. Clear the valve to stop.
