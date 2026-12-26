# Stop typing tool servers into Open-WebUI

If you use [mcpo](https://github.com/open-webui/mcpo) to hook MCP servers up to Open-WebUI, you know the routine. Add a server to mcpo, then go to the admin settings and type it in again. Remove one, and you've got a dead entry to clean up. Change the API key, and you get to visit every single one.

mcpo already knows what it's serving. So [mcpo Sync](https://zmnatz.github.io/open-webui-plugin-protocol/examples/mcpo_sync/) asks it and fills in Open-WebUI for you.

## How it works

It's a small **event** function. It reads the server list from mcpo and saves each server as an OpenAPI tool server in Open-WebUI.

It syncs when Open-WebUI starts, when you turn it on, and when you save its valves. After that, it runs every hour. Want it to stop? Just turn the function off.

## What you get

- **No retyping.** Servers you add to mcpo show up on their own.
- **No dead entries.** Servers you remove from mcpo get cleaned up.
- **One place for the key.** Set it once and every server gets it.
- **You pick who gets what.** Everyone can use a synced server by default. List the ones that shouldn't be public, like `portainer|homeassistant`, in one valve and they're admin-only. Want to share one with a group? Add the group to it in Open-WebUI's connection settings and it sticks.
- **Per-user headers.** Send mcpo, or a proxy in front of it, the email or a personal key of whoever is calling.
- **Descriptions that say something.** Each server's own description comes along, so you can tell what it does.
- **Nicer names.** You can give each server another name or description, or switch it off, in the plugin's `config.yaml` (redeploy after you change it).

## It won't trample your stuff

It only cleans up entries it created, so tool servers you added by hand stay put. (One exception: if yours has the same id as a synced one, `mcpo-<server>`, it gets replaced.)

Same goes for the settings on the entries it did create. Turn a server off, filter its tools, add a header or a group, and the next sync leaves that alone. (Unless you've set the same thing in the plugin. Then the plugin wins.)

It doesn't panic when mcpo has a bad day, either. If mcpo is still starting, it waits and asks again. If one server fails to start, it keeps that server's entry and settings until it's back. If mcpo lists nothing at all, it leaves everything as it is.

One thing to know: these rules live in Open-WebUI. mcpo itself has one key for everything, so anyone who has that key and can reach mcpo can use every server. Want a tool gone for everybody? Put it in `disabledTools` in mcpo's own config and restart mcpo.

## Scheduled sync is standard in owpp

Keeping Open-WebUI in step with something else is a common job, so [owpp](https://zmnatz.github.io/open-webui-plugin-protocol/) has one standard way to do it: `PluginScheduledSync`. It's built in, it's what [LiteLLM Model Sync](https://zmnatz.github.io/open-webui-plugin-protocol/examples/litellm_model_sync/) uses too, and new sync plugins from `owpp create` start with it.

A plugin says how often, and what "sync" means:

```yaml
# plugin.yaml
jobs:
  sync_every_minutes: ${MCPO_SYNC_MINUTES:-60}
```

```python
class Event(PluginScheduledSync):
    class Valves(BaseModel):
        SYNC_INTERVAL_MINUTES: int = Field(default=plugin_sync_minutes())

    async def sync(self): ...  # ask mcpo, update the tool servers
```

Every plugin built this way behaves the same:

- It syncs when Open-WebUI starts, when the function is turned on, and when you save valves.
- It repeats on your interval. With Redis, only one worker runs it, so multiple workers don't pile on.
- It stops by itself once the function is turned off.
- It gets an `owner` id to stamp on whatever it writes, so cleanup only touches its own stuff.

So once you know how one sync plugin behaves, you know them all. Want to write your own? The [jobs library docs](https://zmnatz.github.io/open-webui-plugin-protocol/libraries/#jobs) have the details.

## The valves

Out of the box, you mostly just need the API key.

| Valve | Default | What it does |
| --- | --- | --- |
| `MCPO_BASE_URL` | `http://mcpo:8000` | Where mcpo lives. |
| `MCPO_API_KEY` | empty | Your mcpo API key. If empty, it uses the `MCPO_API_KEY` environment variable. |
| `INCLUDE_SERVERS` | empty | Only sync these servers (comma-separated). |
| `EXCLUDE_SERVERS` | empty | Skip these servers (comma-separated). |
| `NAME_SUFFIX` | `(mcpo)` | Text after each server name in the tool list. Empty adds none. |
| `PUBLIC_READ` | `True` | Let every user use a newly synced server. Off means admin-only. |
| `ALLOW_PUBLIC_SERVERS` | empty | Only make new servers public if their name matches this regular expression. |
| `DENY_PUBLIC_SERVERS` | empty | Never make servers public if their name matches this regular expression, even ones synced before. |
| `HEADERS` | empty | A JSON object of headers for every server. Can use Open-WebUI's per-user templates, like `{{USER_EMAIL}}`. |
| `PRUNE_MANAGED` | `True` | Remove synced servers that are gone from mcpo. |
| `SYNC_INTERVAL_MINUTES` | `60` | How often to sync. `0` means only at startup, on enable and on save. |
| `EMPTY_RETRY_SECONDS` | `30` | How long to wait before asking again when mcpo isn't up yet or lists nothing. `0` skips the retry. |
| `REQUEST_TIMEOUT` | `15` | HTTP timeout, in seconds. |

You can also change the default interval with an `MCPO_SYNC_MINUTES` environment variable on the Open-WebUI container.

## Try it

You'll need Open-WebUI 0.14.0 or newer and a running mcpo with an API key.

You **don't need owpp** to use this. It's a regular Open-WebUI function once it's built:

1. Get the finished, single-file version of the plugin (the community site one, not `function.py` from the repo, which won't run on its own).
2. In **Admin Panel > Functions**, create a new function, paste it in and save.
3. Turn it on. Set `MCPO_API_KEY` in the valves, unless the container already has it.

Then check **Admin Settings > Integrations**. Your tool servers should be waiting.

### Or deploy it with owpp

This is optional, but handy if you like your functions in git and updates that aren't copy and paste.

1. In your plugin repo, [set your instance URL and API key](https://zmnatz.github.io/open-webui-plugin-protocol/environment-variables/#the-instance).
2. Grab the plugin: `uvx owpp import https://github.com/zmnatz/open-webui-plugin-protocol/tree/main/examples/plugins/mcpo_sync`
3. Do a dry run: `uvx owpp deploy --only mcpo_sync --dry-run`
4. Looks good? Run it again without `--dry-run`. Set `MCPO_API_KEY` in the valves, unless the container already has it.

## Links

- [GitHub repository](https://github.com/zmnatz/open-webui-plugin-protocol)
- [Documentation](https://zmnatz.github.io/open-webui-plugin-protocol/)
- [mcpo Sync documentation](https://zmnatz.github.io/open-webui-plugin-protocol/examples/mcpo_sync/)
- [Source code of the plugin](https://github.com/zmnatz/open-webui-plugin-protocol/tree/main/examples/plugins/mcpo_sync)
- [Get started with owpp](https://zmnatz.github.io/open-webui-plugin-protocol/getting-started/)
- [Report a problem](https://github.com/zmnatz/open-webui-plugin-protocol/issues)
