# Tab Middle Close

Middle-click a tab in the Open-WebUI tab bar to close it, as in a browser. The main chat tab, which has no close button, is left alone. The app's own close runs, so its prompts for unsaved files and running terminals still appear.

A minimal example of the Shared Assets Protocol with the `assets/` folder: the plugin is `plugin.yaml` plus `assets/loader.js`. It has no `function.py`: owpp generates `class Event(PluginAssets)`, which publishes the script as this plugin's fragment of `/static/loader.js`.

| File | What it is |
| --- | --- |
| `assets/loader.js` | The page-side script: only the body, owpp adds the strict-mode `try/catch` wrapper. |
| `plugin.yaml` | The header. |

The script listens (in the capture phase, on `document`) for `auxclick` with button 1, finds the enclosing `[data-panel-tab]`, and clicks its close button. It also stops the middle `mousedown` default so autoscroll does not start. It uses structure, not the localised label, to find the button, so it works in any language. If a later Open-WebUI changes the tab bar markup, `closeButtonOf` is the one function to adjust.

## Test

- `owpp check tab_middle_close`
- `owpp bundle tab_middle_close out.py` writes the deployed code.
- Live: open a file or terminal tab, middle-click it: it closes. Middle-click the main chat tab: nothing happens. Disable the function and reload: the fragment is gone from `/static/loader.js`.

## Deploy

- Function type: **event**.
- `owpp deploy --only tab_middle_close --dry-run`, then without `--dry-run`.
