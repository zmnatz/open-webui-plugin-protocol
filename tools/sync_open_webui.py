"""Pin the Open-WebUI that `owpp test` and `owpp live` run (ADR 0004).

    python tools/sync_open_webui.py 0.13.6    # move the pin to v0.13.6
    python tools/sync_open_webui.py           # write the current pin's files again
    python tools/sync_open_webui.py --check   # fail if a file differs from upstream (CI)

From upstream at the tag it takes: the pure-Python wheel's URL and sha256 (PyPI), and from
GitHub `backend/requirements-slim.lock`, the list Open-WebUI builds its slim image from, and the
Python of that image (the Dockerfile's `FROM python:X.Y`), which the lock is compiled for. It
writes:

- src/owpp/testing/pin.py: the version, the wheel and its hash, the image's Python, and PYTHONS;
- pyproject.toml: `requires-python`, the range of PYTHONS below, and the `test` extra, every pin of
  the slim lock, with the lock's markers and that range as markers. When the slim lock pins `pydantic-monty` (the tool sandbox), owpp's own
  dependency on it takes that version, so `owpp check` loads tools in the same Monty;
- src/owpp/live/compose.yaml: the `-slim` image tag;
- .python-version, the image's Python, and ruff's `target-version`, the oldest of PYTHONS;
- src/owpp/open_webui_index.json: the names each module of the wheel defines, which `owpp check`
  resolves a plugin's `open_webui` imports against (owpp.open_webui_index). `--check` leaves it to
  tests/test_open_webui_index.py, which compares it with the wheel the tests download anyway.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PIN = ROOT / "src" / "owpp" / "testing" / "pin.py"
PYPROJECT = ROOT / "pyproject.toml"
COMPOSE = ROOT / "src" / "owpp" / "live" / "compose.yaml"
PYTHON_VERSION = ROOT / ".python-version"
INDEX = ROOT / "src" / "owpp" / "open_webui_index.json"

GITHUB = "https://raw.githubusercontent.com/open-webui/open-webui/v{version}/"
LOCK_URL = GITHUB + "backend/requirements-slim.lock"
DOCKERFILE_URL = GITHUB + "Dockerfile"
PYPI_URL = "https://pypi.org/pypi/open-webui/{version}/json"
RETRY_WAITS = (5, 15, 30, 60)  # seconds

# The Pythons owpp and its test harness run on, oldest first, with none left out between them. The
# image's Python must be one of them. CI runs the tests on each (.github/workflows/ci.yml).
PYTHONS = ("3.12", "3.13")

# What owpp test needs on top of Open-WebUI's own packages.
OWN = ['"pytest>=8"', '"pytest-xdist>=3.6"']  # -n auto: each worker starts its own Open-WebUI
BEGIN = "test = [  # tools/sync_open_webui.py writes this list: do not edit it by hand"
END = "]  # end of the test extra"


def fetch(url: str) -> bytes:
    """The file at `url`. Asks again when the server is busy (GitHub's raw files answer 503 now and
    then) or cannot be reached, but not when it says the file is not there."""
    for wait in (*RETRY_WAITS, None):
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                return response.read()
        except OSError as e:  # HTTPError and URLError are OSErrors
            busy = not isinstance(e, urllib.error.HTTPError) or e.code == 429 or e.code >= 500
            if wait is None or not busy:
                raise
            print(f"{url}: {e}; asking again in {wait}s", file=sys.stderr)
            time.sleep(wait)
    raise AssertionError("the last try returns or raises")


def current_version() -> str:
    match = re.search(r'^VERSION = "([^"]+)"', PIN.read_text(), re.M)
    if not match:
        sys.exit(f"{PIN}: no VERSION; give the version to pin")
    return match.group(1)


def image_python(dockerfile: str) -> str:
    """The X.Y of the slim image's `FROM python:X.Y-...` line."""
    found = set(re.findall(r"^FROM\s+(?:--\S+\s+)*python:(\d+\.\d+)", dockerfile, re.M))
    if len(found) != 1:
        sys.exit(f"the Dockerfile has no single python base image: {sorted(found)}")
    return found.pop()


def next_minor(python: str) -> str:
    major, minor = python.split(".")
    return f"{major}.{int(minor) + 1}"


def python_marker() -> str:
    """The marker of every pin of the `test` extra: the Pythons of PYTHONS."""
    return f"python_version >= '{PYTHONS[0]}' and python_version < '{next_minor(PYTHONS[-1])}'"


def lock_pins(lock: str) -> list[tuple[str, str]]:
    """(requirement, marker) for each package of a pip-compile lock, hashes left out."""
    pins = []
    for line in lock.splitlines():
        if not line or line[0] in " #-":
            continue
        requirement, _, marker = line.rstrip(" \\").partition(";")
        pins.append((requirement.strip(), marker.strip()))
    return pins


def extra(pins: list[tuple[str, str]], python: str) -> str:
    lines = [BEGIN, *(f"  {own}," for own in OWN)]
    for requirement, marker in pins:
        both = f"({marker}) and {python}" if marker else python
        lines.append(f'  "{requirement} ; {both}",')
    lines.append(END)
    return "\n".join(lines)


def full_requirements(requires_dist: list[str]) -> dict[str, str]:
    """{package: version} of the full package's own pins, extras left out."""
    out = {}
    for requirement in requires_dist:
        if "extra ==" in requirement:
            continue
        match = re.match(r"([A-Za-z0-9_.-]+)(?:\[[^\]]*\])?==([^;\s]+)", requirement)
        if match:
            out[match.group(1).lower().replace("_", "-")] = match.group(2)
    return dict(sorted(out.items()))


def with_monty(pyproject: str, pins: list[tuple[str, str]]) -> str:
    """pyproject.toml with owpp's `pydantic-monty` dependency at the lock's version. A lock
    without it (a release before the tool sandbox) leaves the dependency as it is."""
    for requirement, _ in pins:
        if requirement.startswith("pydantic-monty=="):
            return re.sub(
                r'^(dependencies = \[.*"pydantic-monty==)[^"]+(")',
                rf"\g<1>{requirement.partition('==')[2]}\g<2>",
                pyproject,
                count=1,
                flags=re.M,
            )
    return pyproject


def pin_module(version: str, wheel: dict, python: str, full: dict[str, str]) -> str:
    pins = "".join(f'    "{name}": "{v}",\n' for name, v in full.items())
    return f'''"""The Open-WebUI that `owpp test` runs. tools/sync_open_webui.py writes this file."""

VERSION = "{version}"
WHEEL_URL = "{wheel["url"]}"
WHEEL_SHA256 = "{wheel["digests"]["sha256"]}"
PYTHON = "{python}"  # the Python of the slim image
PYTHONS = ({", ".join(f'"{p}"' for p in PYTHONS)})  # the Pythons the test harness runs on

# The full package's own pins, which the harness names when a plugin needs one slim leaves out.
FULL_REQUIREMENTS = {{
{pins}}}
'''


def rendered(version: str) -> dict[Path, str]:
    release = json.loads(fetch(PYPI_URL.format(version=version)))
    wheels = [u for u in release["urls"] if u["filename"].endswith("-py3-none-any.whl")]
    if len(wheels) != 1:
        sys.exit(f"open-webui {version}: expected one py3-none-any wheel on PyPI")
    python = image_python(fetch(DOCKERFILE_URL.format(version=version)).decode())
    if python not in PYTHONS:
        sys.exit(f"the image runs Python {python}: add it to PYTHONS in {Path(__file__).name}")
    pins = lock_pins(fetch(LOCK_URL.format(version=version)).decode())

    pyproject = PYPROJECT.read_text()
    start, end = pyproject.find(BEGIN), pyproject.find(END)
    if start < 0 or end < start:
        sys.exit(f"{PYPROJECT}: no test extra between the markers")
    block = extra(pins, python_marker())
    pyproject = with_monty(pyproject[:start] + block + pyproject[end + len(END) :], pins)
    pyproject = re.sub(
        r'^requires-python = ".*"$',
        f'requires-python = ">={PYTHONS[0]},<{next_minor(PYTHONS[-1])}"',
        pyproject,
        count=1,
        flags=re.M,
    )
    pyproject = re.sub(
        r'^target-version = "py\d+"',
        f'target-version = "py{PYTHONS[0].replace(".", "")}"',
        pyproject,
        count=1,
        flags=re.M,
    )

    compose = re.sub(
        r"(ghcr\.io/open-webui/open-webui:v)[^\s-]+(-slim)",
        rf"\g<1>{version}\g<2>",
        COMPOSE.read_text(),
    )
    return {
        PIN: pin_module(
            version, wheels[0], python, full_requirements(release["info"]["requires_dist"])
        ),
        PYPROJECT: pyproject,
        COMPOSE: compose,
        PYTHON_VERSION: f"{python}\n",
    }


def index_file(version: str) -> str:
    """The index of the names in Open-WebUI `version`'s wheel (owpp.open_webui_index)."""
    sys.path.insert(0, str(ROOT / "src"))
    from owpp.open_webui_index import build_index, index_text

    release = json.loads(fetch(PYPI_URL.format(version=version)))
    (wheel,) = [u for u in release["urls"] if u["filename"].endswith("-py3-none-any.whl")]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "open_webui.whl"
        path.write_bytes(fetch(wheel["url"]))
        with zipfile.ZipFile(path) as archive:
            for member in archive.namelist():
                if member.startswith("open_webui/") and member.endswith(".py"):
                    archive.extract(member, tmp)
        return index_text(build_index(Path(tmp) / "open_webui"), version)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("version", nargs="?", help="the Open-WebUI version (default: the pin)")
    parser.add_argument("--check", action="store_true", help="fail if a file is out of date")
    args = parser.parse_args()
    version = args.version or current_version()
    stale = []
    for path, text in rendered(version).items():
        if (path.read_text() if path.exists() else None) != text:
            stale.append(path.relative_to(ROOT))
            if not args.check:
                path.write_text(text)
    if not args.check:
        text = index_file(version)
        if (INDEX.read_text() if INDEX.exists() else None) != text:
            stale.append(INDEX.relative_to(ROOT))
            INDEX.write_text(text)
    if args.check and stale:
        names = ", ".join(map(str, stale))
        print(
            f"out of date with Open-WebUI v{version}: {names}. Run: python tools/sync_open_webui.py"
        )
        return 1
    print(f"Open-WebUI v{version}: " + ("up to date" if not stale else f"wrote {len(stale)} files"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
