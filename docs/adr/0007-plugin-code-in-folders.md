# A plugin's code can be in folders, shared/ and events/

A plugin had three Python files: `function.py`, `tool.py` and `shared.py`. That is enough for most plugins. A large one mixed its schedule, its event handlers and unrelated shared code in files of more than a thousand lines. Now `shared/` can replace `shared.py`, and `events/` can hold the event handlers of the function. [Bundling](../bundling.md#code-in-folders) describes the rules.

What this means:

- **The bundle is still one module.** The bundler finds the order from the imports, and puts each file above the files that import it. This continues [ADR 0002](0002-plugin-source-is-python.md): the source is ordinary Python, and the bundler removes the imports between the files.
- **A file goes only where something imports it.** A tool does not carry the function's code. The price is that a forgotten handler file does nothing, so `owpp check` warns about it.
- **A handler file has a class, not a registration.** `function.py` names the classes as bases of `Event`. Python and the `events` library already combine handlers in this way. An editor finds each handler, and nothing depends on the names of files.
- **One namespace is the limit.** Two files cannot use one name for two things. The bundler refuses that, because one would silently replace the other. The same import and the same logger are safe, so they are allowed.
- **The protocol version stays.** The folders are optional, and the bundle of a plugin without them does not change.

## Considered Options

- **Find every file in `events/` without an import**: less to write, but the order of the handlers would depend on file names, and an editor could not see that a class is used.
- **Any folder of modules**: more freedom, but a name such as `utils` can also be an installed package. Two fixed names keep the bundler's errors clear.
- **Keep the module boundaries in the bundle** with an import hook: refused in ADR 0002, for the same reasons.
- **Folders in the folders**: no plugin needs them yet.
