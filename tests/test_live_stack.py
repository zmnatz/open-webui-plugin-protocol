"""The Docker stack `owpp live` runs (src/owpp/live/compose.yaml), and the one this repository's
screenshots and live suite layer on it (tools/screenshots/compose.yaml)."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import yaml

from owpp.live.stack import PINNED_IMAGE, Stack

ROOT = Path(__file__).resolve().parent.parent
OWPP_LIVE = ROOT / "src" / "owpp" / "live" / "compose.yaml"
STACK = ROOT / "tools" / "screenshots"


def image_default(image: str) -> str:
    """What a `${NAME:-ghcr.io/...:tag}` line runs with the variable unset: the default after `:-`."""
    return image.rpartition(":-")[2].removesuffix("}") if image.startswith("${") else image


def test_every_open_webui_it_starts_is_the_slim_image_at_a_pinned_version():
    """The slim image leaves out the bundled ML models (about 4.5 GB in the full one), which
    nothing here uses; a pinned version keeps every run on the one the protocol targets.
    `OWPP_LIVE_IMAGE` replaces the image for one run (src/owpp/live/compose.yaml), so the pin is
    the default of that variable. Name it in one file: the same version in two can go apart."""
    images = [
        image_default(service["image"])
        for compose in [OWPP_LIVE, *ROOT.glob("tools/**/compose*.y*ml")]
        for service in (yaml.safe_load(compose.read_text()).get("services") or {}).values()
        if "open-webui/open-webui" in service.get("image", "")
    ]
    assert images, "no Open-WebUI image line"
    for image in images:
        tag = image.rpartition(":")[2]
        assert tag.startswith("v") and tag.endswith("-slim"), image
    assert len(images) == 1, f"the pinned Open-WebUI image is named {len(images)} times"


def test_the_tool_sandbox_is_off_unless_the_person_running_it_sets_it():
    """Setting `OWPP_LIVE_TOOL_SANDBOX` turns Open-WebUI's tool sandbox on. A run without it, and a person's own `owpp live`, get it off.
    Only owpp's compose file names the image, so this one cannot pin a second version."""
    services = yaml.safe_load((STACK / "compose.yaml").read_text())["services"]
    assert "image" not in services["open-webui"]
    sandbox = services["open-webui"]["environment"]["ENABLE_TOOL_SANDBOX"]
    assert sandbox == "${OWPP_LIVE_TOOL_SANDBOX:-false}"


class Docker:
    """A stand-in for subprocess.run: records the `docker compose` subcommand of each call."""

    def __init__(self):
        self.calls: list[list[str]] = []

    def __call__(self, command, check=False, env=None, **_):
        self.calls.append(command[command.index("-f") + 2 :])
        return subprocess.CompletedProcess(command, 0)


def test_a_named_image_is_pulled_before_the_stack_starts_and_printed(tmp_path, capsys):
    """A tag such as `dev-slim` moves: without a pull, an old copy in Docker's cache would run,
    and a test could pass on an Open-WebUI that is not the newest. The run prints the image, so
    an OWPP_LIVE_IMAGE left in the shell shows."""
    docker = Docker()
    image = "ghcr.io/open-webui/open-webui:dev-slim"
    Stack(tmp_path, run=docker, env={"OWPP_LIVE_IMAGE": image}).up()
    assert docker.calls == [["pull", "open-webui"], ["up", "-d", "--wait"]]
    assert f"Open-WebUI image: {image} (OWPP_LIVE_IMAGE)" in capsys.readouterr().out


def test_the_pinned_image_is_printed_and_not_pulled_again(tmp_path, capsys):
    """The pinned tag never moves, so the copy in Docker's cache is the same image: `up` pulls it
    only when it is missing. The printed image is the default of owpp's compose file."""
    docker = Docker()
    Stack(tmp_path, run=docker, env={"OWPP_LIVE_IMAGE": ""}).up()
    assert docker.calls == [["up", "-d", "--wait"]]
    image = yaml.safe_load(OWPP_LIVE.read_text())["services"]["open-webui"]["image"]
    assert image_default(image) == PINNED_IMAGE
    assert capsys.readouterr().out == f"Open-WebUI image: {PINNED_IMAGE}\n"


def test_aimock_is_pinned_and_every_fixture_names_its_model():
    """aimock's list of models is the models its fixtures match on, so each fixture names one;
    and the image is pinned, so a new aimock never changes a run by itself."""
    services = yaml.safe_load(OWPP_LIVE.read_text())["services"]
    tag = services["aimock"]["image"].rpartition(":")[2]
    assert tag[:1].isdigit(), services["aimock"]["image"]
    for folder in (OWPP_LIVE.parent / "aimock", STACK / "aimock"):
        fixtures = json.loads((folder / "models.json").read_text())["fixtures"]
        assert fixtures and all(f["match"].get("model") for f in fixtures), folder


def test_the_gateway_describes_every_model_aimock_answers_as():
    """litellm_model_sync gives a model its read grant from the gateway's /model/info; a model
    missing there cannot be used by a user who is not an admin ("Model not found")."""
    fixtures = json.loads((STACK / "aimock" / "models.json").read_text())["fixtures"]
    answered = {f["match"]["model"] for f in fixtures}
    listed = {
        m["id"] for m in json.loads((STACK / "gateway" / "v1" / "models").read_text())["data"]
    }
    info = json.loads((STACK / "gateway" / "model" / "info").read_text())["data"]
    described = {m["model_name"] for m in info}
    assert answered <= listed == described


def test_every_mcpo_server_the_root_lists_has_its_own_openapi_document():
    """mcpo_sync reads the servers from the root's description ("- [name](/name/docs)") and
    writes a tool server at <base>/<name>/openapi.json, so each listed one must be there."""
    root = json.loads((STACK / "mcpo" / "openapi.json").read_text())
    names = re.findall(r"\[([^\]]+)\]\(/([^)/]+)/docs\)", root["info"]["description"])
    assert names
    for _, route in names:
        assert json.loads((STACK / "mcpo" / route / "openapi.json").read_text())["paths"]
