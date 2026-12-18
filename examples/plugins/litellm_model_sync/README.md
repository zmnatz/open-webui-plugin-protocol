# LiteLLM Model Sync

An **event** function that reads each [LiteLLM](https://docs.litellm.ai/) gateway's `/model/info` and writes what it learns into Open-WebUI's model configs. A gateway knows each model's friendly name, provider, family and capabilities; Open-WebUI only sees ids. After a sync:

- each model has the gateway's **display name**, and tags for its **vendor** and **family** (optionally its capabilities too);
- its **vision** capability is set as the gateway states it;
- **non-chat models** (embeddings, decision, transcription) are hidden from the model selector but stay enabled;
- models that your [allow and deny lists](#allow-and-deny-lists) filter out are hidden in the same way;
- every model with `max_input_tokens` gets a **Context Compaction Threshold** (`compact_token_threshold`) scaled by `COMPACTION_THRESHOLD_RATIO` (default `0.8`);
- every config it wrote has a **public read grant** (Open-WebUI's `user:*`), so users who are not admins can pick the model.

It walks the OpenAI connections configured in Open-WebUI, asks each one for `/model/info` (the connection URL minus `/v1`, with the connection's key) and skips any that are not LiteLLM. The config id is the one Open-WebUI gives the connection's model (`prefix.name`), so the config overrides it. The sync does not change the connections. Headers that you set on a connection stay, such as `{"X-User": "{{USER_EMAIL}}"}` or a key for each user from `{{user.variables.NAME}}`.

Like [mcpo Sync](../mcpo_sync), it uses the scheduled-sync pattern: `class Event(PluginScheduledSync)` from the `jobs` library runs `sync()` at startup, when the function is enabled or its valves are saved, and then every `SYNC_INTERVAL_MINUTES` (default 60, on one worker; 0 turns the repeat off). The valve's default comes from `LITELLM_SYNC_MINUTES` in the Open-WebUI container's environment (`jobs:` in `plugin.yaml`).

## Allow and deny lists

Some models on a gateway do not work in Open-WebUI, for example models that are only for coding tools. Two valves hide models:

- `DENY_MODELS` hides each model that it matches.
- `ALLOW_MODELS` hides each model that it does not match. An empty value hides nothing.

Each valve is one regular expression. The sync searches for it anywhere in the gateway's model name, without the connection's prefix, and ignores case. Use `|` between patterns, such as `inkling|^test-`. A wildcard such as `*inkling*` is not a regular expression. Write `inkling`.

The sync hides a model that matches both valves. A hidden model stays enabled. When you remove its pattern, the next sync shows it again. A model that you hid by hand stays hidden. When a valve is not a valid regular expression, the sync logs an error and changes nothing.

The lists do not hide a model config that you named, unless `ADOPT_EXISTING` is on.

**What it never touches.** It changes and deletes only configs it wrote (marked `managed_by` with this function's id), plus configs nobody named (still the raw id, which Open-WebUI creates when a model is merely toggled). A config someone renamed is left alone unless `ADOPT_EXISTING` is on. It prunes a config only when that config's own connection answered with models in this run, so a gateway that is down or returns nothing deletes nothing. Tags a person added are kept; only the ones it wrote are replaced. The gateway read is the `json_fetch` library's `plugin_fetch_json`, and which configs to write, keep and remove is the always-on `managed` library's `managed_plan` ([libraries](../../../docs/libraries.md)); what counts as its own, and when a source may be trusted, stay this example's rules.

Valves: `INFO_PATH`, `INCLUDE_CONNECTIONS`, `SET_VISION`, `TAG_VENDOR`, `TAG_FAMILY`, `TAG_CAPABILITIES`, `NATIVE_FUNCTION_CALLING` (off by default: it changes how tool calls are made), `SET_COMPACTION_THRESHOLD`, `COMPACTION_THRESHOLD_RATIO`, `PRUNE_MISSING`, `PUBLIC_READ`, `ADOPT_EXISTING`, `HIDE_MODES`, `ALLOW_MODELS`, `DENY_MODELS`, `REQUEST_TIMEOUT`, `SYNC_INTERVAL_MINUTES`.

**Moving from another sync.** Configs an earlier sync wrote carry its marker. Name it in `plugin.yaml` (`jobs: adopt_markers: [litellm-model-sync]`) and deploy: they are then updated, take this function's marker, and are pruned like its own ([plugin format](../../../docs/plugin-format.md#jobs)).

## Test

- `owpp check litellm_model_sync` bundles it exactly as the deploy does, compiles it and lists names it uses but never defines.
- `owpp bundle litellm_model_sync out.py` writes the deployed code to read or diff.
- `owpp test litellm_model_sync` runs `tests/` against the real Open-WebUI, in process, and a stand-in LiteLLM gateway ([testing](../../../docs/testing.md)).
- On a live Open-WebUI: with an OpenAI connection to a LiteLLM gateway, save the valves. The log shows `LiteLLM Model Sync: N model config(s) written, M removed`, Admin Settings > Models shows the display names and tags, and a user who is not an admin sees the models in the selector.
- Then set `DENY_MODELS` to part of one model's name and save. That model is gone from the selector. Empty the valve and save. The model is back.

## Deploy

- Function type: **event**.
- `owpp deploy --only litellm_model_sync --dry-run`, then without `--dry-run`. A single-plugin deploy never prunes.
