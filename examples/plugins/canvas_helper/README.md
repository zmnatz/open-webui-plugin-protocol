# Canvas Helper

Helps the model you already use to draw on Open-WebUI's canvases. This plugin has no code: a skill and prompts are its only parts. The model draws with Open-WebUI's own canvas tools.

- **The skill, `svelte-flow`,** tells a model how to make a clear diagram, and how to work on a canvas with a user. [Svelte Flow](https://svelteflow.dev/) is the library that Open-WebUI's canvas is built on. The skill also tells how to write Svelte Flow 2 code, and how a canvas maps to it.
- **Prompts** for the usual jobs:

| Prompt | It does |
| --- | --- |
| `/canvas-flowchart` | Draws a process, with its decisions. |
| `/canvas-architecture` | Maps the parts of a system, and groups them by where they run. |
| `/canvas-sequence` | Draws who sends what to whom, in order. |
| `/canvas-mind-map` | Starts a mind map on a topic. |
| `/canvas-from-chat` | Draws what you worked out in the chat. |
| `/canvas-review` | Tidies the open canvas, and circles what is unclear. |
| `/canvas-to-code` | Turns the open canvas into a Svelte Flow component. |

Each user can use them in a chat with any model that can call tools and has **Builtin Tools** on. The plugin has no valves.

It needs Open-WebUI v0.14.1 or newer, with **Canvas** on in **Admin Settings > Features** (the default).

## Test

- `owpp check canvas_helper --strict` bundles it as `owpp deploy` does and checks it.
- `owpp test canvas_helper` runs `tests/` against the real Open-WebUI in process. The tests draw the skill's examples with Open-WebUI's own canvas tool.
- On a live Open-WebUI, as a user:
  1. Type `/canvas` in a new chat. The seven prompts are listed.
  2. Choose `/canvas-flowchart`, and describe a process. A canvas opens beside the chat.
  3. Move a box, then ask "What did I change?". It looks at the canvas and tells you.

## Deploy

- Function type: **filter**, generated for the plugin. It changes no chat.
- `owpp deploy --only canvas_helper --dry-run`, then without `--dry-run`. A single-plugin deploy never prunes.
