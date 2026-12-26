# Think out loud on a canvas

Open-WebUI has canvases: shared whiteboards that open right beside your chat. Your model can draw on them, and you can grab a box and move it.

Most people never find out. You have to know the feature is there, know that your model can use it, and then work out how to ask. And when you do ask, you might get twenty boxes in a pile.

[Canvas Helper](https://zmnatz.github.io/open-webui-plugin-protocol/examples/canvas_helper/) fixes that for the model you already use. Say what's in your head, and watch it turn into a diagram.

## How it works

There's no code in it. Canvas Helper is two things that belong together:

- **A skill** that teaches a model to make diagrams you can read, and to work on a board with you. Which shape means what, how many boxes is too many, look before changing anything, don't wipe the board.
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

- **Your models.** There's no new one to pick. Stay in the chat you're in, with the model you like.
- **Who can see a canvas.** That's still up to Open-WebUI.

It does need a model that's good at calling tools. A very small one will struggle.

## Shipping prompts with a skill is standard in owpp

A skill and seven prompts are normally eight things to paste in by hand, on every instance. With [owpp](https://zmnatz.github.io/open-webui-plugin-protocol/), any plugin can bring them along. Each prompt is a file in `prompts/`, and the skill is a folder in `skills/`. **Turn the function on and they're all there.** Turn it off and they're gone.

## Try it

You'll need Open-WebUI 0.14.1 or newer, with Canvas turned on in **Admin Settings > Features**. It is by default.

You **don't need owpp** to use this. It's a regular Open-WebUI function once it's built:

1. Download the [finished, single-file version](https://zmnatz.github.io/open-webui-plugin-protocol/examples/downloads/canvas_helper.py).
2. In **Admin Panel > Functions**, create a new function with the id `canvas_helper`, paste it in and save.
3. Turn it on, and type `/canvas` in a chat.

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
