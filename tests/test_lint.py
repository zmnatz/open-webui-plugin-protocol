"""The warnings owpp check gives about valves and tools."""

from __future__ import annotations

import pytest
from conftest import EVENT, FN, TOOLS, write_tree

from owpp.check import Finding, check_plugins, failed, warning_count
from owpp.lint import lint_notes, lint_plugin, lint_source


def lint(tmp_path, code, name="function.py"):
    path = tmp_path / name
    path.write_text(code)
    return lint_source(path)


def messages(findings):
    return [f.message for f in findings]


VALVE = "class Valves(BaseModel):\n    N: int = {}\n"
GO = 'class Tools:\n    async def go(self, {}):\n        """Go.\n\n        :param x: One.\n        """\n'


class TestValves:
    @pytest.mark.parametrize(
        "default", ["3", "Field(default=3, ge=0)", 'Field(default=3, description=" ")']
    )
    def test_a_valve_without_a_description_is_flagged(self, tmp_path, default):
        found = lint(tmp_path, VALVE.format(default))
        assert messages(found) == ["valve N has no description: the admin UI shows it"]

    @pytest.mark.parametrize(
        "field",
        [
            'Field(default=3, description="How many.")',
            'Field(default=3, description=("How " "many."))',
            'Field(default=3, description=f"How {1}.")',
            "Field(default=3, description=TEXT)",
            'pydantic.Field(default=3, description="How many.")',
        ],
    )
    def test_a_description_in_any_form_passes(self, tmp_path, field):
        assert lint(tmp_path, VALVE.format(field)) == []

    def test_private_fields_and_other_classes_are_left_alone(self, tmp_path):
        code = "class Valves(BaseModel):\n    _cache: dict = {}\n\nclass Other:\n    N: int = 3\n"
        assert lint(tmp_path, code) == []

    def test_user_valves_too_and_each_field_is_reported_with_its_line(self, tmp_path):
        code = (
            "class UserValves(BaseModel):\n    A: int = 1\n"
            "    B: int = Field(default=2, description='ok')\n    C: str = 'x'\n"
        )
        found = [(f.line, f.message.split()[1]) for f in lint(tmp_path, code)]
        assert found == [(2, "A"), (4, "C")]


class TestTools:
    @pytest.mark.parametrize(
        "code, message",
        [
            (
                "class Tools:\n    async def go(self, x: int):\n        pass\n",
                "tool method go() has no docstring: it is what the model reads",
            ),
            (GO.format("x"), "go(): parameter x has no type hint"),
            (
                GO.format("x: int, y: int"),
                "go(): parameter y is not described (`:param y:` in the docstring)",
            ),
        ],
    )
    def test_what_the_model_would_not_know_is_flagged(self, tmp_path, code, message):
        assert messages(lint(tmp_path, code, "tool.py")) == [message]

    @pytest.mark.parametrize(
        "code",
        [
            'class Tools:\n    async def go(self, x: int, *, y: str = "a") -> str:\n'
            '        """Go.\n\n        :param x: One.\n        :param y: Two.\n        """\n',
            # What Open-WebUI fills in is not the model's business.
            "class Tools:\n    async def go(self, __user__=None, __metadata__: dict = None, "
            '__event_emitter__=None):\n        """Go."""\n',
            "class Tools:\n    def __init__(self):\n        pass\n\n"
            "    def _helper(self, x):\n        pass\n",
            # A function class is not a tool.
            "class Filter:\n    async def inlet(self, body):\n        pass\n",
        ],
        ids=["complete", "injected parameters", "private methods", "a function class"],
    )
    def test_these_pass(self, tmp_path, code):
        assert lint(tmp_path, code) == []


class TestAsync:
    """Open-WebUI requires async def for tool methods and function hooks (open-webui#35240)."""

    WHY = "is def: Open-WebUI requires async def for tool methods and function hooks"

    def test_a_tool_method_written_with_def_is_flagged(self, tmp_path):
        code = 'class Tools:\n    def go(self):\n        """Go."""\n'
        found = lint(tmp_path, code, "tool.py")
        assert [(f.line, f.message) for f in found] == [(2, f"Tools.go() {self.WHY}")]

    @pytest.mark.parametrize(
        ("cls", "hook"),
        [
            ("Filter", "inlet"),
            ("Filter", "outlet"),
            ("Filter", "stream"),
            ("Pipe", "pipe"),
            ("Pipe", "pipes"),
            ("Action", "action"),
            ("Event", "event"),
        ],
    )
    def test_a_function_hook_written_with_def_is_flagged(self, tmp_path, cls, hook):
        found = lint(tmp_path, f"class {cls}:\n    def {hook}(self, body):\n        return body\n")
        assert messages(found) == [f"{cls}.{hook}() {self.WHY}"]

    def test_async_private_helper_and_nested_methods_pass(self, tmp_path):
        code = (
            "class Tools:\n"
            "    def __init__(self):\n        pass\n"
            "    def _helper(self):\n        pass\n"
            '    async def go(self):\n        """Go."""\n'
            "class Filter:\n"
            "    def helper(self):\n        pass\n"
            "    async def inlet(self, body):\n        return body\n"
            "class Other:\n"
            "    def inlet(self, body):\n        return body\n"
        )
        assert lint(tmp_path, code) == []

    def test_only_the_classes_open_webui_loads_count_not_nested_ones(self, tmp_path):
        code = "def make():\n    class Filter:\n        def inlet(self, body):\n            return body\n"
        assert lint(tmp_path, code) == []


class TestPlugins:
    BAD = "class Event:\n    class Valves(BaseModel):\n        N: int = 3\n"
    WITH_TOOL = f"{FN}tool:\n  id: t\n"
    FUTURE = "from __future__ import annotations\n"

    @pytest.fixture
    def linted(self, tmp_path):
        def make(files, manifest=FN):
            folder = write_tree(tmp_path / "p", {"plugin.yaml": manifest, **files})
            return [str(f) for f in lint_plugin(folder, "p")]

        return make

    def test_a_folder_is_linted_by_file_with_a_readable_name(self, linted):
        files = {
            "function.py": self.BAD,
            "shared.py": self.BAD,
            "tool.py": "class Tools:\n    async def go(self, x):\n        pass\n",
        }
        assert sorted(linted(files)) == [
            "p/function.py:3: valve N has no description: the admin UI shows it",
            "p/shared.py:3: valve N has no description: the admin UI shows it",
            "p/tool.py:2: tool method go() has no docstring: it is what the model reads",
        ]

    def test_a_name_that_replaces_a_library_name_in_the_bundle(self, linted):
        """Bundled, the plugin's files and its libraries are one module, so a plugin's own `on`
        would replace the events library's, which its handlers need."""
        code = f"def on(*names):\n    pass\n\n{EVENT}"
        assert linted({"function.py": code}, f"{FN}include: [events]\n") == [
            "p/function.py:1: on is also the events library's (owpp.lib): bundled, this "
            "definition replaces it. Rename it"
        ]

    def test_a_library_name_is_the_plugins_own_when_the_library_is_not_in_the_bundle(self, linted):
        """A plugin calling the Shared Assets Protocol itself defines `register`, which the
        assets library also has; without assets/ that library is not there."""
        code = f"def register(app):\n    pass\n\n{EVENT}"
        assert linted({"function.py": code}, f"{FN}include: [shared_assets]\n") == []

    def test_future_imports_that_differ_between_the_files(self, linted):
        """They move to the top of the bundle, so one file's applies to every file there:
        each file should say so, for the editor to read it the way it runs."""
        files = {
            "shared.py": self.FUTURE + "X = 1\n",
            "function.py": EVENT,
            "tool.py": self.FUTURE + TOOLS,
        }
        assert linted(files, self.WITH_TOOL) == [
            "p/function.py:1: has no `from __future__ import annotations`, which shared.py has: "
            "bundled, it applies here too, so add it to read this file the way it runs"
        ]

    def test_a_future_import_in_tool_py_reaches_function_py_through_shared_py(self, linted):
        """shared.py is in both bundles, so once it has the line, so should the function. Without
        shared.py the two bundles do not meet."""
        files = {"function.py": EVENT, "tool.py": self.FUTURE + TOOLS}
        assert linted(files, self.WITH_TOOL) == []
        other_way = {"function.py": self.FUTURE + EVENT, "tool.py": TOOLS}
        assert linted(other_way, self.WITH_TOOL) == []
        found = linted({**files, "shared.py": "X = 1\n"}, self.WITH_TOOL)
        assert sorted(f.split(":")[0] for f in found) == ["p/function.py", "p/shared.py"]

    def test_a_file_token_is_deprecated(self, linted):
        """It substitutes text into the source, so the file does not read as the Python that
        runs; templates/ and plugin_template_text do the same as ordinary Python."""
        files = {
            "function.py": 'class Filter:\n    PAGE = r"""{{file:page.html}}"""\n',
            "page.html": "<p>page</p>\n",
        }
        assert linted(files) == [
            "p/function.py:2: {{file:page.html}} is deprecated: move page.html into templates/ "
            'and read it with plugin_template_text("page.html") (a tool adds `include: '
            "[templates]` under `tool:`)"
        ]

    def test_code_taken_from_a_source_is_not_ours_to_lint(self, linted):
        source = f"source: {{git: https://example.com/o/r.git, ref: {'a' * 40}, path: x}}\n"
        assert linted({"function.py": self.BAD}, source + FN) == []

    def test_a_loose_file_is_linted(self, tmp_path):
        (tmp_path / "x.py").write_text(self.BAD)
        assert [str(f) for f in lint_plugin(tmp_path / "x.py", "x.py")] == [
            "x.py:3: valve N has no description: the admin UI shows it"
        ]

    def test_a_file_that_does_not_parse_is_left_to_the_compile_check(self, tmp_path):
        assert lint(tmp_path, "class Valves(:\n") == []


def test_in_a_check_they_are_warnings_which_fail_only_a_strict_one(tmp_path):
    code = "from pydantic import BaseModel\n\n" + TestPlugins.BAD
    write_tree(tmp_path / "p", {"plugin.yaml": f'protocol: "0.2"\n{FN}', "function.py": code})
    found = list(check_plugins(tmp_path))
    (warning,) = [f for f in found if f.kind == "warn"]
    assert warning.message.startswith("p/function.py:5: valve N has no description")
    assert warning_count(found) == 1
    assert not failed(found) and failed(found, strict=True)


class TestPublicNotes:
    """Every place a plugin serves people who are not signed in is listed, so a reviewer sees it."""

    MOUNT = "class Event:\n    def go(self, app, router):\n        plugin_mount(app, router, '/hook', {})\n"
    OPEN = "mounts routes that serve people who are not signed in"

    def notes(self, tmp_path, files, manifest=FN):
        folder = write_tree(tmp_path / "p", {"plugin.yaml": manifest, **files})
        return [str(n) for n in lint_notes(folder, "p")]

    def test_a_public_mount_is_noted_with_its_line(self, tmp_path):
        notes = self.notes(tmp_path, {"function.py": self.MOUNT.format('access="public"')})
        assert notes == [f'p/function.py:3: {self.OPEN} (access="public")']

    @pytest.mark.parametrize("access", ['access="user"', 'access="admin"', "name='x'", ""])
    def test_other_mounts_are_not(self, tmp_path, access):
        assert self.notes(tmp_path, {"function.py": self.MOUNT.format(access)}) == []

    def test_a_computed_access_is_noted_because_it_cannot_be_told(self, tmp_path):
        notes = self.notes(tmp_path, {"function.py": self.MOUNT.format("access=LEVEL")})
        assert len(notes) == 1 and "computed here" in notes[0]

    def test_a_static_folder_that_is_public_is_noted_with_the_manifest_line(self, tmp_path):
        files = {"function.py": EVENT, "static/a.txt": "a"}
        assert self.notes(tmp_path, files, f"{FN}static: {{access: admin}}\n") == []
        manifest = f"{FN}static:\n  prefix: /x\n  access: public\n"
        assert self.notes(tmp_path, files, manifest) == [
            "p/plugin.yaml:5: serves its static/ files to people who are not signed in (static: access: public)"
        ]

    def test_check_notes_them_without_failing_even_when_strict(self, tmp_path):
        files = {
            "plugin.yaml": f'protocol: "0.2"\n{FN}include: [routes]\n',
            "function.py": "from owpp.lib import plugin_mount\n\n"
            + self.MOUNT.format("access='public'"),
        }
        write_tree(tmp_path / "p", files)
        found = list(check_plugins(tmp_path))
        assert Finding("note", f'p/function.py:5: {self.OPEN} (access="public")') in found
        assert not failed(found, strict=True)
