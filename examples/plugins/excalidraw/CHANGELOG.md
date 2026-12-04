# Excalidraw changelog

## 3.3.0 (unreleased)

- Works with Open-WebUI's tool sandbox (`ENABLE_TOOL_SANDBOX=true`). The tool only answers that each call is waiting, and the filter's new `request` hook makes the call before the model reads the result. The tool is bundled alone (`tool: {sandbox: true}`), without shared.py, `chat_data` or the runtime.
- The drawing records the calls it made (`excalidraw.calls`, at most 100), so a call is made once. A call that the user stopped before it was made is not made later; the model reads that it was not applied. A read of an earlier reply keeps only its version.
- The outlet saves the real results in the reply, in place of the tool's answers.
- A drawing call is made when Open-WebUI renamed the method for a name clash with another tool (`excalidraw_show_excalidraw`, or a name over 64 characters shortened with a hash).
- Drawing works in temporary chats again (ids `temporary:...`): before, the model read "not saved yet".

## 3.2.1 (2026-12-02)

- The filter's outlet is now async def: newer Open-WebUI requires it.
