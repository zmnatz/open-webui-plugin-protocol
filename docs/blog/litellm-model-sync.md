# Stop renaming models by hand

2026-12-12

If you run Open-WebUI behind a [LiteLLM](https://docs.litellm.ai/) gateway, you've seen this: a model selector full of raw ids, with embedding models mixed in among the ones you can actually chat with. You can clean it up by hand, sure. Then someone adds a model to the gateway and you're doing it again.

The annoying part is that LiteLLM already knows all this stuff. Open-WebUI just never asks. So [LiteLLM Model Sync](https://zmnatz.github.io/open-webui-plugin-protocol/examples/litellm_model_sync/) does the asking for you.

## How it works

It's a small **event** function. It reads `/model/info` from your LiteLLM connections and writes what it finds into Open-WebUI's model configs. Connections that aren't LiteLLM get skipped.

It syncs when Open-WebUI starts, when you turn it on, and when you save its valves. After that, it runs every hour. Want it to stop? Just turn the function off.

## What you get

- **Real names** instead of ids.
- **Tags** for vendor and model family.
- **A tidier selector.** Embedding and transcription models are hidden, along with anything else you filter out. They're still enabled, just out of the way.
- **Vision support** that matches what the gateway says.
- **Compaction thresholds** set for you, at 80% of each model's max input tokens.
- **Models everyone can use**, not only admins.
- **No more chores.** New models show up properly named, and ones you remove from the gateway get cleaned up.

## It won't trample your stuff

Renamed a model yourself? It leaves it alone (unless you turn on `ADOPT_EXISTING`). Added your own tags? They stay. It only deletes configs it created, and if your gateway is down or returns nothing, it doesn't delete anything.

## Scheduled sync is standard in owpp

Keeping Open-WebUI in step with something else is a common job, so [owpp](https://zmnatz.github.io/open-webui-plugin-protocol/) has one standard way to do it: `PluginScheduledSync`. It's built in, it's what [mcpo Sync](https://zmnatz.github.io/open-webui-plugin-protocol/examples/mcpo_sync/) uses too, and new sync plugins from `owpp create` start with it.

A plugin says how often, and what "sync" means:

```yaml
# plugin.yaml
jobs:
  sync_every_minutes: ${LITELLM_SYNC_MINUTES:-60}
```

```python
class Event(PluginScheduledSync):
    class Valves(BaseModel):
        SYNC_INTERVAL_MINUTES: int = Field(default=plugin_sync_minutes())

    async def sync(self): ...  # ask the gateway, update the model configs
```

Every plugin built this way behaves the same:

- It syncs when Open-WebUI starts, when the function is turned on, and when you save valves.
- It repeats on your interval. With Redis, only one worker runs it, so multiple workers don't pile on.
- It stops by itself once the function is turned off.
- It gets an `owner` id to stamp on whatever it writes, so cleanup only touches its own stuff.

So once you know how one sync plugin behaves, you know them all. Want to write your own? The [jobs library docs](https://zmnatz.github.io/open-webui-plugin-protocol/libraries/#jobs) have the details.

## The valves

The defaults are pretty sensible, so you may not need to touch any of these.

### Syncing

| Valve | Default | What it does |
| --- | --- | --- |
| `SYNC_INTERVAL_MINUTES` | `60` | How often to sync. `0` means only at startup, on enable and on save. |
| `INCLUDE_CONNECTIONS` | empty | Only sync connections whose URL contains one of these (comma-separated). |
| `INFO_PATH` | `/model/info` | Where to find model info, relative to the connection URL minus `/v1`. |
| `REQUEST_TIMEOUT` | `15` | HTTP timeout, in seconds. |

You can also change the default interval with a `LITELLM_SYNC_MINUTES` environment variable on the Open-WebUI container.

### What gets written

| Valve | Default | What it does |
| --- | --- | --- |
| `SET_VISION` | `True` | Sets vision support from the gateway. |
| `TAG_VENDOR` | `True` | Tags the provider. |
| `TAG_FAMILY` | `True` | Tags the model family. |
| `TAG_CAPABILITIES` | `False` | Also tags vision, tools and reasoning. |
| `NATIVE_FUNCTION_CALLING` | `False` | Turns on native function calling for models with tool support. Heads up: this changes how tool calls work. |
| `SET_COMPACTION_THRESHOLD` | `True` | Sets `compact_token_threshold` from `max_input_tokens`. |
| `COMPACTION_THRESHOLD_RATIO` | `0.8` | How much of `max_input_tokens` to use (above 0, up to 1). |

### What shows up

| Valve | Default | What it does |
| --- | --- | --- |
| `HIDE_MODES` | `embedding,decisions,audio_transcription` | Hides these LiteLLM model modes. |
| `ALLOW_MODELS` | empty | If set, only matching models are shown. |
| `DENY_MODELS` | empty | Matching models are hidden. |

`ALLOW_MODELS` and `DENY_MODELS` take regular expressions, not wildcards. They ignore case and match anywhere in the model name (without the connection prefix). So `inkling|^test-` hides anything containing `inkling` or starting with `test-`. If a model matches both, deny wins. If you typo the expression, the sync logs an error and changes nothing.

### Ownership and access

| Valve | Default | What it does |
| --- | --- | --- |
| `PUBLIC_READ` | `True` | Lets all users see synced models. Other grants are kept. |
| `PRUNE_MISSING` | `True` | Cleans up models the gateway no longer returns. |
| `ADOPT_EXISTING` | `False` | Also overwrites configs you named yourself. |

**One thing to watch:** `PUBLIC_READ` is on by default, so everyone can see what gets synced. If some models should stay private, turn it off *before* the first sync. Turning it off later won't take the access back.

## Try it

You'll need Open-WebUI 0.14.0 or newer and a LiteLLM gateway connected as an OpenAI connection.

You **don't need owpp** to use this. It's a regular Open-WebUI function once it's built:

1. Get the finished, single-file version of the plugin (the community site one, not `function.py` from the repo, which won't run on its own).
2. In **Admin Panel > Functions**, create a new function, paste it in and save.
3. Turn it on.

Then open **Admin Settings > Models** and enjoy your nicely named models.

### Or deploy it with owpp

This is optional, but handy if you like your functions in git and updates that aren't copy and paste.

1. In your plugin repo, [set your instance URL and API key](https://zmnatz.github.io/open-webui-plugin-protocol/environment-variables/#the-instance).
2. Grab the plugin: `uvx owpp import https://github.com/zmnatz/open-webui-plugin-protocol/tree/main/examples/plugins/litellm_model_sync`
3. Do a dry run: `uvx owpp deploy --only litellm_model_sync --dry-run`
4. Looks good? Run it again without `--dry-run`.

## Links

- [GitHub repository](https://github.com/zmnatz/open-webui-plugin-protocol)
- [Documentation](https://zmnatz.github.io/open-webui-plugin-protocol/)
- [LiteLLM Model Sync documentation](https://zmnatz.github.io/open-webui-plugin-protocol/examples/litellm_model_sync/)
- [Source code of the plugin](https://github.com/zmnatz/open-webui-plugin-protocol/tree/main/examples/plugins/litellm_model_sync)
- [Get started with owpp](https://zmnatz.github.io/open-webui-plugin-protocol/getting-started/)
- [Report a problem](https://github.com/zmnatz/open-webui-plugin-protocol/issues)
