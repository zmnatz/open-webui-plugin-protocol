# Theme Gallery

> **Legacy example.** [Theme Designer Pro](https://silentoplayz.github.io/theme-designer-pro-presets/) has this built in since version 1.33.0: a **Themes** widget of its own, by silentoplayz (G30), who also made all the themes. Thank you for the amazing work! This copy still shows how a sandboxed artifact page can ask the Open-WebUI page to act. owpp does not keep it current with Theme Designer Pro or with each Open-WebUI version, so its tests are skipped. To apply a theme with a click, use Theme Designer Pro.

A Home widget and a page with the themes of [Theme Designer Pro](https://github.com/silentoplayz/theme-designer-pro-presets) by silentoplayz (G30). A click applies a theme to your own Open-WebUI, live. **Undo** takes it back.

The plugin holds no themes. It reads them from their repository, or from a folder on the server, so a new version of the themes needs no new version of the plugin. It needs the Theme Designer Pro function, which saves the theme.

## Theme Designer Pro's own widget

The **Themes** widget of Theme Designer Pro is on from the start. With both functions, the Library lists two artifacts with the name **Themes**.

- Use the widget of Theme Designer Pro. You do not need this plugin.
- Only this plugin can keep the themes at a commit that you reviewed, or read them from your own repository or folder. Theme Designer Pro 1.33.0's widget always reads the `main` branch. To show one artifact only, turn off **Show Themes Widget** in Theme Designer Pro's valves.

## How it works

It shows a pattern that no other example has: **a sandboxed artifact page that asks the Open-WebUI page around it to act.**

| File | What it does |
| --- | --- |
| `function.py`, `sync()` | Reads `docs/catalog.json` from the repository or the folder into the artifact's state with `plugin_artifact_state()`. |
| `artifacts/gallery/` | Shows each theme from that state, with its picture or a drawing in its colors. A click posts the theme's id, and nothing else, to the Open-WebUI page. |
| `assets/loader.js` | Runs in the Open-WebUI page. It accepts the message only from this plugin's artifact, and asks the route for the theme. |
| `function.py`, the route | Reads the theme from the same place, and signs it for the signed-in user. |
| `assets/loader.js` | Opens Theme Designer Pro's designer in a hidden frame, which saves the theme. Its Launcher tool applies a theme from a chat in the same way. |

An artifact can also call a tool, but Open-WebUI asks the person before each call that changes something.

## Valves

| Valve | Default | What it does |
| --- | --- | --- |
| `SOURCE_URL` | the GitHub repository's raw files | Where the themes are, without the ref. |
| `SOURCE_REF` | a commit | The commit, tag or branch to read. |
| `SOURCE_DIR` | empty | A folder on the server to read the themes from, in place of the repository. |
| `DESIGNER_URL` | `/api/v1/theme-designer` | Must be the same as Theme Designer Pro's **Designer Url**. |
| `SYNC_INTERVAL_MINUTES` | 360 | How often it reads the catalog again. |

**Caution: a theme can hold a script that runs in the Open-WebUI page.** The default `SOURCE_REF` is a commit, so the themes cannot change until you change it. With `main`, each change in the repository reaches your users without a review.

## Themes from files

Set `SOURCE_DIR` to use your own themes, or to run without access to GitHub. The folder has the layout of the repository, so a clone of it works. The previews are then drawings, because a browser cannot read the folder:

```text
/themes                      SOURCE_DIR, a path in the Open-WebUI container
  docs/catalog.json          {"themes": [{"file", "name", "description", "modes"}, ...]}
  themes/<file>              a theme, in the format of the repository's themes
```

In `modes`, `dark` and `light` each need the theme's `h`, `c` and `l`; `hasFX` in `dark` marks an animated theme. Mount the folder into the container. After you change the catalog, save the function's valves to read it now, or wait for the next sync. A theme file is read at each click. The plugin then ignores `SOURCE_URL` and `SOURCE_REF`.

## Limits

- Theme Designer Pro must have **Allow Personal Themes** on, which is its default. A click sets a personal theme, also for an admin.
- The previews are Theme Designer Pro's pictures. Each person's browser loads them from `SOURCE_URL`, by default from GitHub. If you set `IFRAME_CSP` for Open-WebUI, allow that address in `img-src`.
- A theme without a picture, or with one that does not load, has a drawing in its colors. The drawing does not show the animation, gradient or CSS.
- Without `SOURCE_DIR`, Open-WebUI must reach the repository, for the catalog and for each click.
- The designer also saves each applied theme in the person's own Theme Designer Pro gallery.
- **Undo** works until the page reloads.
- The plugin uses Theme Designer Pro's `tdp-apply.v2.` token and `tdpChatTheme` messages (tested with 1.33.0). If a later version changes them, change `function.py` and `assets/loader.js`.

## Test

- `owpp check theme_gallery --strict` bundles it as `owpp deploy` does and checks it.
- `owpp test theme_gallery` skips `tests/`, because this is a legacy example. They run against the real Open-WebUI, in process, with a stand-in for the repository, once you delete the skip hook in `tests/conftest.py`.
- On a live Open-WebUI with Theme Designer Pro:
  1. Open **Library > Artifacts > Themes**. The page lists the themes with their pictures.
  2. In its menu, choose **Add to Home**.
  3. On Home, click a theme. The page changes without a reload, and the theme has an outline.
  4. Click **Undo**. The earlier theme is back.
  5. In light mode, click **ASCII Hallow's Eve**. The page is almost black, and its text is light.
  6. Disable Theme Designer Pro and click a theme. The widget shows an error.

## Deploy

- Function type: **event**.
- `owpp deploy --only theme_gallery --dry-run`, then without `--dry-run`.
