"""The Open-WebUI pin (tools/sync_open_webui.py, ADR 0004): read offline. CI's `--check` compares
it with upstream."""

from __future__ import annotations

import importlib.util
import re
import tomllib
from pathlib import Path

from owpp.testing import pin

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("sync", ROOT / "tools" / "sync_open_webui.py")
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)

LOCK = """\
aiocache==0.12.3 \\
    --hash=sha256:aaa \\
    --hash=sha256:bbb
    # via -r requirements-slim.txt
colorama==0.4.6 ; sys_platform == 'win32' \\
    --hash=sha256:ccc
"""


def test_lock_pins_keep_each_requirement_and_its_marker_without_hashes():
    assert sync.lock_pins(LOCK) == [
        ("aiocache==0.12.3", ""),
        ("colorama==0.4.6", "sys_platform == 'win32'"),
    ]


def test_the_extra_adds_the_image_python_to_every_pin():
    block = sync.extra(sync.lock_pins(LOCK), "python_version == '3.12'")
    assert "\"aiocache==0.12.3 ; python_version == '3.12'\"," in block
    assert "\"colorama==0.4.6 ; (sys_platform == 'win32') and python_version == '3.12'\"," in block
    assert block.startswith(sync.BEGIN) and block.endswith(sync.END)


def test_owpp_runs_the_monty_of_the_lock_or_keeps_its_own():
    """Only owpp's own dependency takes the lock's `pydantic-monty`; a lock without it (a release
    before the tool sandbox) changes nothing."""
    pyproject = (
        'dependencies = ["PyYAML>=6.0", "pydantic-monty==1.6.0"]  # Monty\n'
        "test = [\n  \"pydantic-monty==1.7.0 ; python_version == '3.12'\",\n]\n"
    )
    synced = sync.with_monty(pyproject, [("pydantic-monty==1.7.0", "")])
    assert synced == pyproject.replace("monty==1.6.0", "monty==1.7.0")
    assert sync.with_monty(pyproject, sync.lock_pins(LOCK)) == pyproject


def test_image_python_is_the_dockerfile_python_base():
    dockerfile = (
        "FROM --platform=$BUILDPLATFORM node:22 AS build\nFROM python:3.12-slim-trixie AS base\n"
    )
    assert sync.image_python(dockerfile) == "3.12"


def test_the_live_stack_runs_the_pinned_version():
    compose = (ROOT / "src" / "owpp" / "live" / "compose.yaml").read_text()
    assert f"ghcr.io/open-webui/open-webui:v{pin.VERSION}-slim" in compose


def test_every_pin_of_the_test_extra_is_for_the_supported_pythons():
    extra = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["optional-dependencies"]
    pins = [r for r in extra["test"] if "==" in r]
    assert pins and all(r.endswith(sync.python_marker()) for r in pins)
    assert any(re.match(r"fastapi==", r) for r in pins)


def test_this_repository_runs_on_the_pinned_python():
    """.python-version is the image's Python and ruff's target the oldest supported one, as the
    sync script writes them."""
    assert pin.PYTHON in pin.PYTHONS and pin.PYTHONS == sync.PYTHONS
    assert (ROOT / ".python-version").read_text().strip() == pin.PYTHON
    ruff = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["ruff"]
    assert ruff["target-version"] == "py" + pin.PYTHONS[0].replace(".", "")


def test_every_documented_test_command_names_the_pinned_python():
    """uv takes the newest Python it has unless told otherwise, and leaves out Open-WebUI's
    packages on any but the pinned one. So every command that installs `owpp[test]` says which
    Python, and a repository that adds it pins that Python first."""
    files = [ROOT / "README.md", *(ROOT / "docs").rglob("*.md"), *(ROOT / "skills").rglob("*.md")]
    found = 0
    for path in [*files, *(ROOT / "src" / "owpp").rglob("*.py")]:
        for line in path.read_text().splitlines():
            for command in re.findall(r"(?:uvx|uv tool install) [^`\n#]*owpp\[test\]", line):
                found += 1
                wanted = ("--python " + pin.PYTHON, "--python {pin.PYTHON}")
                assert any(w in command for w in wanted), f"{path.relative_to(ROOT)}: {command}"
    assert found > 15
    adopting = (ROOT / "docs" / "adopting.md").read_text()
    assert f"uv python pin {pin.PYTHON}" in adopting


def test_the_supported_pythons_are_a_range_without_gaps():
    """`requires-python` and the markers say only where the range starts and ends."""
    assert all(
        sync.next_minor(a) == b for a, b in zip(sync.PYTHONS, sync.PYTHONS[1:], strict=False)
    )
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    end = sync.next_minor(sync.PYTHONS[-1])
    assert project["requires-python"] == f">={sync.PYTHONS[0]},<{end}"
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    matrices = [re.findall(r"[\d.]+", found) for found in re.findall(r"python: \[(.+)\]", ci)]
    assert matrices == [list(sync.PYTHONS)] * 2  # owpp's tests, and the examples'
