"""What `owpp test` runs: the chosen plugins' test folders (the upstream's too, when asked), what it
says about the rest, and the environment the tests run with.

It neither reads nor changes the process environment: the command applies the one planned here.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from .check import UnknownPlugin
from .manifest import plugin_folders, read_manifest
from .sources import Sources, is_plugin_source


def without_credentials(env: Mapping[str, str]) -> dict[str, str]:
    """`env` without what signs in to an instance (the OPEN_WEBUI_* variables)."""
    return {name: value for name, value in env.items() if not name.startswith("OPEN_WEBUI_")}


@dataclass(frozen=True)
class Plan:
    directory: Path
    paths: list[str]  # the tests/ folders pytest is given
    notes: list[str]
    env: dict[str, str]  # what the tests run with
    upstream: bool  # another repository's code runs: it gets no credentials, then or later

    def pytest_args(self, extra: Sequence[str]) -> list[str]:
        """pytest's arguments, with the command's own `extra` ones."""
        # importlib: every plugin may have its own tests/test_function.py without a name clash.
        # owpp itself is already imported (the command), so pytest cannot rewrite its asserts;
        # say nothing.
        args = [
            *self.paths,
            "--import-mode=importlib",
            "-W",
            "ignore::pytest.PytestAssertRewriteWarning",
            # Where the test fixtures keep what they read from git: this folder's project.
            "-o",
            f"owpp_plugins_dir={self.directory}",
            *extra,
        ]
        env = self.env
        if env.get("PYTEST_DISABLE_PLUGIN_AUTOLOAD"):
            args += ["-p", "owpp.testing.pytest_plugin"]
        return args


def plan(
    directory: Path,
    ids: Sequence[str],
    *,
    upstream: bool,
    env: Mapping[str, str],
    sources: Sources,
) -> Plan:
    """The test run for the plugins in `directory` (those in `ids`, else all of them). With
    `upstream`, a plugin taken whole from git runs its upstream's tests, from a scratch copy that
    lasts as long as `sources`."""
    folders = {f.name: f for f in plugin_folders(directory)}
    missing = [i for i in ids if i not in folders]
    if missing:
        raise UnknownPlugin(f"no plugin {', '.join(missing)} in {directory}")
    chosen = [folders[i] for i in ids] if ids else list(folders.values())
    paths = [str(f / "tests") for f in chosen if (f / "tests").is_dir()]
    notes: list[str] = []
    upstream_tested: set[str] = set()
    whole = [f for f in chosen if is_plugin_source(read_manifest(f))]
    runs_upstream = bool(upstream and whole)
    if runs_upstream:
        for f in whole:
            # A scratch copy: what they write must not change the folder that is bundled.
            tests = sources.resolve(f, scratch=True).root / "tests"
            if tests.is_dir():
                paths.append(str(tests))
                upstream_tested.add(f.name)
                notes.append(
                    f"{f.name}: running the upstream plugin's tests, from the pinned commit"
                )
    elif whole:
        notes.append(
            "taken whole from git, upstream tests not run (`owpp test --upstream` runs "
            f"them): {', '.join(f.name for f in whole)}"
        )
    untested = [
        f.name
        for f in chosen
        if not (f / "tests").is_dir() and f.name not in upstream_tested and f not in whole
    ]
    if untested:
        notes.append(f"no tests/ folder: {', '.join(untested)}")
    # This runs code from another repository: leave it nothing to sign in to an instance with.
    environment = without_credentials(env) if runs_upstream else dict(env)
    return Plan(directory, paths, notes, environment, runs_upstream)
