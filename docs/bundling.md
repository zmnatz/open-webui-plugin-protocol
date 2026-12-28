# Bundling

Open-WebUI keeps each function and each tool as one string of code. For this reason, owpp turns a plugin folder into one file for the function and one for each tool. To read what a deploy stores, use [`owpp bundle`](commands/bundle.md).

## Order

owpp always puts the parts of a bundle in this order. You do not number or name files to control it.

1. **Docstring header**, from the keys of `function:` (or `tool:`) in the manifest.
2. **[The guide](#the-guide-at-the-top)**, as `#` comments.
3. **`from __future__` lines** from lower in the code. owpp moves them here, because they are a SyntaxError after other code.
4. **Libraries**, in the order of the [library catalogue](libraries.md). These are the ones in `include:`, the ones that the plugin's contents turn on, and the ones that those need. owpp does not add a library whose end marker is already in the code (an upstream function with its own copy).
5. **`shared.py`**, if there is one, or the files of [`shared/` and `events/`](#code-in-folders) that the next file needs.
6. **`function.py`** (or **`tool.py`**).
7. **The plugin runtime**, if the plugin has a tool or skills. It holds the tools and skills as a JSON literal.

The bundler marks where each file of the plugin starts, for example `# ---- function.py ----`.

With `function: {file}` or `tool: {file}`, owpp uses the upstream file, with its own header, and adds no `shared.py`. It still adds the libraries and the runtime to a function. It adds only the runtime to a tool.

A function bundle and a tool bundle are separate Open-WebUI modules. They share code through `shared.py`: each gets a copy. Where they must share state, they use `sys.modules`, as the `chat_data` library does for temporary chats.

## The guide at the top

A bundle is long. So owpp writes a guide into it, for a person who opens the file in Open-WebUI or compares two versions. [Reviewing](reviewing.md#read-the-guide-of-a-bundle) tells you how to use it.

| Section | What it says | Function | Tool |
| --- | --- | --- | --- |
| What this is | The description, the owpp version and the plugin folder | Yes | Yes |
| The parts, in file order | Each part, with a text to search for. `PLUGIN` marks the plugin's own code, and `owpp` marks code from owpp. | Yes | Yes |
| What it adds to Open-WebUI | The hooks, events, routes, static files, jobs, tools, skills and other items, and who can use them | Yes | No |
| How to check it | A table of texts such as `subprocess` and `https://`, with the only places that have them | Yes | Yes |
| How to check a change | What to compare, and the command that builds the same file again | Yes | No |

- owpp reads these facts from the finished bundle. It leaves out what the code does not show.
- owpp gives the mark `owpp` only to a library or a runtime that is exactly its own copy. It also gives it to a `function.py` that it generated.
- The searches ignore upper and lower case. They also find text in the JSON that the file carries, and the table names the file or item there.
- The guide of a tool is also in the JSON of its function. There, owpp writes the searched texts with a JSON escape, so a search of the function does not find them.
- Upstream code stays as it is below the guide, with its own comments.
- With [`sandbox: true`](plugin-format.md#tool), the stub tool has a guide. The real tool, which the function carries, has none.
- A loose `<id>.py` file has no guide, because owpp does not bundle it.

You cannot change or turn off the guide. The deploy [compares it apart from the code](commands/deploy.md#what-a-deploy-does).

## The community site line

The [Open-WebUI community site](https://openwebui.com) refuses a function whose class has a base, such as `class Event(PluginScheduledSync)`. It looks for the line `class Event:`. The bundle declares such a class without its bases, and adds them in the next statement. owpp does this for `Pipe`, `Filter`, `Action` and `Event`. owpp does not change a function that comes from `function: {file}`.

## Imports between the files

Each file imports what it uses, as in any Python project. Thus you can read, lint and type-check each file on its own ([why](adr/0002-plugin-source-is-python.md)). This includes the plugin's own code:

```python
# function.py
import json

from shared import PREFIX, _load
```

`from shared import ...` works in an editor and in tests. The bundle has no `shared` module, because `shared.py` is already above the file. For this reason, the bundler removes the line.

The bundler also removes `from owpp.lib import ...`: the libraries are above the file, and Open-WebUI does not have owpp ([libraries](libraries.md)). This work on the files is the **Flattening**: they become the one module that Open-WebUI stores.

The bundler can safely remove only some forms of import. It refuses the others and names the line:

- **Use only a top-level `from shared import NAME` or `from owpp.lib import NAME`.** Do not use `import shared`, `import owpp.lib`, `*`, a relative import, or an import inside a function.
- **Do not use `as`.** After the bundler removes the line, the alias is undefined.
- **The name must exist.** `shared.py` must define it, or `owpp.lib` must export it. A library name also needs its library in the bundle (`include:`, or `tool.include` for the tool). A name from the [runtime](runtime.md) needs a tool or skills.
- **Do not define one name in both `shared.py` and the file.** The two become one namespace, so one definition replaces the other. You can import the same module (`import json`) in both.
- **`function.py` and `tool.py` cannot import each other**, because they go into separate modules. Move the code that both need into `shared.py`.

The bundler also refuses a file that uses a library name or a `shared.py` name without an import.

## Code in folders

A large plugin can split its code into two folders. [Repo Board](../examples/plugins/repo_board/README.md) is an example.

The folders are:

| Folder | What it holds | Bundle |
| --- | --- | --- |
| `shared/` | the code that `shared.py` would hold. A plugin has `shared.py` or `shared/`, not both. | function and tool |
| `events/` | the [event handlers](libraries.md#events) of `function.py`, for example one file for each subject | function only |

Each file in `events/` has a class with handlers. `function.py` combines the classes:

```python
# events/cards.py
from owpp.lib import PluginEvents, on

from shared.board import follow_card


class Cards(PluginEvents):
    @on("task.updated")
    async def card_changed(self, event):
        await follow_card(event["subject"]["id"])
```

```python
# function.py
from events.cards import Cards
from events.comments import Comments


class Event(Cards, Comments):
    pass
```

The bundler puts each file above the files that import it. The rules for `shared.py` apply to these files too, and there are some more:

- **Import from the file, not from the folder:** `from shared.board import follow_card`.
- **Import each file somewhere.** A file that nothing imports is not in the bundle, and its handlers do not run. `owpp check` gives a warning for it.
- **Do not let files import each other in a circle.** Move the code that they both need into a file of its own.
- **Do not use one name for two things**, also in files that do not import each other. The same import in two files is allowed. So is the same logger, `log = logging.getLogger(__name__)`.
- **Do not put folders in the folders**, or code in an `__init__.py`.
- **Files of `shared/` and `tool.py` cannot import from `events/`.**

## `{{file:NAME}}` (deprecated)

In `function.py`, `tool.py` or `shared.py`, owpp replaces `{{file:NAME}}` with the text of the file `NAME` in the same folder. This still works, but `owpp check` warns about it. The token puts text into the source, so the file does not read as the Python that runs.

Use a template instead:

1. Move the file into `templates/`.
2. If the tool reads the file, add `include: [templates]` under `tool:`.
3. Read the file with `plugin_template_text("NAME")` ([templates](libraries.md#templates)).

Put files that Open-WebUI serves over HTTP in `static/`.

## Tool bundles carry the runtime too

A separate tool bundle also includes the runtime, but with **only the ids** of the plugin's tools and skills. The runtime uses them [when the tool loads](runtime.md#when-it-syncs).

## Git sources

```yaml
source: { git: https://github.com/owner/repo.git, ref: <40-char SHA>, path: dir }
```

For each key, see [plugin format: `source:`](plugin-format.md#source). These rules apply when owpp fetches the code:

- `git` is an https URL, an ssh URL or `user@host:path`. owpp reads it with the `git` CLI, so any git host works, and ssh deploy keys need no new secret. owpp allows only the `https` and `ssh` protocols.
- `ref` must be a **full commit SHA**. A branch or a tag can move, and this code runs with admin rights, so owpp refuses anything else. To upgrade, change the SHA and review the change, or use [`owpp pull`](commands/pull.md).
- Before it bundles, owpp reads the files at that exact commit. It takes them from [`.owpp/`](#the-owpp-folder), or makes a shallow fetch into a scratch repository. Then it embeds the files. Thus the plugins repository, the pinned commit and the owpp version give the same bundle again.
- For `plugin: true`, see [a whole plugin from git](plugin-format.md#a-whole-plugin-from-git).
- For a folder (`dir:`, or a whole plugin), owpp takes every regular file in that commit. It skips symlinks and submodules.
- The limits are 1000 files per folder and 2 MB per file. owpp embeds a file that is not UTF-8 as base64.

Plugins can pin different commits of the same repository. The **Sources** of a run are everything that it reads from git, and it reads each file at a commit once.

### The `.owpp/` folder

owpp keeps what it takes from git in `.owpp/`, as Node keeps `node_modules`. The folder is beside the plugins folder. If the plugins folder is itself a git repository, `.owpp/` is inside it. The pins in `plugin.yaml` say what goes into the folder.

**Caution: do not commit `.owpp/`.** owpp writes a `.gitignore` inside the folder, so git ignores it. Also add this line to the `.gitignore` of your repository, so that your project says so:

```gitignore
.owpp/
```

| Folder | Holds |
| --- | --- |
| `.owpp/store/` | The upstream files, unchanged, for each repository and commit. |
| `.owpp/modules/<id>/` | A [whole plugin from git](plugin-format.md#a-whole-plugin-from-git), with your overrides. owpp writes it from the store, and bundles this folder. |

- owpp fetches files only if the store does not hold them. When it holds every pinned file, `check`, `build`, `deploy` and `test` need no network for git sources. For a `Harness` that you make yourself, see [loading a folder](testing/harness.md#loading-a-folder).
- owpp writes a folder in `modules/` again when the pin, your `plugin.yaml`, your `config.yaml` or the owpp version changes.
- A build at the latest commits and `check --since` add to the store, but they use scratch copies of whole plugins. The same applies to the new commit in `owpp pull`. Thus `modules/` keeps the pinned code.
- [Upstream tests](commands/test.md#upstream-tests) also run in a scratch copy.
- You can delete `.owpp/` between two commands. owpp fetches the files again when it needs them.
- Do not change a file in `.owpp/`. owpp [refuses a changed file](troubleshooting.md#a-file-in-owpp-was-changed), because this code runs with admin rights.
- owpp also [refuses a `.owpp/` that git tracks](troubleshooting.md#git-tracks-owpp).
- If git cannot say whether it tracks the folder, owpp prints a note and does not use it. An example is a repository that another user owns.
- When owpp creates `.owpp/` in a repository that does not name it, owpp prints a note. owpp never changes your `.gitignore`.
- A CI job can [keep `store/` between runs](testing/ci.md#caching-the-git-sources).
- If owpp cannot write the folder, it prints a note, keeps nothing, and continues.

## Skills

owpp takes a skill as its whole folder, as Open-WebUI stores it: a `files` list with `SKILL.md`, references, templates and examples. A skill given as a `file:` has only its `SKILL.md`. owpp stores `SKILL.md` unchanged, front matter included. The `name` and `description` come from that front matter.

When the runtime updates a skill, it sends the whole set of files with the skill's current version (`expected_version_id`). It does not change a skill whose name, description and files already match.

## Assets

owpp embeds `assets/loader.js` and `assets/custom.css` in the function bundle as a JSON literal (`__ASSETS_DATA__`), with the settings from the manifest's `assets:` key. They are this plugin's fragments of the two shared files of the [Shared Assets Protocol](https://github.com/Classic298/open-webui-plugins/tree/main/shared-assets-protocol). The [`assets` library](libraries.md#assets) publishes them.

## Config

When owpp bundles the plugin, it parses `config.yaml` and embeds it as a JSON literal (`__CONFIG_DATA__`). A YAML error or a wrong shape stops the bundle. The [`config` library](libraries.md#config) reads the data with `plugin_config()`.

## Static files and templates

owpp embeds the files of `static/` in the function bundle as a JSON literal (`__STATIC_DATA__`), with the prefix and the access level from `static:`. The [`static` library](libraries.md#static) serves them.

owpp embeds the files of `templates/` the same way (`__TEMPLATES_DATA__`). The plugin reads them with `plugin_template_text()`, and nothing serves them.

## What the deploy script does with a bundle

For each function in the plugins folder, the deploy compares the bundle with the function on the instance. It creates the function, updates it, or leaves its code as it is. See [what a deploy does](commands/deploy.md#what-a-deploy-does).

The deploy never overwrites the valves in the database, except the keys that the manifest declares. See [what a deploy does](commands/deploy.md#what-a-deploy-does).
