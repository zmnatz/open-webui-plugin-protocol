# Excalidraw

A shared Excalidraw drawing per chat, opened in the Artifacts side panel.

> **Legacy example.** Open-WebUI v0.14.1 has shared canvases in Library > Canvas. The assistant can draw on a canvas, and people can edit it together. They do the work of this plugin. This copy still shows how to write a filter, a tool and a page with owpp. owpp does not keep it current with each Open-WebUI version, so its tests are skipped. Its screenshots were taken on Open-WebUI v0.14.0. For a drawing in a chat, use Open-WebUI's canvases.

[Excalidraw](https://excalidraw.com/) is an open-source, browser-based whiteboard for sketching diagrams that look hand-drawn: boxes, arrows, text and freehand strokes, stored as a scene you can share or keep in the browser. The editor is published as a [React component](https://github.com/excalidraw/excalidraw) with [documentation](https://docs.excalidraw.com/); this plugin embeds it in Open-WebUI's Artifacts panel and keeps one scene per chat.

| File | What it is |
|---|---|
| `function.py` | The Filter: serves the editor at `/excalidraw/view/<chat_id>` (mounted with the `routes` library) and appends it to a reply in which `show_excalidraw` ran, so the panel opens. Its `request` hook and outlet make the model's drawing calls (see [the tool sandbox](#the-tool-sandbox)). |
| `tool.py` | The Tool: the methods the model sees to show, read and change the drawing. The function runs them; Open-WebUI installs a stub of them. |
| `shared.py` | Constants and the Scene: every change to a drawing, on top of the `chat_data` library (a drawing lives in its chat's metadata under `excalidraw`), and the notice of each change. An editor save made from an older version keeps what the model changed since. |
| `templates/viewer.html` | The editor page, embedded in the bundle and never served raw: `function.py` reads it with `plugin_template_text()` and renders it at `/excalidraw/view/<chat_id>` for a signed-in user who can write to the chat, filling in a short-lived token and the import map. |
| `static/` | Served by Open-WebUI at `/excalidraw/`: `elements.js` repairs model-written elements before the editor draws them. |
| `config.yaml` | `assets_url: ${EXCALIDRAW_ASSETS_URL:-}`: where the editor's files are, read from the Open-WebUI container's environment. Empty means esm.sh. |
| `self-host/` | A pinned build script that produces the editor's files for you to host yourself (see below). Not part of the deployed plugin. |

The function is global and is the parent of the tool: enabling it installs the `excalidraw` Tool (public), disabling or deleting it removes it. By default the editor's code (React, Excalidraw) loads from esm.sh in the user's browser; to run with nothing from the internet, [host it yourself](#self-hosting-the-editor).

Every route requires a signed-in user (the `routes` library). The editor page opens only for a user who can write to the chat (`chat_id: WritableChat`). Its API checks a short-lived token instead: it is tied to the chat and handed out only on that signed-in page load; there is no permanent link. The page itself needs the session, which inside the panel means the setting [below](#requirement-iframe-sandbox-allow-same-origin) ([libraries](../../../docs/libraries.md#pages-in-the-preview-panel-need-iframe-sandbox-allow-same-origin) explains why for any plugin).

Valve (Admin Panel > Functions > Excalidraw): `SESSION_TOKEN_HOURS`.

## The tool sandbox

`plugin.yaml` sets `tool: {sandbox: auto}` ([`sandbox: auto`](../../../docs/plugin-format.md#sandbox-auto)). The tool that Open-WebUI installs depends on its `ENABLE_TOOL_SANDBOX` setting. The plugin checks it at each sync, so a change applies at the next chat message.

**The sandbox is off.** Open-WebUI installs the real `tool.py`. Its methods run in the server process, read and change the drawing, and give the model the real result. This includes the calls of a `run_program` program (Programmatic Tool Calling).

**The sandbox is on.** In Open-WebUI's [tool sandbox](../../../docs/commands/check.md#tool-sandbox), a tool cannot read or write the chat's metadata, where the drawing lives. So Open-WebUI installs a stub:

1. The stub of `tool.py` has methods that only answer that each call is recorded.
2. The filter's `request` hook makes those calls with the real `tool.py`, before the model reads the results. Its outlet saves the real results in the reply. owpp's [`tool_calls`](../../../docs/libraries.md#tool_calls) library does both, and records each call so that it is made once.

Each drawing call is one change of the drawing.

These do not change:

- The editor saves its elements with the version that it started from. A save from an older version keeps the changes made since then (the rebase).
- The editor uses its short-lived token, as before.
- The editor opens in the Artifacts side panel.
- A temporary chat keeps its drawing in memory.

These limits apply, besides [those of `tool_calls`](../../../docs/libraries.md#the-record-of-calls):

- **Open-WebUI's own writes.** Each change of the drawing goes through `plugin_chat_update`, which keeps a change from another worker or replica ([concurrent changes](../../../docs/libraries.md#concurrent-changes)). It does not protect the drawing from Open-WebUI itself. A change to a chat's folder status or priority rewrites the whole metadata, and can drop a change made at the same moment.
- **A large read is not kept.** After its reply, a read of a large drawing gives way to a short note in the record. From then on, the model reads that note for the old read.
- **`run_program` needs the sandbox off.** With the sandbox on, a program of Programmatic Tool Calling reads the stub's answer, and the function does not make its drawing calls ([limits of `tool_calls`](../../../docs/libraries.md#the-record-of-calls)).

## Changes reach the editor at once

The editor does not poll. Each change of the drawing sends a notice, and the editor reads the drawing once for each notice.

1. A change from the model, or a save from an editor, calls `plugin_publish` with the new version. This uses the [`pubsub`](../../../docs/libraries.md#pubsub) library.
2. The editor listens to `GET /excalidraw/api/scenes/<chat_id>/events` (server-sent events). It sends the same short-lived token as the other API calls.
3. The stream sends the drawing's version when it opens, and each new version after that. A `: keep-alive` line every 15 seconds stops a proxy from closing it.
4. For a new version, the editor reads the drawing. It waits while the user draws or a save is under way.

A notice reaches other workers and replicas only when Open-WebUI has Redis. Without Redis, each stream looks at the drawing once a second, so a change made on another worker still arrives. With Redis, it looks every 15 seconds, in case a notice was lost. The drawing stays in the chat. A notice holds only the version.

## Requirement: iframe Sandbox Allow Same Origin

**On a default Open-WebUI the editor answers 401 ("Sign in to Open-WebUI first.") inside the panel.** The Artifacts panel is a sandboxed iframe. Unless the user's **iframe Sandbox Allow Same Origin** setting is on, the panel sends no cookies at all, so the editor page (not only its API) cannot tell who is signed in. Open-WebUI ships with the setting off (v0.13.4 and v0.13.5). Found on a real Open-WebUI by the [screenshot run](../../../docs/screenshots.md#what-it-found).

To make it work, turn the setting on:

- for everyone: **Admin Settings > General > Default Interface Settings**, or the container variable `DEFAULT_INTERFACE_SETTINGS='{"iframeSandboxAllowSameOrigin": true}'`. A user's own setting still wins;
- or for one user: **Settings > Preferences > iframe Sandbox Allow Same Origin**.

**Know what it costs.** The setting applies to every artifact, not only this one. With it on, the script in any HTML a model produces runs with Open-WebUI's own origin, so it can read the sign-in token Open-WebUI keeps in the browser and call the API as that user. This is an Open-WebUI permission that no plugin can narrow. **Use this plugin only on an instance where you trust what the models put into artifacts.**

It is the same setting, and the same cost, as [Inline Visualizer](https://github.com/Classic298/open-webui-plugins/tree/main/inline-visualizer-v2) (its upstream README says so too): an instance that already runs it for live rendering has already accepted it, and Excalidraw adds nothing to it.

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
- `owpp test excalidraw` skips `tests/`, because this is a legacy example. They run against the real Open-WebUI, in process, once you delete the skip hook in `tests/conftest.py` (docs/testing.md).
- On a live Open-WebUI, with [iframe Sandbox Allow Same Origin](#requirement-iframe-sandbox-allow-same-origin) on: open a chat and ask the model to draw something: the editor opens in the Artifacts panel and edits survive a reload. With `EXCALIDRAW_ASSETS_URL` set, the network tab shows every file coming from your host.
- With `ENABLE_TOOL_SANDBOX=true`, the same steps give the same drawing. Open the tool call under the reply: its result has the drawing's version, not the stub's answer.

## Deploy

- Function type: **filter (global)**.
- `owpp deploy --only excalidraw --dry-run`, then without `--dry-run`. A single-plugin deploy never prunes.
