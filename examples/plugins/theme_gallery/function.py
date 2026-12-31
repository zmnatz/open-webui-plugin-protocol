# Theme Gallery: a Home widget that applies the themes of Theme Designer Pro.
#
# The plugin holds no themes. sync() reads the catalog from the themes' repository, or from a
# folder on the server, into the artifact's state, and the route reads one theme when a person picks it.
#
# The artifact runs in a sandbox with no session, so a click goes:
#   artifacts/gallery  posts a theme's id to the Open-WebUI page around it
#   assets/loader.js   checks that this plugin's artifact sent it, and asks the route below
#   the route          reads the theme, and signs it for the signed-in user
#   assets/loader.js   opens Theme Designer Pro's own designer out of sight, which saves the theme
#
# The signature and the hidden designer are how Theme Designer Pro's Launcher tool applies a theme
# from its chat cards ("tdp-apply.v2.").

import base64
import hashlib
import hmac
import json
import re
import time
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from owpp.lib import (
    PluginAssets,
    PluginScheduledSync,
    PluginUser,
    on,
    plugin_artifact_id,
    plugin_artifact_state,
    plugin_load_file,
    plugin_mount,
)

PREFIX = "/api/v1/theme-gallery"
TOKEN_PREFIX = "tdp-apply.v2."  # Theme Designer Pro's THEME_TOKEN_PREFIX
TOKEN_SECONDS = 3600  # Undo uses the token again
THEME_ID = re.compile(r"[a-z0-9_-]+")
CARD = re.compile(r"[A-Za-z0-9_-]+\.webp")
GRAY = re.compile(r"(--color-gray-\d+):\s*(#[0-9a-fA-F]{6})\s*;")
# A step of Open-WebUI's base scale in a theme's manual overrides, by its old or its new name.
STEP = re.compile(
    r"--(?:color-(white|black)|(?:color-gray|app-base)-(\d+)):\s*([^;{}!\n]+?)\s*(?:!\s*important\s*)?(?:;|$)",
    re.MULTILINE,
)
ENDS = {"white": "0", "black": "1000"}
# Wins over the designer's palette rule, and like that rule not over a person's own Theme Colors.
SCALE = ':root:root:root:not([style*="--app-bg"])'


async def fetch(url: str) -> bytes:
    """Not the json_fetch library: GitHub serves raw JSON files as text/plain."""
    import aiohttp

    timeout = aiohttp.ClientTimeout(total=20)
    async with (
        aiohttp.ClientSession(timeout=timeout, trust_env=True) as session,
        session.get(url) as response,
    ):
        response.raise_for_status()
        return await response.read()


def listed(catalog: dict, cards: str | None) -> list[dict]:
    """What the gallery shows of the repository's docs/catalog.json: no theme, only its colors, and
    the address of its picture under `cards`."""

    def look(mode: dict) -> dict:
        card = mode.get("card") or ""
        picture = {"card": cards + card} if cards and CARD.fullmatch(card) else {}
        return {**{k: mode[k] for k in ("h", "c", "l")}, **picture}

    themes = []
    for theme in catalog["themes"]:
        theme_id = theme["file"].removesuffix(".json")
        if not THEME_ID.fullmatch(theme_id):
            continue
        modes = theme["modes"]
        themes.append(
            {
                "id": theme_id,
                "name": theme["name"],
                "description": theme.get("description", ""),
                "category": theme.get("category", ""),
                "animated": bool(modes["dark"].get("hasFX")),
                **{m: look(modes[m]) for m in ("dark", "light")},
            }
        )
    return sorted(themes, key=lambda t: t["name"].casefold())


def scale(mode: str, manual: str, palette: bool) -> str:
    """The rule for the steps of the base scale that manual overrides set, as the designer makes it:
    with the palette on, only the two ends, and the page's own colors that follow them."""
    steps = {ENDS.get(end, step): value for end, step, value in STEP.findall(manual)}
    if palette:
        steps = {step: value for step, value in steps.items() if step in ENDS.values()}
    colors = {f"--app-base-{step}": value for step, value in steps.items()}
    if palette:
        dark = mode in ("dark", "oled")
        follow = {"--app-fg": "0"} if dark else {"--app-bg": "0", "--app-fg": "1000"}
        colors |= {name: steps[step] for name, step in follow.items() if step in steps}
    lines = "".join(f"{name}: {value} !important;\n" for name, value in colors.items())
    return f"{SCALE} {{\n{lines}}}\n" if lines else ""


def prepared(theme: dict) -> str:
    """The theme as the designer's apply takes it. Apply drops manual overrides (a theme from a
    chat has none), so the grays become palette overrides, which it keeps, and the rest CSS.
    Without its palette a mode has no palette overrides, so its grays are CSS too."""
    for mode in ("dark", "oled", "light", "her"):
        data = theme.get(mode) or {}
        manual = data.get("manualOverrides")
        if not manual or not data.get("manualOverridesEnabled"):
            continue
        palette = data.get("paletteEnabled") is not False
        data["overrides"] = {**(data.get("overrides") or {}), **dict(GRAY.findall(manual))}
        rest = GRAY.sub("", manual).strip()
        own = (f":root {{\n{rest}\n}}\n" if rest else "") + scale(mode, manual, palette)
        if own:
            css = data.get("customCSS", "") if data.get("customCssEnabled") else ""
            data["customCSS"] = own + css
            data["customCssEnabled"] = True
    return json.dumps(theme, separators=(",", ":"), ensure_ascii=False)


def signed(user_id: str, sha: str) -> str:
    """The token that lets the designer apply this theme, for this user's own theme only."""
    from open_webui.env import WEBUI_SECRET_KEY

    if not WEBUI_SECRET_KEY:
        raise HTTPException(503, "Open WebUI has no WEBUI_SECRET_KEY, so it can't apply themes.")

    def b64(data: bytes) -> str:
        return base64.urlsafe_b64encode(data).decode().rstrip("=")

    expires = int(time.time()) + TOKEN_SECONDS
    payload = {"u": user_id, "x": expires, "s": "me", "h": sha, "m": "all"}
    body = TOKEN_PREFIX + b64(json.dumps(payload, separators=(",", ":")).encode())
    key = WEBUI_SECRET_KEY.encode()
    return f"{body}.{b64(hmac.new(key, body.encode(), hashlib.sha256).digest())}"


class Event(PluginAssets, PluginScheduledSync):
    class Valves(BaseModel):
        SOURCE_URL: str = Field(
            default="https://raw.githubusercontent.com/silentoplayz/theme-designer-pro-presets",
            description="Where the themes' repository serves its raw files, without the ref.",
        )
        SOURCE_REF: str = Field(
            default="490f9e9f23008464b8a1842bf75e9d24826d527c",
            description="Commit, tag or branch to read the themes from. A theme can hold a script that runs in the page, so a commit you reviewed is the safe choice; main follows the repository.",
        )
        SOURCE_DIR: str = Field(
            default="",
            description="A folder on the server to read the themes from, in place of the repository. It has the repository's layout: docs/catalog.json and themes/. Empty: read the repository.",
        )
        DESIGNER_URL: str = Field(
            default="/api/v1/theme-designer",
            description="Theme Designer Pro's Designer Url valve, the same value.",
        )

    def address(self, path: str) -> str:
        """Where the themes' repository serves a file."""
        ref = quote(self.valves.SOURCE_REF.strip(), safe="/")
        return f"{self.valves.SOURCE_URL.rstrip('/')}/{ref}/{path}"

    async def source(self, path: str) -> dict:
        """A JSON file of the themes' repository, or of the folder that stands in for it."""
        if folder := self.valves.SOURCE_DIR.strip():
            return await plugin_load_file(Path(folder) / path)
        return json.loads(await fetch(self.address(path)))

    def asset_vars(self) -> dict:  # __CONFIG__ in assets/loader.js
        return {"CONFIG": json.dumps({"api": PREFIX, "artifact": plugin_artifact_id("gallery")})}

    async def sync(self):
        """Read the catalog into the artifact's state. After an error the last list stays."""
        try:
            # Browsers load the pictures themselves. They can't read a folder on the server.
            cards = None if self.valves.SOURCE_DIR.strip() else self.address("docs/cards/")
            themes = listed(await self.source("docs/catalog.json"), cards)
        except Exception:
            await plugin_artifact_state("gallery", {"error": "The themes could not be loaded."})
            raise
        await plugin_artifact_state("gallery", {"themes": themes, "error": None})

    # The scheduled sync runs at function.enabling. The function is not active then, so on a first
    # enable its artifact does not exist yet, and there is nowhere to save the themes. It does not
    # run at function.updated: a new version, or one that replaces another plugin, has no themes.
    @on("function.enabled", "function.updated", own=True)
    async def installed(self):
        await self.sync()

    @on(
        "system.startup.completed",
        "function.enabling",
        "function.updated",
        "function.valves_updated",
        own=True,
    )
    async def mount(self, app):
        router = APIRouter()

        @router.get(PREFIX + "/themes/{theme_id}")
        async def get_theme(theme_id: str, user: PluginUser):
            if not THEME_ID.fullmatch(theme_id):
                raise HTTPException(404, "There is no such theme.")
            try:
                text = prepared(await self.source(f"themes/{theme_id}.json"))
            except Exception as error:
                raise HTTPException(502, "The theme could not be read.") from error
            sha = hashlib.sha256(text.encode()).hexdigest()
            designer = self.valves.DESIGNER_URL.rstrip("/")
            token = quote(signed(user.id, sha), safe="")
            return JSONResponse(
                {"sha": sha, "theme": text, "designer": f"{designer}?scope=me&apply={token}"},
                headers={"Cache-Control": "no-store"},
            )

        plugin_mount(app, router, PREFIX)
