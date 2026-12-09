# Tool methods and function hooks must be async def

2026-12-03

Open-WebUI changes how it loads plugins. Each tool method and each function hook must be `async def` ([open-webui#35240](https://github.com/open-webui/open-webui/pull/35240)). This post tells you what changes, which releases prepare for it, and what to do.

## What changes in Open-WebUI

Open-WebUI refuses to load a tool or a function that has a `def` entry point. The error is HTTP 400: `Methods must be defined with async def: <names>`. The change is on Open-WebUI's `dev` branch. It is not in a release yet.

These are the entry points:

- In `class Tools`: each method whose name does not start with `_`.
- In `class Pipe`, `Filter`, `Action` or `Event`: the hooks `pipe`, `pipes`, `inlet`, `request`, `outlet`, `stream`, `action` and `event`.

A later change on `dev` makes the problem smaller. When Open-WebUI loads a plugin, it changes most `def` entry points to `async def`. It does not change these:

- A method with a decorator.
- A method that the plugin calls as `self.name()`.
- A generator that cannot be `async`.

Some `dev` builds have the first change, but not the second. These builds refuse every `def` entry point. Thus, do not rely on the automatic change. Write each entry point as `async def`.

Caution: a method that blocks (a network call, `time.sleep`) blocks Open-WebUI's event loop when it is `async def`. Move the blocking call into `await asyncio.to_thread(...)`.

## What changes in owpp

**owpp 0.9.2: a new check.** `owpp check` gives a warning for each entry point that is `def`. `--strict` makes the warning a failure. For a plugin with a `source:`, the check gives a note, and the note never makes the check fail. Upstream code is not yours to correct, but you must know that Open-WebUI can refuse it ([async def](../commands/check.md#async-def)).

`owpp test` cannot find this problem. Its harness runs the pinned Open-WebUI, which still accepts `def` entry points. Thus `owpp check` is the place for this check.

**owpp 0.9.2: `owpp create`.** A new pipe's `pipes` method is `async def`.

**owpp 0.9.1: the runtime.** The same `dev` work renamed `replace_imports` to `upgrade_source`. owpp 0.9.0 failed to install the tool and the skills of a plugin on such a build, with `ImportError: cannot import name 'replace_imports'`. owpp 0.9.1 uses either name ([#187](https://github.com/zmnatz/open-webui-plugin-protocol/issues/187)).

## The examples

- **Excalidraw 3.2.1:** the filter's `outlet` is `async def`.
- **Clear thinking tags 0.2.2:** the filter's `outlet` is `async def`.

The other examples were already `async def`.

## What to do

1. Move your owpp pin to 0.9.2 ([upgrading owpp](../upgrading.md)).
2. Run `owpp check --strict`.
3. For each warning, change the method from `def` to `async def`.
4. For each note, tell the upstream owner, or pin an upstream commit that uses `async def`.
5. Run `owpp test`, then deploy.
