"""Test plugins against the real Open-WebUI, in the test process (docs/testing.md).

    from owpp.testing import Harness

    with Harness() as owui:
        plugin = owui.load("plugins/my_plugin")
        owui.startup()

Under pytest the `owui` and `plugin` fixtures do this for you (owpp.testing.pytest_plugin),
and `owpp test` runs each plugin's tests/ folder. `plugin_source(path)` imports a plugin's files
as modules instead, for tests of their logic (owpp.testing.source). `Talk` is a chat in which the
model calls a tool, for a `sandbox: true` tool whose calls the function makes (owpp.testing.talk).
"""

from .harness import Harness, LoadedPlugin, LoadedTool, User, grants
from .talk import Talk

__all__ = [
    "Harness",
    "LoadedPlugin",
    "LoadedTool",
    "PluginSource",
    "Talk",
    "User",
    "grants",
    "plugin_folder",
    "plugin_source",
]


def plugin_folder(path):
    """The plugin folder (the nearest one with a plugin.yaml) that `path` is in."""
    from pathlib import Path

    path = Path(path).resolve()
    for folder in (path, *path.parents):
        if (folder / "plugin.yaml").is_file():
            return folder
    raise LookupError(f"{path} is not inside a plugin folder (no plugin.yaml above it)")


from .source import PluginSource, plugin_source  # noqa: E402  (it uses plugin_folder)
