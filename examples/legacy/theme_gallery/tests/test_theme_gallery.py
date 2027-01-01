"""Theme Gallery on the test harness and a stand-in for the themes' repository on localhost.
Run with `owpp test theme_gallery`."""

import base64
import hashlib
import hmac
import json
import re
import shutil
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from owpp.lib import plugin_artifact_id
from owpp.testing import grants

API = "/api/v1/theme-gallery/themes/"
ARTIFACT = plugin_artifact_id("gallery", "theme_gallery")
COLORS = {"h": 200, "c": 30, "l": 18, "hasFX": False}


def entry(file, name, category=None, **dark):
    modes = {"dark": {**COLORS, **dark}, "light": COLORS, "oled": COLORS, "her": COLORS}
    theme = {"file": file, "name": name, "description": f"{name}.", "modes": modes}
    return {**theme, "category": category} if category else theme


TIDE_CARD = "tide-dark-0a1b2c3d.webp"
CATALOG = {
    "themes": [
        entry("tide.json", "Tide", "Nature", hasFX=True, card=TIDE_CARD),
        entry("ash.json", "Ash", card="../../secret.webp"),
    ]
}
TIDE = {
    "name": "Tide",
    "dark": {
        "manualOverrides": "--color-gray-800: #112233;\n--color-white: #fbf6f2;",
        "manualOverridesEnabled": True,
        "customCSS": "a{}",
        "customCssEnabled": True,
    },
    "light": {"customCSS": "b{}", "customCssEnabled": True},
}


@pytest.fixture
def repository():
    """Raw files, served as GitHub does: JSON as text/plain."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            server.asked.append(self.path)
            body = server.files.get(self.path)
            self.send_response(404 if body is None else 200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.asked = []
    server.files = {"/v1/docs/catalog.json": CATALOG, "/v1/themes/tide.json": TIDE}
    server.url = f"http://127.0.0.1:{server.server_port}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def gallery(owui, plugin, repository):
    """The plugin, reading the stand-in repository at the ref v1."""
    owui.set_valves("theme_gallery", SOURCE_URL=repository.url, SOURCE_REF="v1")
    return plugin


def state(owui) -> dict:
    return owui.artifacts[ARTIFACT].state


def test_every_user_can_open_the_gallery_and_add_its_widget(owui, plugin):
    """The artifact has a page and a Home widget, and every signed-in user can read it.

    By hand: as a user who is not an admin, open Library > Artifacts > Themes. Its menu has Add to
    Home.
    """
    artifact = owui.artifacts[ARTIFACT]
    assert {"index.html", "widget.html"} <= {f["path"] for f in artifact.data["files"]}
    public = {"principal_type": "user", "principal_id": "*", "permission": "read"}
    assert public in grants(artifact)


def test_the_themes_come_from_the_repository(owui, gallery):
    """A sync puts the repository's catalog in the artifact's state: names, colors, and whether a
    theme is animated, sorted by name.

    By hand: open the gallery. It lists the themes of the repository's docs/catalog.json.
    """
    themes = state(owui)["themes"]
    assert [(t["id"], t["name"], t["animated"]) for t in themes] == [
        ("ash", "Ash", False),
        ("tide", "Tide", True),
    ]
    assert themes[0]["dark"] == {"h": 200, "c": 30, "l": 18}


def test_a_theme_has_its_picture_and_its_category(owui, gallery, repository):
    """The state has the address of a theme's picture for each mode, at the same ref as the theme,
    and its category for the search. A theme without them, or with a picture whose name is not a
    plain file name, is listed without them.

    By hand: open the gallery. The cards show pictures. Search for "scenic".
    """
    ash, tide = state(owui)["themes"]
    assert tide["dark"]["card"] == f"{repository.url}/v1/docs/cards/{TIDE_CARD}"
    assert "card" not in tide["light"]
    assert tide["category"] == "Nature"
    assert "card" not in ash["dark"]
    assert ash["category"] == ""


def test_the_themes_are_there_as_soon_as_it_is_enabled(owui, gallery):
    """Enabling the function installs a new artifact with the themes already in it, and does not
    wait for the next scheduled sync.

    By hand: disable the function and enable it. Open the gallery: it lists the themes.
    """
    owui.disable("theme_gallery")
    assert ARTIFACT not in owui.artifacts
    owui.enable("theme_gallery")
    assert len(state(owui)["themes"]) == 2


def test_an_update_reads_the_themes_again(owui, gallery, repository, plugin_dir, tmp_path):
    """Deploying the function again reads the catalog, and does not wait for the next scheduled
    sync.

    By hand: deploy a changed version of the plugin. The gallery lists the themes.
    """
    repository.files["/v1/docs/catalog.json"] = {"themes": [entry("new.json", "New")]}
    changed = shutil.copytree(plugin_dir, tmp_path / "theme_gallery")
    with open(changed / "function.py", "a") as code:  # a deploy skips a function that is the same
        code.write("\n# a new version\n")
    owui.update("theme_gallery", changed)
    assert [t["name"] for t in state(owui)["themes"]] == ["New"]


def test_the_themes_can_come_from_a_folder(owui, gallery, repository, tmp_path):
    """With SOURCE_DIR set, the catalog and the theme of a click are files in that folder, and the
    repository is not read, for pictures too. Without it, the gallery reads the repository again.

    By hand: put a clone of the repository on the server, set SOURCE_DIR to its path and save. The
    gallery lists the clone's themes, and a click applies one.
    """
    for path, data in {
        "docs/catalog.json": {"themes": [entry("mine.json", "Mine", card="mine.webp")]},
        "themes/mine.json": {"name": "Mine", "dark": {"h": 1}},
    }.items():
        (tmp_path / path).parent.mkdir()
        (tmp_path / path).write_text(json.dumps(data))
    repository.asked.clear()
    owui.set_valves("theme_gallery", SOURCE_DIR=str(tmp_path))
    assert [t["name"] for t in state(owui)["themes"]] == ["Mine"]
    assert "card" not in state(owui)["themes"][0]["dark"]
    response = owui.client(owui.admin).get(API + "mine")
    assert json.loads(response.json()["theme"])["name"] == "Mine"
    assert repository.asked == []

    owui.set_valves("theme_gallery", SOURCE_DIR="")
    assert [t["name"] for t in state(owui)["themes"]] == ["Ash", "Tide"]


def test_a_folder_without_a_catalog_keeps_the_last_themes(owui, gallery, tmp_path):
    """A SOURCE_DIR with no docs/catalog.json shows an error, and the last list stays.

    By hand: set SOURCE_DIR to a folder that does not exist. The gallery says that the themes could
    not be loaded, and still lists them.
    """
    owui.set_valves("theme_gallery", SOURCE_DIR=str(tmp_path / "missing"))
    assert state(owui)["error"]
    assert len(state(owui)["themes"]) == 2


def test_the_ref_valve_chooses_the_version(owui, gallery, repository):
    """SOURCE_REF names the commit, tag or branch that the themes are read from.

    By hand: set SOURCE_REF to main and save. The gallery lists the themes of the main branch,
    without a reload.
    """
    repository.files["/main/docs/catalog.json"] = {"themes": [entry("new.json", "New")]}
    owui.set_valves("theme_gallery", SOURCE_REF="main")
    assert [t["name"] for t in state(owui)["themes"]] == ["New"]


def test_a_failed_sync_keeps_the_last_list(owui, gallery):
    """When the repository does not answer, the gallery keeps its themes and the state has an
    error, which the page shows only when it has no themes. The next good sync clears it.

    By hand: set SOURCE_REF to a ref that does not exist and save. The gallery still lists the
    themes. Set it back.
    """
    owui.set_valves("theme_gallery", SOURCE_REF="gone")
    assert len(state(owui)["themes"]) == 2 and state(owui)["error"]
    owui.set_valves("theme_gallery", SOURCE_REF="v1")
    assert not state(owui).get("error")


def test_a_file_name_that_is_not_an_id_is_left_out(owui, gallery, repository):
    """A catalog entry whose file name is not a plain id is not listed.

    By hand: nothing to do; the repository has no such file.
    """
    repository.files["/v2/docs/catalog.json"] = {"themes": [entry("../x.json", "X")]}
    owui.set_valves("theme_gallery", SOURCE_REF="v2")
    assert state(owui)["themes"] == []


def test_a_theme_is_signed_for_the_person_who_picks_it(owui, gallery):
    """The route gives the theme, its SHA-256, and a designer link with a token for this user's
    own theme, signed as Theme Designer Pro's Launcher signs one.

    By hand: click a theme with the browser's network tab open. The answer's `designer` has
    scope=me.
    """
    from open_webui.env import WEBUI_SECRET_KEY

    ada = owui.add_user("Ada Lovelace")
    got = owui.client(ada).get(API + "tide")
    assert got.status_code == 200, got.text
    body = got.json()
    assert hashlib.sha256(body["theme"].encode()).hexdigest() == body["sha"]
    link, token = body["designer"].split("&apply=")
    assert link == "/api/v1/theme-designer?scope=me"
    signed, signature = token.rsplit(".", 1)
    payload = signed.removeprefix("tdp-apply.v2.")
    data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    assert (data["u"], data["s"], data["h"], data["m"]) == (ada.id, "me", body["sha"], "all")
    digest = hmac.new(WEBUI_SECRET_KEY.encode(), signed.encode(), hashlib.sha256).digest()
    assert base64.urlsafe_b64encode(digest).decode().rstrip("=") == signature


SCALE = ':root:root:root:not([style*="--app-bg"])'


def css_of(owui, repository, **modes) -> dict:
    """The custom CSS of each mode of a theme with these modes, as the route gives it."""
    repository.files["/v1/themes/own.json"] = {"name": "Own", **modes}
    theme = json.loads(owui.client(owui.admin).get(API + "own").json()["theme"])
    return {mode: theme[mode].get("customCSS", "") for mode in modes}


def test_manual_overrides_survive_the_designers_apply(owui, gallery):
    """The designer's apply drops a theme's manual overrides. Its grays become palette overrides,
    and the rest goes at the top of the custom CSS. A mode without them stays as it is.

    By hand: in light mode, apply ASCII Hallow's Eve. Its text is light on purple, not dark.
    """
    theme = json.loads(owui.client(owui.admin).get(API + "tide").json()["theme"])
    assert theme["dark"]["overrides"] == {"--color-gray-800": "#112233"}
    css = theme["dark"]["customCSS"]
    assert css.startswith(":root {\n--color-white: #fbf6f2;\n}\n") and css.endswith("\na{}")
    assert theme["light"] == TIDE["light"]


def test_a_themes_white_and_black_win_over_the_designers_palette(owui, gallery, repository):
    """The designer writes the two ends of Open-WebUI's base scale as !important, so the theme's
    own are too, by their old and their new names. The page's background and text follow them:
    in dark modes only the text, whose background is a gray. A person's own Theme Colors still win.

    By hand: apply ASCII Hallow's Eve, then Chalk, in light mode. The page is almost black, then
    a warm white.
    """
    old = {"manualOverrides": "--color-white: #010101;\n--color-black: #fefefe;"}
    new = {"manualOverrides": "--app-base-0: #020202;\n--app-base-1000: #fdfdfd"}
    on = {"manualOverridesEnabled": True}
    css = css_of(owui, repository, light={**old, **on}, dark={**new, **on})
    assert (
        f"{SCALE} {{\n--app-base-0: #010101 !important;\n--app-base-1000: #fefefe !important;\n"
        "--app-bg: #010101 !important;\n--app-fg: #fefefe !important;\n}" in css["light"]
    )
    assert (
        f"{SCALE} {{\n--app-base-0: #020202 !important;\n--app-base-1000: #fdfdfd !important;\n"
        "--app-fg: #020202 !important;\n}" in css["dark"]
    )


def test_a_theme_without_a_palette_keeps_its_own_grays(owui, gallery, repository):
    """With the palette off, the designer ignores palette overrides. The grays of the manual
    overrides go to the custom CSS then, as steps of the base scale.

    By hand: nothing to do; the repository has no such theme.
    """
    grays = {"manualOverrides": "--color-gray-100: #eeeeee;", "manualOverridesEnabled": True}
    css = css_of(owui, repository, light={**grays, "paletteEnabled": False})
    assert f"{SCALE} {{\n--app-base-100: #eeeeee !important;\n}}" in css["light"]


def test_manual_overrides_that_are_off_stay_off(owui, gallery, repository):
    """Manual overrides that the theme has switched off change nothing.

    By hand: nothing to do; the repository has no such theme.
    """
    off = {"manualOverrides": "--color-white: #010101;", "manualOverridesEnabled": False}
    assert css_of(owui, repository, light=off) == {"light": ""}


def test_the_designer_url_valve_moves_the_link(owui, gallery):
    """DESIGNER_URL is where the link points.

    By hand: change Theme Designer Pro's Designer Url and this valve to the same new path. A click
    still applies a theme.
    """
    owui.set_valves("theme_gallery", DESIGNER_URL="/themes/")
    body = owui.client(owui.admin).get(API + "tide").json()
    assert body["designer"].startswith("/themes?scope=me&apply=")


def test_a_theme_that_cannot_be_read_is_an_error(owui, gallery, repository):
    """A name that is not an id is 404 and is never requested; a theme the repository does not
    have is 502.

    By hand: open /api/v1/theme-gallery/themes/nope: "The theme could not be read."
    """
    client = owui.client(owui.admin)
    repository.asked.clear()
    assert client.get(API + "a.b").status_code == 404
    assert repository.asked == []
    assert client.get(API + "nope").status_code == 502


def test_a_theme_needs_a_session(owui, gallery):
    """Signed out, the route answers 401.

    By hand: open /api/v1/theme-gallery/themes/obsidian in a private window: the sign-in page.
    """
    assert owui.client().get(API + "tide").status_code == 401


def test_the_page_script_accepts_only_this_plugins_artifact(owui, gallery):
    """The script in /static/loader.js is given the artifact's id, which it compares with the
    artifact that sent a message.

    By hand: ask the model for an HTML page that runs parent.parent.postMessage({themeGallery:
    {id: 1, action: "apply", theme: "ruby"}}, "*"). The theme does not change.
    """
    script = owui.client().get("/static/loader.js").text
    config = json.loads(re.search(r"var CFG = (\{[^\n]*theme-gallery[^\n]*\});", script)[1])
    assert config == {"api": "/api/v1/theme-gallery", "artifact": ARTIFACT}
