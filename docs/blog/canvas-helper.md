# Think out loud on a canvas

Open-WebUI has canvases: shared whiteboards that open right beside your chat. Your model can draw on them, and you can grab a box and move it.

Most people never find out. You have to know the feature is there, know that your model can use it, and then work out how to ask. And when you do ask, you might get twenty boxes in a pile.

[Canvas Helper](https://zmnatz.github.io/open-webui-plugin-protocol/examples/canvas_helper/) is a model that's already good at this. Pick it, say what's in your head, and watch it turn into a diagram.

## How it works

There's no code in it. Canvas Helper is three things that belong together:

- **A model** with instructions for working on a canvas: draw early, look before changing anything, don't wipe the board.
- **A skill** that teaches it to make diagrams you can read. Which shape means what, when to group, how many boxes is too many.
- **Prompts** for the things people ask for most.

The drawing itself is done by the canvas tools that Open-WebUI already has.

## What you get

Type `/canvas` in any chat:

- `/canvas-flowchart`: describe a process, get a flowchart.
- `/canvas-architecture`: list your services, get a map of them.
- `/canvas-sequence`: who sends what to whom, in order.
- `/canvas-mind-map`: a starting point for a topic.
- `/canvas-from-chat`: draw what you just worked out together.
- `/canvas-review`: tidy up my mess, and circle what doesn't make sense.
- `/canvas-to-code`: turn the board into a component.

That last one deserves a word. Open-WebUI's canvas is built on [Svelte Flow](https://svelteflow.dev/), a library for node-based interfaces. So the skill knows Svelte Flow too, and a sketch on a canvas can become the first version of a real screen.

## What it doesn't change

- **Your other models.** They stay as they are. The prompts also work with any model that has the canvas tools.
- **Your model choice.** The plugin doesn't know which models you have, so it picks one from your instance. You can choose another in the model editor.
- **Who can see a canvas.** That's still up to Open-WebUI.

It does need a base model that's good at calling tools. A very small one will struggle.

## Shipping a model with its skill is standard in owpp

A model that needs a skill, a tool and some prompts is normally four things to set up by hand, on every instance. With [owpp](https://zmnatz.github.io/open-webui-plugin-protocol/), any plugin can bring them along:

```yaml
# plugin.yaml
function:
  title: Canvas Helper
models:
  canvas-helper:
    name: Canvas Helper
    access: public
    base:
      prefer: ["claude-sonnet-*", "gpt-5*"]
```

The instructions go in `models/canvas-helper.md`, each prompt is a file in `prompts/`, and the skill is a folder in `skills/`. **Turn the function on and they're all there, already connected.** Turn it off and they're gone.

You don't name a base model, because nobody else has your exact list. You say what you'd prefer, and each instance picks from what it has.

## The valves

The plugin has none of its own. owpp adds two that matter here:

| Valve | Default | What it does |
| --- | --- | --- |
| `MODEL_BASE_CANVAS_HELPER` | empty | The base model. Empty means: pick one for me. |
| `MODEL_KNOWLEDGE_CANVAS_HELPER` | empty | IDs of knowledge bases to add to the model. |

## Try it

You'll need Open-WebUI 0.14.1 or newer, with Canvas turned on in **Admin Settings > Features**. It is by default.

You **don't need owpp** to use this. It's a regular Open-WebUI function once it's built:

1. Download the [finished, single-file version](https://zmnatz.github.io/open-webui-plugin-protocol/examples/downloads/canvas_helper.py).
2. In **Admin Panel > Functions**, create a new function with the id `canvas_helper`, paste it in and save.
3. Turn it on, and choose **Canvas Helper** in a new chat.

### Or deploy it with owpp

This is optional, but handy if you like your functions in git and updates that aren't copy and paste.

1. In your plugin repo, [set your instance URL and API key](https://zmnatz.github.io/open-webui-plugin-protocol/environment-variables/#the-instance).
2. Grab the plugin: `uvx owpp import https://github.com/zmnatz/open-webui-plugin-protocol/tree/main/examples/plugins/canvas_helper`
3. Do a dry run: `uvx owpp deploy --only canvas_helper --dry-run`
4. Looks good? Run it again without `--dry-run`.

## Links

- [GitHub repository](https://github.com/zmnatz/open-webui-plugin-protocol)
- [Documentation](https://zmnatz.github.io/open-webui-plugin-protocol/)
- [Canvas Helper documentation](https://zmnatz.github.io/open-webui-plugin-protocol/examples/canvas_helper/)
- [Source code of the plugin](https://github.com/zmnatz/open-webui-plugin-protocol/tree/main/examples/plugins/canvas_helper)
- [Svelte Flow](https://svelteflow.dev/), the library behind the canvas
- [Get started with owpp](https://zmnatz.github.io/open-webui-plugin-protocol/getting-started/)
- [Report a problem](https://github.com/zmnatz/open-webui-plugin-protocol/issues)
