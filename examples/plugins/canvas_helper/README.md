# Canvas Helper

A model that draws on Open-WebUI's canvases with you, and what it needs to do that well. This plugin has no code: `models:`, a skill and prompts are its only parts.

- **The model, Canvas Helper,** draws, reads and tidies a canvas beside the chat. It uses Open-WebUI's own canvas tools.
- **The skill, `svelte-flow`,** tells a model how to make a clear diagram with those tools. [Svelte Flow](https://svelteflow.dev/) is the library that Open-WebUI's canvas is built on. The skill also tells how to write Svelte Flow 2 code, and how a canvas maps to it.
- **Prompts** for the usual jobs, which work with each model that has the canvas tools:

| Prompt | It does |
| --- | --- |
| `/canvas-flowchart` | Draws a process, with its decisions. |
| `/canvas-architecture` | Maps the parts of a system, and groups them by where they run. |
| `/canvas-sequence` | Draws who sends what to whom, in order. |
| `/canvas-mind-map` | Starts a mind map on a topic. |
| `/canvas-from-chat` | Draws what you worked out in the chat. |
| `/canvas-review` | Tidies the open canvas, and circles what is unclear. |
| `/canvas-to-code` | Turns the open canvas into a Svelte Flow component. |

The model needs a base model on your instance that can call tools ([how the runtime picks one](../../../docs/runtime.md#the-base-model)). To choose it yourself, set the `MODEL_BASE_CANVAS_HELPER` valve. The plugin has no valves of its own.

It needs Open-WebUI v0.14.1 or newer, with **Canvas** on in **Admin Settings > Features** (the default).

To give the model your own knowledge bases, take the plugin from git and add them in [your `plugin.yaml`](../../../docs/plugin-format.md#a-whole-plugin-from-git).

## Test

- `owpp check canvas_helper --strict` bundles it as `owpp deploy` does and checks it.
- `owpp test canvas_helper` runs `tests/` against the real Open-WebUI in process. The tests draw the skill's examples with Open-WebUI's own canvas tool.
- On a live Open-WebUI, as a user:
  1. Choose **Canvas Helper** in a new chat. Four suggestions are below the message box.
  2. Ask it to draw a flowchart. A canvas opens beside the chat.
  3. Type `/canvas`. The seven prompts are listed.
  4. Move a box, then ask "What did I change?". It looks at the canvas and tells you.

## Deploy

- Function type: **filter**, generated for the plugin. It changes no chat.
- `owpp deploy --only canvas_helper --dry-run`, then without `--dry-run`. A single-plugin deploy never prunes.
