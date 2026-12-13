# Excalidraw changelog

## 3.4.1 (2026-12-13)

- With Open-WebUI's tool sandbox off, the model now gets the real result of each drawing call, a read included, and the calls of a `run_program` program (Programmatic Tool Calling) work. The plugin now sets `tool: {sandbox: auto}`: it installs the real tool while the sandbox is off, and the stub while it is on. With the sandbox on, nothing changes ([the tool sandbox](README.md#the-tool-sandbox)).
- The editor now opens when a coding agent calls `show_excalidraw` through Open-WebUI's MCP server. The filter used to miss the marker in the result, because the server wraps it in a list of text parts.
- With the tool sandbox on, the filter now finds a recorded drawing call inside the same list of text parts. When its outlet runs, it makes the call.
- An agent's reply runs no filter, so no editor opened. With the tool sandbox off, `show_excalidraw` now gives an agent the editor's block to put in its reply.

## 3.4.0 (2026-12-09)

- The editor no longer polls every 1.5 seconds. It listens to a stream of server-sent events and reads the drawing when a new version is announced ([changes reach the editor at once](README.md#changes-reach-the-editor-at-once)). Without Redis, the stream looks at the drawing once a second, so a change from another worker still arrives. This uses the new `pubsub` library.
- A save from an older version no longer brings back the label of a shape that the model removed since. The editor makes a label a text element of its own, and now that the editor hears of each change at once, it saves the converted drawing between the model's calls.

## 3.3.0 (2026-12-05)

- Works with Open-WebUI's tool sandbox (`ENABLE_TOOL_SANDBOX=true`), through `tool: {sandbox: true}`. Open-WebUI installs a stub of `tool.py` whose methods only answer that each call is recorded. The filter makes the calls with the real `tool.py`, in its new `request` hook and in its outlet (owpp's `tool_calls` library). The sandbox can be on or off.
- The stub's answer no longer reads as a failure: it says the call is recorded, not pending, and tells the model not to send it again.
- `tool.py` holds the real methods again, on the drawing code in shared.py.
- Drawing works in temporary chats again (ids `temporary:...`): before, the model read "not saved yet".

## 3.2.1 (2026-12-02)

- The filter's outlet is now async def: newer Open-WebUI requires it.
