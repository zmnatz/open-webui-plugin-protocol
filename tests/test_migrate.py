"""`owpp migrate`: bringing a plugin.yaml written for an older protocol up to the current one."""

from __future__ import annotations

import pytest
from conftest import FakeRepo, write_tree

from owpp.cli import main
from owpp.errors import OwppError
from owpp.manifest import read_manifest
from owpp.migrate import migrate, migrate_text
from owpp.protocol import VERSION

OLD = """# Written before plugin.yaml had a protocol key.
function:
  title: T
  version: 0.1.0
include: [events]
"""
GIT = "https://example.com/owner/repo.git"
SHA = "a" * 40


def tracked(name: str, protocol: str = '"0.2"', flow: bool = False) -> str:
    source = (
        f"source: {{git: {GIT}, ref: {SHA}, track: {name}, path: p}}  # pinned\n"
        if flow
        else f"source:\n  git: {GIT}\n  ref: {SHA}\n  track: {name}  # followed\n  path: p\n"
    )
    return f"protocol: {protocol}\n{source}function:\n  title: T\n"


@pytest.fixture
def plugins(tmp_path):
    def make(old=OLD, **extra):
        return write_tree(
            tmp_path,
            {
                "old/plugin.yaml": old,
                "old/function.py": "class Event:\n    pass\n",
                **extra,
            },
        )

    return make


def run(directory, ids=None, dry_run=False, repo=None):
    lines: list[str] = []
    sources = (repo or FakeRepo(GIT)).sources()
    code = migrate(directory, ids, dry_run=dry_run, out=lines.append, sources=sources)
    return code, "\n".join(lines)


class TestMigrate:
    def test_it_adds_the_key_and_leaves_everything_else_alone(self, plugins):
        d = plugins()
        assert run(d) == (
            0,
            "new   old: migrated 0.1 -> 0.2 -> 0.3 -> 0.5 -> 0.7 -> 0.10\n        wrote plugin.yaml",
        )
        text = (d / "old" / "plugin.yaml").read_text()
        assert text.startswith(
            '# Written before plugin.yaml had a protocol key.\nprotocol: "0.10"\n'
        )
        assert "  version: 0.1.0\ninclude: [events]\n" in text
        assert read_manifest(d / "old")["protocol"] == "0.10"

    def test_a_dry_run_writes_nothing(self, plugins):
        d = plugins()
        code, out = run(d, dry_run=True)
        assert code == 0 and "would migrate 0.1 -> 0.2 -> 0.3 -> 0.5 -> 0.7 -> 0.10" in out
        assert (d / "old" / "plugin.yaml").read_text() == OLD

    def test_an_explicit_old_version_is_replaced_keeping_its_comment(self, plugins):
        old = OLD.replace("function:", 'protocol: "0.1" # when we started\nfunction:')
        d = plugins(old=old)
        assert run(d)[0] == 0
        assert 'protocol: "0.10" # when we started\n' in (d / "old" / "plugin.yaml").read_text()

    def test_a_plugin_already_at_the_current_version_is_left_alone(self, plugins):
        old = OLD.replace("function:", 'protocol: "0.10"\nfunction:')
        d = plugins(old=old)
        assert run(d) == (0, "ok    old: protocol 0.10")
        assert (d / "old" / "plugin.yaml").read_text() == old

    def test_only_the_named_plugins_are_migrated(self, plugins):
        d = plugins()
        write_tree(
            d,
            {
                "new/plugin.yaml": OLD.replace("function:", 'protocol: "0.2"\nfunction:'),
                "new/function.py": "class Event:\n    pass\n",
            },
        )
        assert run(d, ["old"])[0] == 0
        assert read_manifest(d / "old")["protocol"] == "0.10"
        assert 'protocol: "0.2"' in (d / "new" / "plugin.yaml").read_text()

    def test_an_unknown_id_is_an_error(self, plugins):
        with pytest.raises(OwppError, match="no plugin nope"):
            run(plugins(), ["nope"])

    def test_the_command_migrates(self, plugins, capsys):
        d = plugins()
        assert main(["migrate", "--dir", str(d)], env={}) == 0
        assert "migrated 0.1 -> 0.2 -> 0.3 -> 0.5 -> 0.7 -> 0.10" in capsys.readouterr().out
        assert read_manifest(d / "old")["protocol"] == "0.10"


class TestTrackToBranchOrTag:
    """0.2 -> 0.3: `source: track:` becomes `branch:` or `tag:`, as the repository says."""

    @pytest.mark.parametrize("kind", ["branch", "tag"])
    @pytest.mark.parametrize("flow", [False, True])
    def test_track_becomes_what_the_repository_says_it_is(self, plugins, kind, flow):
        d = plugins(old=tracked("v2", flow=flow))
        refs = {"v2": SHA}
        repo = FakeRepo(GIT, branches=refs) if kind == "branch" else FakeRepo(GIT, tags=refs)
        code, out = run(d, repo=repo)
        assert code == 0 and "migrated 0.2 -> 0.3 -> 0.5 -> 0.7 -> 0.10" in out
        assert repo.kinds_asked == [(GIT, "v2")]
        text = (d / "old" / "plugin.yaml").read_text()
        assert text == tracked("v2", '"0.10"', flow).replace("track:", f"{kind}:")
        assert read_manifest(d / "old")["source"][kind] == "v2"

    def test_a_track_that_looks_like_a_number_is_asked_about_as_written(self, plugins):
        d = plugins(old=tracked("1.10"))
        repo = FakeRepo(GIT, tags={"1.10": SHA, "1.1": SHA})
        assert run(d, repo=repo)[0] == 0
        assert repo.kinds_asked == [(GIT, "1.10")]
        assert read_manifest(d / "old")["source"]["tag"] == "1.10"

    def test_the_command_asks_its_sources(self, plugins):
        d = plugins(old=tracked("v2"))
        repo = FakeRepo(GIT, tags={"v2": SHA})
        assert main(["migrate", "--dir", str(d)], env={}, sources=repo.sources) == 0
        assert read_manifest(d / "old")["source"]["tag"] == "v2"

    def test_a_name_it_cannot_decide_is_left_for_the_user(self, plugins):
        d = plugins(old=tracked("main"))
        write_tree(d, {"plain/plugin.yaml": 'protocol: "0.2"\nfunction: {title: T}\n'})
        code, out = run(d)
        assert code == 1
        assert "FAIL  old: could not tell whether `track: main` is a branch or a tag" in out
        assert "migrated 0.2 -> 0.3 -> 0.5 -> 0.7 -> 0.10" in out  # the others are migrated
        assert (d / "old" / "plugin.yaml").read_text() == tracked("main")

    def test_a_0_3_manifest_with_track_is_refused(self, plugins):
        d = plugins(old=tracked("main", '"0.3"'))
        with pytest.raises(OwppError, match="track is gone in protocol 0.3.*owpp migrate"):
            read_manifest(d / "old")


class TestSteps:
    """One step per version, so a future version only has to add its own step."""

    def test_a_manifest_can_move_through_more_than_one_step(self, monkeypatch):
        from owpp import migrate as mod

        monkeypatch.setattr(
            mod,
            "STEPS",
            (
                mod.Step(
                    "0.0", "0.1", lambda text, manifest, sources: text.replace('"0.0"', '"0.1"')
                ),
                *mod.STEPS,
            ),
        )
        text, old, steps = migrate_text(
            'protocol: "0.0"\nfunction: {title: T}\n',
            "0.0",
            "p/plugin.yaml",
            FakeRepo(GIT).sources(),
        )
        assert old == "0.0" and steps == ["0.0", "0.1", "0.2", "0.3", "0.5", "0.7"]
        assert 'protocol: "0.10"' in text

    def test_a_version_with_no_step_is_refused(self):
        with pytest.raises(OwppError, match="cannot migrate protocol 0.0"):
            migrate_text('protocol: "0.0"\n', "0.0", "p/plugin.yaml", FakeRepo(GIT).sources())


V03 = 'protocol: "0.3"\nfunction:\n  title: T\ninclude: [routes, events]\ntool:\n  id: t\n'
SHARED = """# Shared: imports, constants and helpers.

import json
import re
from typing import Any, Optional

PREFIX = "/demo"
_ID = re.compile(r"[a-z]+")


def _load(raw: str) -> Optional[dict]:
    return json.loads(raw) if _ID.fullmatch(raw) else None
"""
FUNCTION = """# The function. Imports come from shared.py.

class Event(PluginEvents):
    @on("system.startup.completed")
    async def started(self, app):
        on = [PREFIX]  # a local that has the decorator's name
        plugin_mount(app, None, on[0])
        await _plugin_ensure()
        return json.dumps(_load("x"))
"""
TOOL = """class Tools:
    def go(self, data: Any) -> str:
        return PREFIX
"""


class TestTheImportsArriveIn0_5:
    """0.3 -> 0.5: a plugin's files import what they used to find in scope (owpp.imports)."""

    def migrated(self, tmp_path, **files):
        write_tree(
            tmp_path,
            {
                "p/plugin.yaml": V03,
                "p/shared.py": SHARED,
                "p/function.py": FUNCTION,
                "p/tool.py": TOOL,
                **files,
            },
        )
        code, out = run(tmp_path)
        return (
            code,
            out,
            {n: (tmp_path / "p" / n).read_text() for n in ("shared.py", "function.py", "tool.py")},
        )

    def test_each_file_imports_what_it_takes_from_shared_py_the_libraries_and_elsewhere(
        self, tmp_path
    ):
        code, out, files = self.migrated(tmp_path)
        assert code == 0, out
        assert "wrote function.py" in out and "wrote tool.py" in out and "wrote shared.py" in out
        function = files["function.py"]
        assert "import json\n" in function  # shared.py imported it for this file
        assert "from owpp.lib import PluginEvents, on, plugin_ensure, plugin_mount\n" in function
        assert "from shared import PREFIX, _load\n" in function
        assert "await plugin_ensure()" in function and "_plugin_ensure" not in function
        assert "from typing import Any\n" in files["tool.py"]
        assert "from shared import PREFIX\n" in files["tool.py"]
        # shared.py keeps what it uses itself and loses what only the tool used
        assert "import json\nimport re\nfrom typing import Optional\n" in files["shared.py"]

    def test_the_result_bundles_and_reads_as_python_on_its_own(self, tmp_path):
        """What the bundler refuses from a 0.3 plugin, it accepts once migrated."""
        from owpp.bundle import load_function_files
        from owpp.flatten import unbound
        from owpp.imports import BUILTINS

        self.migrated(tmp_path)
        (fn,) = load_function_files(tmp_path)
        compile(fn.content, "p.py", "exec")
        for name in ("shared.py", "function.py", "tool.py"):
            text = (tmp_path / "p" / name).read_text()
            assert set(unbound(text)) <= BUILTINS, name

    def test_a_name_it_cannot_place_is_reported_and_the_rest_is_done(self, tmp_path):
        code, out, files = self.migrated(
            tmp_path, **{"p/tool.py": "class Tools:\n    x = MYSTERY\n"}
        )
        assert code == 1
        assert "tool.py:2: MYSTERY is not defined anywhere owpp knows of: import it" in out
        assert "from shared import PREFIX, _load\n" in files["function.py"]

    def test_a_dry_run_says_which_files_it_would_write(self, tmp_path):
        write_tree(
            tmp_path, {"p/plugin.yaml": V03, "p/shared.py": SHARED, "p/function.py": FUNCTION}
        )
        code, out = run(tmp_path, dry_run=True)
        assert "would write function.py" in out
        assert "          +from shared import PREFIX, _load" in out  # what it would add
        assert "would write shared.py" not in out  # it still uses every import it has
        assert (tmp_path / "p" / "function.py").read_text() == FUNCTION

    def test_future_imports_become_the_same_in_every_file(self, tmp_path):
        _, _, files = self.migrated(
            tmp_path, **{"p/shared.py": "from __future__ import annotations\n\n" + SHARED}
        )
        for name in ("function.py", "tool.py"):
            assert "from __future__ import annotations\n" in files[name], name

    def test_a_postponed_annotation_still_gets_its_import(self, tmp_path):
        """FastAPI resolves `user: PluginAdmin` by name at run time, from the module."""
        function = (
            "from __future__ import annotations\n\n"
            "async def page(user: PluginAdmin):\n    pass\n\nclass Event:\n    pass\n"
        )
        write_tree(tmp_path, {"p/plugin.yaml": V03, "p/function.py": function})
        assert run(tmp_path)[0] == 0
        assert "from owpp.lib import PluginAdmin\n" in (tmp_path / "p" / "function.py").read_text()

    def test_a_local_file_beside_code_taken_from_git_is_migrated(self, tmp_path):
        """With only the tool taken from git, the function is the folder's, and the bundler
        refuses it without imports."""
        manifest = (
            f'protocol: "0.3"\nsource: {{git: {GIT}, ref: {SHA}, path: p}}\n'
            "function:\n  title: T\ninclude: [events]\ntool:\n  id: t\n  file: tool.py\n"
        )
        write_tree(
            tmp_path, {"p/plugin.yaml": manifest, "p/function.py": FUNCTION, "p/tool.py": TOOL}
        )
        run(tmp_path)
        assert "from owpp.lib import" in (tmp_path / "p" / "function.py").read_text()
        assert (tmp_path / "p" / "tool.py").read_text() == TOOL  # the bundler takes git's

    def test_code_taken_from_git_is_left_alone(self, tmp_path):
        manifest = f'protocol: "0.3"\nsource: {{git: {GIT}, ref: {SHA}, path: p}}\nfunction:\n  file: f.py\n'
        write_tree(tmp_path, {"p/plugin.yaml": manifest, "p/function.py": FUNCTION})
        code, out = run(tmp_path)
        assert code == 0 and "wrote function.py" not in out
        assert (tmp_path / "p" / "function.py").read_text() == FUNCTION

    def test_a_current_plugin_needs_nothing(self, tmp_path):
        write_tree(
            tmp_path,
            {
                "p/plugin.yaml": V03,
                "p/function.py": "from owpp.lib import on\n\nclass Event:\n    pass\n",
            },
        )
        code, out = run(tmp_path)
        assert code == 0 and out.splitlines()[1:] == ["        wrote plugin.yaml"]


V07 = 'protocol: "0.7"\nfunction: {title: T}\ninclude: [events]\n'
EVENTS = """from owpp.lib import PluginEvents, on

# function.enable_started was the old name
OLD = "function.enable_started"


class Event(PluginEvents):
    @on("function.enable_started", 'function.disable_started', "function.updated", own=True)
    async def start(self, name):
        await self.emit(f"{name}: function.enable_started", "function.enable_started")
"""


class TestTheEventsAreRenamedIn0_10:
    """0.7 -> 0.10: Open-WebUI 0.14.0 renamed two lifecycle events, so each old name becomes the new
    one, as a whole string and nowhere else."""

    def migrated(self, tmp_path, **files):
        write_tree(tmp_path, {"p/plugin.yaml": V07, "p/function.py": EVENTS, **files})
        code, out = run(tmp_path)
        return code, out, (tmp_path / "p" / "function.py").read_text()

    def test_each_old_name_in_a_string_becomes_the_new_one(self, tmp_path):
        code, out, text = self.migrated(tmp_path)
        assert code == 0, out
        assert "migrated 0.7 -> 0.10" in out and "wrote function.py" in out
        assert '@on("function.enabling", \'function.disabling\', "function.updated"' in text
        assert 'OLD = "function.enabling"' in text
        assert text.count("function.enabling") == 3  # the handler, OLD and the call

    def test_every_event_that_open_webui_renamed_is_renamed(self, tmp_path):
        from owpp.events import LEGACY_EVENTS

        names = ", ".join(repr(old) for old in LEGACY_EVENTS)
        code = (
            f"class Event(PluginEvents):\n    @on({names})\n    async def h(self):\n        pass\n"
        )
        write_tree(
            tmp_path,
            {
                "p/plugin.yaml": V07,
                "p/function.py": "from owpp.lib import PluginEvents, on\n" + code,
            },
        )
        run(tmp_path)
        text = (tmp_path / "p" / "function.py").read_text()
        assert all(new in text for new in LEGACY_EVENTS.values())
        assert not any(f"'{old}'" in text for old in LEGACY_EVENTS)

    def test_a_comment_and_a_longer_text_are_left_alone(self, tmp_path):
        _, _, text = self.migrated(tmp_path)
        assert "# function.enable_started was the old name" in text
        assert 'f"{name}: function.enable_started"' in text

    def test_the_result_bundles(self, tmp_path):
        from owpp.bundle import load_function_files

        self.migrated(tmp_path)
        (fn,) = load_function_files(tmp_path)
        assert "function.enabling" in fn.content

    def test_a_plugin_that_uses_no_old_name_changes_only_its_version(self, tmp_path):
        write_tree(tmp_path, {"p/plugin.yaml": V07, "p/function.py": "class Event:\n    pass\n"})
        code, out = run(tmp_path)
        assert code == 0 and "wrote function.py" not in out
        assert read_manifest(tmp_path / "p")["protocol"] == "0.10"

    def test_it_runs_after_the_imports_step_on_the_files_that_step_wrote(self, tmp_path):
        """A 0.3 plugin: the imports step adds `from owpp.lib import ...`, and the rename keeps it."""
        function = FUNCTION.replace('"system.startup.completed"', '"function.enable_started"')
        write_tree(
            tmp_path,
            {
                "p/plugin.yaml": V03,
                "p/shared.py": SHARED,
                "p/function.py": function,
                "p/tool.py": TOOL,
            },
        )
        code, out = run(tmp_path)
        text = (tmp_path / "p" / "function.py").read_text()
        assert code == 0, out
        assert "from owpp.lib import" in text and "function.enabling" in text
        assert "function.enable_started" not in text

    def test_a_file_from_git_is_left_alone(self, tmp_path):
        manifest = f'protocol: "0.7"\nsource: {{git: {GIT}, ref: {SHA}, path: p}}\nfunction:\n  file: f.py\n'
        write_tree(tmp_path, {"p/plugin.yaml": manifest, "p/function.py": EVENTS})
        code, out = run(tmp_path)
        assert code == 0 and "wrote function.py" not in out
        assert (tmp_path / "p" / "function.py").read_text() == EVENTS


CURRENT = f'protocol: "{VERSION}"\nfunction: {{title: T}}\n'
OLD_NAMES = """from open_webui.tasks import stop_task


class Event:
    async def event(self):
        await stop_task(None, task_id="x")
        return "task.model.default"
"""


class TestWhatOpenWebUIRenamedAtAnyProtocol:
    """Open-WebUI's renames are not part of the protocol: a plugin at the current protocol gets
    them too, and only its own files change."""

    def test_a_current_plugin_with_old_names_is_updated(self, tmp_path):
        write_tree(tmp_path, {"p/plugin.yaml": CURRENT, "p/function.py": OLD_NAMES})
        code, out = run(tmp_path)
        assert code == 0, out
        assert "new   p: updated for Open-WebUI 0.14.0" in out and "wrote function.py" in out
        assert "wrote plugin.yaml" not in out
        text = (tmp_path / "p" / "function.py").read_text()
        assert "from open_webui.runs import stop_run" in text
        assert 'await stop_run(None, run_id="x")' in text
        assert '"system_model.default"' in text

    def test_a_dry_run_shows_the_lines_and_writes_nothing(self, tmp_path):
        write_tree(tmp_path, {"p/plugin.yaml": CURRENT, "p/function.py": OLD_NAMES})
        code, out = run(tmp_path, dry_run=True)
        assert code == 0 and "would update" in out
        assert "+from open_webui.runs import stop_run" in out
        assert (tmp_path / "p" / "function.py").read_text() == OLD_NAMES

    def test_a_current_plugin_without_old_names_is_ok(self, tmp_path):
        write_tree(
            tmp_path, {"p/plugin.yaml": CURRENT, "p/function.py": "class Event:\n    pass\n"}
        )
        assert run(tmp_path) == (
            0,
            f"ok    p: protocol {VERSION}",
        )

    def test_what_has_no_one_to_one_replacement_is_left_for_you(self, tmp_path):
        code_text = (
            "from open_webui.tasks import append_response_stream\n\nclass Event:\n    pass\n"
        )
        write_tree(tmp_path, {"p/plugin.yaml": CURRENT, "p/function.py": code_text})
        code, out = run(tmp_path)
        assert code == 1
        assert "function.py: line 1: `open_webui.tasks.append_response_stream`: use" in out
        assert (tmp_path / "p" / "function.py").read_text() == code_text

    def test_an_older_plugin_gets_its_steps_and_the_renames(self, tmp_path):
        write_tree(tmp_path, {"p/plugin.yaml": V07, "p/function.py": OLD_NAMES})
        code, out = run(tmp_path)
        assert code == 0 and "migrated 0.7 -> 0.10" in out
        assert "stop_run" in (tmp_path / "p" / "function.py").read_text()
