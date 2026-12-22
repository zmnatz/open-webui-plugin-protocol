# Stale Data Artifact

A minimal plugin with no code of its own: one artifact, `stale_data`, that lists sample stale data. It tests that a function installs its artifacts when you enable it.

The page shows three sample items. A function can replace them with `plugin_artifact_state("stale_data", {"items": [{"name": ..., "kind": ..., "age": ...}]})`. For how the runtime installs artifacts, see [the runtime](../../../docs/runtime.md#artifacts).

## Test

- `owpp check stale_data_artifact --strict` bundles it as `owpp deploy` does and checks it.
- `owpp test stale_data_artifact` runs `tests/` against the real Open-WebUI in process.
- On a live Open-WebUI:
  1. Deploy the plugin and enable the function.
  2. Open `/library/artifacts`. The list shows **Stale Data**.
  3. Open it. The page lists three sample items.
  4. Turn off `INSTALL_ARTIFACTS` in the function's valves and save. The artifact is gone.

## Deploy

- Function type: **filter**, generated for the plugin. It changes no chat.
- `owpp deploy --only stale_data_artifact --dry-run`, then without `--dry-run`. A single-plugin deploy never prunes.
