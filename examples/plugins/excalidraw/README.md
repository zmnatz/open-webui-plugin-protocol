# Excalidraw

A shared Excalidraw drawing per chat, opened in the Artifacts side panel.

[Excalidraw](https://excalidraw.com/) is an open-source, browser-based whiteboard for sketching diagrams that look hand-drawn: boxes, arrows, text and freehand strokes, stored as a scene you can share or keep in the browser. The editor is published as a [React component](https://github.com/excalidraw/excalidraw) with [documentation](https://docs.excalidraw.com/); this plugin embeds it in Open-WebUI's Artifacts panel and keeps one scene per chat.

| File | What it is |
|---|---|
| `function.py` | The Filter: serves the editor at `/excalidraw/view/<chat_id>` (mounted with the `routes` library) and appends it to a reply in which `show_excalidraw` ran, so the panel opens. Its `request` hook makes the model's drawing calls (see [the tool sandbox](#the-tool-sandbox)). |
| `tool.py` | The Tool: the methods the model sees to show, read and change the drawing. Each one only answers that its call is waiting; the function makes the call. |
| `shared.py` | The function's: constants and the Scene: every change to a drawing, on top of the `chat_data` library (a drawing lives in its chat's metadata under `excalidraw`). An editor save made from an older version keeps what the model changed since. |
| `templates/viewer.html` | The editor page, embedded in the bundle and never served raw: `function.py` reads it with `plugin_template_text()` and renders it at `/excalidraw/view/<chat_id>` for a signed-in user who can write to the chat, filling in a short-lived token and the import map. |
| `static/` | Served by Open-WebUI at `/excalidraw/`: `elements.js` repairs model-written elements before the editor draws them. |
| `config.yaml` | `assets_url: ${EXCALIDRAW_ASSETS_URL:-}`: where the editor's files are, read from the Open-WebUI container's environment. Empty means esm.sh. |
| `self-host/` | A pinned build script that produces the editor's files for you to host yourself (see below). Not part of the deployed plugin. |

The function is global and is the parent of the tool: enabling it installs the `excalidraw` Tool (public), disabling or deleting it removes it. By default the editor's code (React, Excalidraw) loads from esm.sh in the user's browser; to run with nothing from the internet, [host it yourself](#self-hosting-the-editor).

Every route requires a signed-in user (the `routes` library). The editor page opens only for a user who can write to the chat (`chat_id: WritableChat`). Its API checks a short-lived token instead: it is tied to the chat and handed out only on that signed-in page load; there is no permanent link. The page itself needs the session, which inside the panel means the setting [below](#requirement-iframe-sandbox-allow-same-origin) ([libraries](../../../docs/libraries.md#pages-in-the-artifacts-panel-need-iframe-sandbox-allow-same-origin) explains why for any plugin).

Valve (Admin Panel > Functions > Excalidraw): `SESSION_TOKEN_HOURS`.

## The tool sandbox

With `ENABLE_TOOL_SANDBOX=true`, the tool runs in Open-WebUI's [tool sandbox](../../../docs/commands/check.md#tool-sandbox). There it cannot read or write the chat's metadata, where the drawing lives. The function is not sandboxed. So the work moves to the function, with the sandbox on or off:

1. The tool's methods keep their names and parameters. Each one returns `{"excalidraw_call": "pending"}` and nothing else. `tool: {sandbox: true}` in `plugin.yaml` bundles `tool.py` alone ([tools in the tool sandbox](../../../docs/plugin-format.md#tools-in-the-tool-sandbox)).
2. Before each call to the model, the filter's `request` hook finds the tool results that are this answer. It makes those calls in the order the model asked, in one change of the drawing. Then it gives the model the real results. It also finds a method that Open-WebUI renamed because another tool of the chat has a method with the same name.
3. The drawing records each call it made, under `excalidraw.calls`, so a call is never made twice. Open-WebUI sends every earlier tool result again in each round.
4. When the reply ends, the outlet writes the real results into the saved reply.

A call that the tool answered, but that the reply never made, is not made later. This happens when the user presses Stop before the model's next call. The drawing can have changed since then. From the next message, the model reads that the change was not applied.

These do not change:

- The editor saves its elements with the version that it started from. A save from an older version keeps the changes made since then (the rebase).
- The editor polls for changes and uses its short-lived token, as before.
- The editor opens in the Artifacts side panel.
- A temporary chat (id `local:...`) keeps its drawing in memory.

These limits apply:

- **Native function calling only.** In Open-WebUI's legacy (prompt-based) function calling, the tool results do not go through the `request` hook.
- **One process.** The drawing's lock (`plugin_chat_update`) covers one Open-WebUI process. With more than one worker or replica, an editor save and a model change at the same time can overwrite each other. Open-WebUI's own changes to a chat's folder status or priority rewrite the whole metadata, and can drop a change made at the same moment.
- **The record keeps 100 calls.** The browser keeps its copy of a reply with the tool's answers and can send it again, so the record outlives the reply. Past 100 calls, the oldest goes, but never one of the reply being written. The model can then read "not applied" for an old change that was in fact made.
- **An old read keeps only its version.** After a read's reply, the next drawing change shortens its record to "Read version N". From then on, the model reads that text for the old read.
- **A guided regeneration can make a stopped call.** With `regeneration_message_id`, Open-WebUI puts the reply it revises after the last user message. A call in that reply that Stop interrupted is then current, so the hook makes it. Normal regeneration, which starts before that reply, is not affected.
- **Continue can make a stopped call.** With `assistant_message_id`, Open-WebUI puts the reply that it continues after the last user message. A call in that reply that Stop interrupted is then current, so the hook makes it.
- **During the reply**, the tool-call display under the message shows the pending answer until the outlet saves the real result. After Stop, it keeps showing it.

## Requirement: iframe Sandbox Allow Same Origin

**On a default Open-WebUI the editor answers 401 ("Sign in to Open-WebUI first.") inside the panel.** The Artifacts panel is a sandboxed iframe. Unless the user's **iframe Sandbox Allow Same Origin** setting is on, the panel sends no cookies at all, so the editor page (not only its API) cannot tell who is signed in. Open-WebUI ships with the setting off (v0.13.4 and v0.13.5). Found on a real Open-WebUI by the [screenshot run](../../../docs/screenshots.md#what-it-found).

To make it work, turn the setting on:

- for everyone: **Admin Settings > General > Default Interface Settings**, or the container variable `DEFAULT_INTERFACE_SETTINGS='{"iframeSandboxAllowSameOrigin": true}'`. A user's own setting still wins;
- or for one user: **Settings > Interface > iframe Sandbox Allow Same Origin**.

**Know what it costs.** The setting applies to every artifact, not only this one. With it on, the script in any HTML a model produces runs with Open-WebUI's own origin, so it can read the sign-in token Open-WebUI keeps in the browser and call the API as that user. This is an Open-WebUI permission that no plugin can narrow. **Use this plugin only on an instance where you trust what the models put into artifacts.**

It is the same setting, and the same cost, as [Inline Visualizer](../inline_visualizer/README.md) (its upstream README says so too): an instance that already runs it for live rendering has already accepted it, and Excalidraw adds nothing to it.

The plugin keeps the requirement on purpose rather than working around it ([issue #6](https://github.com/zmnatz/open-webui-plugin-protocol/issues/6)). A token in the iframe's address would be written into the chat's stored HTML and would have expired by the time an old chat is reopened; a public page that asks the parent window for a credential needs Open-WebUI to answer, which it does not today.

## Self-hosting the editor

Out of the box the user's browser fetches the editor from [esm.sh](https://esm.sh), a public CDN: it needs internet access, trusts esm.sh to serve the code (there is no integrity check), and tells esm.sh the user's IP and the Open-WebUI origin. To load everything from a host you run instead, so the page needs nothing from the internet:

1. **Build** the files (needs [bun](https://bun.sh) and network access once; the versions are pinned in `self-host/package.json` and `bun.lock`):

   ```sh
   cd self-host && ./build.sh /srv/excalidraw-assets
   ```

   This writes `react.js`, `react-dom-client.js` and `excalidraw.js` (the three names the page's import map gives it), the code-split chunks they share and load on demand (React, languages, diagram conversion), `index.css` and Excalidraw's fonts, about 21 MB in all (mostly one CJK font, `fonts/Xiaolai`, which you can delete: those characters then use system fonts).

2. **Serve** that folder from any static web server, **with an `Access-Control-Allow-Origin: *` header**. The editor loads its modules and fonts from that server, another origin than Open-WebUI's, so the browser needs the header. For nginx:

   ```nginx
   location /excalidraw-assets/ {
       alias /srv/excalidraw-assets/;
       add_header Access-Control-Allow-Origin "*" always;
   }
   ```

3. **Tell the plugin** where it is, with an environment variable on the Open-WebUI container: `EXCALIDRAW_ASSETS_URL=https://static.example.com/excalidraw-assets` (or a path such as `/excalidraw-assets` if it is served from the same host). It is read when the plugin loads, not when it is deployed, and `owpp check excalidraw` lists it.

The page then contains no esm.sh at all. To check, open the editor with the browser's network tab showing, or block `esm.sh` and confirm it still loads. A value that is not a plain `http(s)://` URL or path (quotes, spaces, angle brackets) is ignored with a warning and the page falls back to esm.sh.

This host is outside Open-WebUI, so it is yours to keep up: its files are public (they are the editor's code, with nothing of anyone's in them), and to upgrade Excalidraw you change `EXCALIDRAW_VERSION` in `shared.py`, `REACT_VERSION` in `function.py`, and the versions in `self-host/package.json` together (a test checks they agree), rebuild, and replace the folder.

## Test

- `owpp check excalidraw` bundles it exactly as the deploy does, compiles it and lists names it uses but never defines (the function and any tool it embeds).
- `owpp bundle excalidraw out.py` writes the deployed code to read or diff.
- `owpp test excalidraw` runs `tests/` against the real Open-WebUI, in process (docs/testing.md).
- On a live Open-WebUI, with [iframe Sandbox Allow Same Origin](#requirement-iframe-sandbox-allow-same-origin) on: open a chat and ask the model to draw something: the editor opens in the Artifacts panel and edits survive a reload. With `EXCALIDRAW_ASSETS_URL` set, the network tab shows every file coming from your host.
- With `ENABLE_TOOL_SANDBOX=true`, the same steps give the same drawing. Open the tool call under the reply: its result has the drawing's version, not a pending call.

## Deploy

- Function type: **filter (global)**.
- `owpp deploy --only excalidraw --dry-run`, then without `--dry-run`. A single-plugin deploy never prunes.
