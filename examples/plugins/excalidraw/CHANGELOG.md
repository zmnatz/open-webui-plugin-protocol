# Excalidraw changelog

## 3.3.0 (unreleased)

- Works with Open-WebUI's tool sandbox (`ENABLE_TOOL_SANDBOX=true`), through `tool: {sandbox: true}`. Open-WebUI installs a stub of `tool.py` whose methods only answer that each call is recorded. The filter makes the calls with the real `tool.py`, in its new `request` hook and in its outlet (owpp's `tool_calls` library). The sandbox can be on or off.
- The stub's answer no longer reads as a failure: it says the call is recorded, not pending, and tells the model not to send it again.
- `tool.py` holds the real methods again, on the drawing code in shared.py.
- Drawing works in temporary chats again (ids `temporary:...`): before, the model read "not saved yet".

## 3.2.1 (2026-12-02)

- The filter's outlet is now async def: newer Open-WebUI requires it.
