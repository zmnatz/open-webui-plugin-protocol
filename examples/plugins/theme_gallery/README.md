# Theme Gallery

A Home widget and a page with the themes of [Theme Designer Pro](https://github.com/silentoplayz/theme-designer-pro-presets) by silentoplayz (G30). A click applies a theme to your own Open-WebUI, live. **Undo** takes it back.

The plugin holds no themes. It reads them from their repository, so a new version of the themes needs no new version of the plugin. It needs the Theme Designer Pro function, which saves the theme.

It shows a pattern that no other example has: **a sandboxed artifact page that asks the Open-WebUI page around it to act.**

| File | What it does |
| --- | --- |
| `function.py`, `sync()` | Reads the repository's `docs/catalog.json` into the artifact's state with `plugin_artifact_state()`. |
| `artifacts/gallery/` | Draws each theme from its colors in that state. A click posts the theme's id, and nothing else, to the Open-WebUI page. |
| `assets/loader.js` | Runs in the Open-WebUI page. It accepts the message only from this plugin's artifact, and asks the route for the theme. |
| `function.py`, the route | Reads the theme from the repository, and signs it for the signed-in user. |
| `assets/loader.js` | Opens Theme Designer Pro's designer in a hidden frame, which saves the theme. Its Launcher tool applies a theme from a chat in the same way. |

An artifact can also call a tool, but Open-WebUI asks the person before each call that changes something.

## Valves

| Valve | Default | What it does |
| --- | --- | --- |
| `SOURCE_URL` | the GitHub repository's raw files | Where the themes are, without the ref. |
| `SOURCE_REF` | a commit | The commit, tag or branch to read. |
| `DESIGNER_URL` | `/api/v1/theme-designer` | Must be the same as Theme Designer Pro's **Designer Url**. |
| `SYNC_INTERVAL_MINUTES` | 360 | How often it reads the catalog again. |

**Caution: a theme can hold a script that runs in the Open-WebUI page.** The default `SOURCE_REF` is a commit, so the themes cannot change until you change it. With `main`, each change in the repository reaches your users without a review.

## Limits

- Theme Designer Pro must have **Allow Personal Themes** on, which is its default. A click sets a personal theme, also for an admin.
- The previews are drawings in the theme's colors. They do not show its animation, gradient or CSS.
- Open-WebUI must reach the repository, for the catalog and for each click.
- The designer also saves each applied theme in the person's own Theme Designer Pro gallery.
- **Undo** works until the page reloads.
- The plugin uses Theme Designer Pro's `tdp-apply.v2.` token and `tdpChatTheme` messages (seen in 1.28.3). If a later version changes them, change `function.py` and `assets/loader.js`.

## Test

- `owpp check theme_gallery --strict` bundles it as `owpp deploy` does and checks it.
- `owpp test theme_gallery` runs `tests/` against the real Open-WebUI in process, with a stand-in for the repository.
- On a live Open-WebUI with Theme Designer Pro:
  1. Open **Library > Artifacts > Themes**. The page lists the themes.
  2. In its menu, choose **Add to Home**.
  3. On Home, click a theme. The page changes without a reload, and the theme has an outline.
  4. Click **Undo**. The earlier theme is back.
  5. Disable Theme Designer Pro and click a theme. The widget shows an error.

## Deploy

- Function type: **event**.
- `owpp deploy --only theme_gallery --dry-run`, then without `--dry-run`.
