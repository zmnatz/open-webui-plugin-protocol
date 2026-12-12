# owpp migrate

```
owpp migrate [id ...] [--dry-run] [--dir FOLDER]
```

`owpp migrate` upgrades each plugin from an older [protocol version](../plugin-format.md#protocol) to the current one. Each version step changes only what it must, and keeps comments and layout. Then the command changes the [names that Open-WebUI renamed](#open-webui-renames). The command lists every file that it writes, so that you can review and commit the change. It does not change the `plugin.yaml` of a plugin that has the current version.

Most steps change only `plugin.yaml`. The 0.3 -> 0.5 step also rewrites `function.py`, `tool.py` and `shared.py`, so that each file imports what it uses ([upgrading](../upgrading.md#04-05)). The 0.7 -> 0.10 step renames the events that Open-WebUI renamed ([upgrading](../upgrading.md#09-010)). The command does not change code taken from git (`source:`).

```
$ owpp migrate --dry-run
new   hello: would migrate 0.3 -> 0.5 -> 0.7 -> 0.10
        would write plugin.yaml
        would write function.py
          +from owpp.lib import PluginEvents, on
ok    notes: protocol 0.10
```

The command exits 1 if it leaves work for you:

- It cannot find where a name comes from. It lists the name under the plugin, with its file and line. Import that name yourself.
- It finds an Open-WebUI name with no 1:1 replacement ([Open-WebUI renames](#open-webui-renames)).
- It cannot tell if a `track:` from protocol 0.2 is a branch or a tag. It reports `FAIL` and does not change the plugin. Replace `track:` with `branch:` or `tag:`, and set `protocol: "0.3"`. Then run the command again.

For when to run the command, and for the other steps of an upgrade, see [upgrading owpp](../upgrading.md).

## Open-WebUI renames

After the version steps, the command changes the code of each plugin for the pinned Open-WebUI. It does this also for a plugin with the current protocol, because the pin is not part of the protocol. It changes only the plugin's own files.

The command changes each name that has a 1:1 replacement:

- An `open_webui` import, and each use of the name that it imports. Names that moved to different modules get one import for each module.
- A keyword argument that Open-WebUI renamed, in a call to a renamed function. An example is `stop_task(task_id=...)`, which becomes `stop_run(run_id=...)`.
- A method of an Open-WebUI table, such as `Chats.get_chat_tasks_by_id`.
- A settings key or an API path in a string ([Open-WebUI names](check.md#open-webui-names)).
- An event name ([upgrading](../upgrading.md#09-010)).

```
$ owpp migrate my_filter
new   my_filter: updated for Open-WebUI 0.14.0 (protocol 0.10)
        function.py: line 4: `open_webui.tasks.append_response_stream`: use `open_webui.runs.append_response_stream`, by hand: it takes a list of `events` in place of the text `delta`
        wrote function.py
```

A name with no 1:1 replacement does not change. The command lists it under the plugin, with its file and line, and exits 1. Change the code as the line tells you. [`owpp check`](check.md#open-webui-names) gives the same line for that name.

## Options

| Option | Meaning |
| --- | --- |
| `id ...` | The plugins to migrate. Default: all. |
| `--dry-run` | Show what changes, and write nothing. |
| `--dir FOLDER` | The plugins folder. Default [`$OWPP_PLUGINS_DIR`](../environment-variables.md#owpp_plugins_dir), else `./plugins`. |

## Examples

```sh
uvx owpp@0.11.0 migrate --dry-run
uvx owpp@0.11.0 migrate
uvx owpp@0.11.0 migrate hello
```

## Related

- [Upgrading owpp](../upgrading.md): the whole upgrade, step by step.
- [Plugin format: `protocol:`](../plugin-format.md#protocol).
- [`owpp check`](check.md): tells you which manifests need this command.
