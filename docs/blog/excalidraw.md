# Give your model a whiteboard

Ask a model to explain how your services talk to each other and you get a wall of text. Or some ASCII boxes. Or a diagram in code that you have to paste somewhere else, and can't nudge around once it's there.

The [Excalidraw plugin](https://zmnatz.github.io/open-webui-plugin-protocol/examples/excalidraw/) gives the chat a real whiteboard instead. [Excalidraw](https://excalidraw.com/) is the open-source one with the hand-drawn look.

## How it works

Ask it to "draw how our auth flow works" and an actual Excalidraw editor opens in the side panel. Boxes, arrows, text, freehand. Each chat gets one shared drawing: the model draws on it, you drag things around, and the model can read what you changed before it touches it again.

It's one function with a tool tucked inside. The tool is what the model uses to show, read and change the drawing. The function serves the editor.

## What you get

- **Real diagrams** you can edit, not pictures you can only look at.
- **A two-way street.** You and the model work on the same drawing.
- **Live updates.** The model's changes show up in the editor on their own.
- **It sticks around.** The drawing is saved with the chat, so it's still there next week. Delete the chat and it's gone. No database or extra server needed.
- **Works with the tool sandbox**, on or off.

## What's new lately

If you tried an older version, here's what changed since 3.2.0:

- **No more polling.** The editor now hears about each change and updates right away.
- **Tool sandbox support.** It works with Open-WebUI's sandbox on or off.
- **Temporary chats** can be drawn in again.
- **Labels stay deleted.** A save from the editor no longer brings back a label the model removed.
- **Newer Open-WebUI versions** are happy with it now.

## Read this before you turn it on

The editor needs the **iframe Sandbox Allow Same Origin** setting. Without it, the panel just says "Sign in to Open-WebUI first."

Turn it on for everyone under **Admin Settings > General > Default Interface Settings**, or per user under **Settings > Interface**.

**It's not free, though.** The setting covers *every* artifact, not just this one. With it on, scripts in any HTML a model produces can get at your Open-WebUI session. Only do this if you trust what your models put in artifacts. If you already run Inline Visualizer, you've made this trade already.

## What it doesn't change

The plugin's pages need a signed-in user, and only someone who can write to a chat can open its editor. And if you're dragging things around while the model is drawing, your save won't wipe out what it just added.

By default your browser loads the editor's code from [esm.sh](https://esm.sh), a public CDN. If you'd rather not, you can [host those files yourself](https://zmnatz.github.io/open-webui-plugin-protocol/examples/excalidraw/) and point `EXCALIDRAW_ASSETS_URL` at them.

## What it isn't

It's not a whiteboard for your whole team: it's one drawing per chat. There's no version history to roll back to. And it doesn't run code.

It's an independent project, not affiliated with or endorsed by Open WebUI Inc. or Excalidraw.

## One install is standard in owpp

A tool, a function and a web page sounds like three things to set up. With [owpp](https://zmnatz.github.io/open-webui-plugin-protocol/) it's one, and that's how every plugin with a tool works: the function is the parent. Turn it on and the tool gets installed. Turn it off and the tool goes away.

You describe both in one file:

```yaml
# plugin.yaml
function:
  title: Excalidraw
  global: true
tool:
  id: excalidraw
  access: public
  sandbox: true
```

Pages that need a sign-in and data saved per chat are built into owpp too, so the plugin doesn't reinvent them. The [libraries docs](https://zmnatz.github.io/open-webui-plugin-protocol/libraries/) have the details.

## The valves

Just the one.

| Valve | Default | What it does |
| --- | --- | --- |
| `SESSION_TOKEN_HOURS` | `12` | How long an open editor stays signed in to the drawing. |

## Try it

You'll need Open-WebUI 0.10.0 or newer, a model that can call tools, and the setting above.

You **don't need owpp** to use this. It's a regular Open-WebUI function once it's built:

1. Download the [finished, single-file version](https://zmnatz.github.io/open-webui-plugin-protocol/examples/downloads/excalidraw.py). Don't use `function.py` from the repo, which won't run on its own.
2. In **Admin Panel > Functions**, create a new function with the id `excalidraw`, paste it in and save.
3. Turn it on, and switch on **Global** for it.

Check **Workspace > Tools**: the `excalidraw` tool should have shown up on its own. Then ask your model to draw something.

### Or deploy it with owpp

This is optional, but handy if you like your functions in git and updates that aren't copy and paste.

1. In your plugin repo, [set your instance URL and API key](https://zmnatz.github.io/open-webui-plugin-protocol/environment-variables/#the-instance).
2. Grab the plugin: `uvx owpp import https://github.com/zmnatz/open-webui-plugin-protocol/tree/main/examples/plugins/excalidraw`
3. Do a dry run: `uvx owpp deploy --only excalidraw --dry-run`
4. Looks good? Run it again without `--dry-run`. It turns on **Global** for you.

## Links

- [GitHub repository](https://github.com/zmnatz/open-webui-plugin-protocol)
- [Documentation](https://zmnatz.github.io/open-webui-plugin-protocol/)
- [Excalidraw plugin documentation](https://zmnatz.github.io/open-webui-plugin-protocol/examples/excalidraw/)
- [Source code of the plugin](https://github.com/zmnatz/open-webui-plugin-protocol/tree/main/examples/plugins/excalidraw)
- [Get started with owpp](https://zmnatz.github.io/open-webui-plugin-protocol/getting-started/)
- [Report a problem](https://github.com/zmnatz/open-webui-plugin-protocol/issues)
