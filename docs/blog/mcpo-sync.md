# Stop typing tool servers into Open-WebUI

2026-12-12

If you use [mcpo](https://github.com/open-webui/mcpo) to hook MCP servers up to Open-WebUI, you know the routine. Add a server to mcpo, then go to the admin settings and type it in again. Remove one, and you've got a dead entry to clean up. Change the API key, and you get to visit every single one.

mcpo already knows what it's serving. So [mcpo Sync](../../examples/plugins/mcpo_sync/README.md) asks it and fills in Open-WebUI for you.

## How it works

It's a small **event** function. It reads the server list from mcpo and saves each server as an OpenAPI tool server in Open-WebUI.

It syncs when Open-WebUI starts, when you turn it on, and when you save its valves. After that, it runs every hour. Want it to stop? Just turn the function off.

## What you get

- **No retyping.** Servers you add to mcpo show up on their own.
- **No dead entries.** Servers you remove from mcpo get cleaned up.
- **One place for the key.** Set it once and every server gets it.
- **Nicer names.** You can give each server its own name and description, or switch it off, in the plugin's `config.yaml` (redeploy after you change it).

## It won't trample your stuff

It only cleans up entries it created, so tool servers you added by hand stay put. (One exception: if yours has the same id as a synced one, `mcpo-<server>`, it gets replaced.) And if mcpo is restarting and returns an empty list, it waits, asks again, and leaves everything alone if there's still nothing.

## The valves

Out of the box, you mostly just need the API key.

| Valve | Default | What it does |
| --- | --- | --- |
| `MCPO_BASE_URL` | `http://mcpo:8000` | Where mcpo lives. |
| `MCPO_API_KEY` | empty | Your mcpo API key. If empty, it uses the `MCPO_API_KEY` environment variable. |
| `INCLUDE_SERVERS` | empty | Only sync these servers (comma-separated). |
| `EXCLUDE_SERVERS` | empty | Skip these servers (comma-separated). |
| `PRUNE_MANAGED` | `True` | Remove synced servers that are gone from mcpo. |
| `SYNC_INTERVAL_MINUTES` | `60` | How often to sync. `0` means only at startup, on enable and on save. |
| `EMPTY_RETRY_SECONDS` | `30` | How long to wait before asking again after an empty list. `0` skips the retry. |
| `REQUEST_TIMEOUT` | `15` | HTTP timeout, in seconds. |

You can also change the default interval with an `MCPO_SYNC_MINUTES` environment variable on the Open-WebUI container.

## Try it

You'll need Open-WebUI 0.14.0 or newer and a running mcpo with an API key.

1. In your plugin repo, [set your instance URL and API key](../environment-variables.md#the-instance).
2. Grab the plugin: `uvx owpp import https://github.com/zmnatz/open-webui-plugin-protocol/tree/main/examples/plugins/mcpo_sync`
3. Do a dry run: `uvx owpp deploy --only mcpo_sync --dry-run`
4. Looks good? Run it again without `--dry-run`.
5. Set `MCPO_API_KEY` in the valves, unless the container already has it.

Then check **Admin Settings > Integrations**. Your tool servers should be waiting.

## Links

- [GitHub repository](https://github.com/zmnatz/open-webui-plugin-protocol)
- [Documentation](https://zmnatz.github.io/open-webui-plugin-protocol/)
- [mcpo Sync documentation](https://zmnatz.github.io/open-webui-plugin-protocol/examples/mcpo_sync/)
- [Source code of the plugin](https://github.com/zmnatz/open-webui-plugin-protocol/tree/main/examples/plugins/mcpo_sync)
- [Get started with owpp](https://zmnatz.github.io/open-webui-plugin-protocol/getting-started/)
- [Report a problem](https://github.com/zmnatz/open-webui-plugin-protocol/issues)
