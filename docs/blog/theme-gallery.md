# Change your Open-WebUI theme with one click

[Theme Designer Pro](https://github.com/silentoplayz/theme-designer-pro-presets) by silentoplayz can make Open-WebUI look like almost anything. Koi ponds, old amber terminals, slow-moving nebulas. It comes with a whole catalog of ready-made themes.

But trying them on takes a few steps. You open the designer, find a theme, import it, and go back to see how it looks. Do that a few times and you'll settle for the third one.

[Theme Gallery](https://zmnatz.github.io/open-webui-plugin-protocol/examples/theme_gallery/) puts the catalog on your Home screen. Click a theme and you're wearing it.

**You need Theme Designer Pro installed first.** Theme Gallery is an add-on for it, not a replacement. Without it you can still browse the themes, but clicking one just gives you an error.

**Update: you probably don't need this one anymore.** Since version 1.33.0, [Theme Designer Pro](https://silentoplayz.github.io/theme-designer-pro-presets/) comes with a Themes widget of its own. Use that! All the credit goes to silentoplayz for the amazing work, on the designer and on the themes.

Theme Gallery is now a legacy example. It's still here to read and learn from, but it doesn't get updates or tests anymore, so a new version of Open-WebUI or Theme Designer Pro can break it. The one thing it adds is a choice of where the themes come from: a commit you've looked at, your own repository, or a folder on your server. If you run both, turn off **Show Themes Widget** in Theme Designer Pro, or you'll see two artifacts called Themes.

## How it works

It's a small **event** function that works alongside Theme Designer Pro. It reads the list of themes from Theme Designer Pro's GitHub repository and shows them in a Home widget, and on a page of their own with a search box.

When you click one, the function fetches that theme and hands it to Theme Designer Pro, which saves it as your personal theme. So the designer still does the real work. This is just a much shorter path to it.

There are no themes inside the plugin. Point it at a newer version of the repository and the new ones show up, with no plugin update.

## What you get

- **One click, no reload.** The page changes while you look at it.
- **Undo.** Don't like it? Your previous theme is one click away.
- **A picture of each theme**, light or dark to match the mode you're in.
- **Search**, on the full page. It knows categories too: try "scenic" or "retro".
- **Your own themes, too.** Point it at a folder on your server and it reads that instead of GitHub.

## What it doesn't change

A click only changes *your* theme. Nobody else sees a difference, even if you're an admin.

A few other things to know:

- **The pictures come from GitHub**, loaded by each person's browser. If one can't load, or your themes come from a folder, you get a little drawing in the theme's colors instead.
- **Undo lasts until you reload the page.** After that, pick another theme, or change it in the designer.
- **Your picks pile up a bit.** Theme Designer Pro also saves each theme you try in your own gallery there.

## Read this before you follow `main`

A theme can include a script. That's how the animated ones work, and that script runs in your Open-WebUI page.

So by default the gallery reads one fixed commit of the repository. Nothing in it can change until you say so. You can set `SOURCE_REF` to `main` to always get the latest themes, but then every change made there reaches your users without anyone looking at it first.

## Installing the artifact for you is standard in owpp

Open-WebUI has artifacts: small pages you can open from the Library or pin to Home. With [owpp](https://zmnatz.github.io/open-webui-plugin-protocol/), a function can bring its own. Put the page in a folder, and name it in one file:

```yaml
# plugin.yaml
artifacts:
  gallery:
    title: Themes
    access: public
jobs:
  sync_every_minutes: 360
```

**The function installs the artifact for you.** There's no page to create, no HTML to paste and nothing to share by hand. Turn the function on and the artifact is in everyone's Library. Update the function and the artifact updates too. Turn it off and the artifact goes away. Add a `widget.html` next to `index.html` and it works as a Home widget too.

The function can also send data to the page, and every open copy updates by itself:

```python
class Event(PluginScheduledSync):
    async def sync(self):
        themes = ...  # read the catalog
        await plugin_artifact_state("gallery", {"themes": themes})
```

The page picks it up with `openwebui.watch("themes", show)`. No polling, and no API to write.

There's one catch. An artifact runs in a sandbox, so it can't touch the page around it, and that's a good thing. The gallery gets by with asking: it posts the id of the theme you clicked, and nothing else. A small script in the Open-WebUI page checks that the message really came from this plugin's artifact, then does the rest. If you want to build something similar, [the source](https://github.com/zmnatz/open-webui-plugin-protocol/tree/main/examples/legacy/theme_gallery) is short.

## The valves

The defaults work as they are.

| Valve | Default | What it does |
| --- | --- | --- |
| `SOURCE_URL` | the GitHub repository's raw files | Where the themes are, without the version. |
| `SOURCE_REF` | a fixed commit | The commit, tag or branch to read. |
| `SOURCE_DIR` | empty | A folder on the server to read instead of GitHub. It needs the same layout as the repository, so a clone works. |
| `DESIGNER_URL` | `/api/v1/theme-designer` | Where Theme Designer Pro lives. Only change it if you changed its **Designer Url**. |
| `SYNC_INTERVAL_MINUTES` | `360` | How often to read the list again. `0` means only at startup, on enable and on save. |

## Try it

You'll need:

- **[Theme Designer Pro](https://github.com/silentoplayz/theme-designer-pro-presets#-install), installed and turned on.** Theme Gallery doesn't install it for you. Leave its **Allow Personal Themes** valve on (it is by default).
- Open-WebUI 0.14.1 or newer.
- A server that can reach GitHub, unless you use a folder.

You **don't need owpp** to use this. It's a regular Open-WebUI function once it's built:

1. Download the [finished, single-file version](https://zmnatz.github.io/open-webui-plugin-protocol/examples/downloads/theme_gallery.py). Don't use `function.py` from the repo, which won't run on its own.
2. In **Admin Panel > Functions**, create a new function with the id `theme_gallery`, paste it in and save.
3. Turn it on, then reload the page.

Now open **Library > Artifacts > Themes**, and choose **Add to Home** in its menu. Everyone adds it to their own Home, so tell your users it's there.

### Or deploy it with owpp

This is optional, but handy if you like your functions in git and updates that aren't copy and paste.

1. In your plugin repo, [set your instance URL and API key](https://zmnatz.github.io/open-webui-plugin-protocol/environment-variables/#the-instance).
2. Grab the plugin: `uvx owpp import https://github.com/zmnatz/open-webui-plugin-protocol/tree/main/examples/legacy/theme_gallery`
3. Do a dry run: `uvx owpp deploy --only theme_gallery --dry-run`
4. Looks good? Run it again without `--dry-run`.

## Links

- [GitHub repository](https://github.com/zmnatz/open-webui-plugin-protocol)
- [Documentation](https://zmnatz.github.io/open-webui-plugin-protocol/)
- [Theme Gallery documentation](https://zmnatz.github.io/open-webui-plugin-protocol/examples/theme_gallery/)
- [Source code of the plugin](https://github.com/zmnatz/open-webui-plugin-protocol/tree/main/examples/legacy/theme_gallery)
- [Theme Designer Pro](https://github.com/silentoplayz/theme-designer-pro-presets), which makes and applies the themes
- [Get started with owpp](https://zmnatz.github.io/open-webui-plugin-protocol/getting-started/)
- [Report a problem](https://github.com/zmnatz/open-webui-plugin-protocol/issues)
