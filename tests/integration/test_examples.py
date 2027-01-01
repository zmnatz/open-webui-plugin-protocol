"""The example plugins with owpp: each bundles, imports, lints and is documented.

These are integration tests of the showcase. owpp's unit tests use small plugins of their own
(conftest.sketch), so changing, moving or removing an example changes nothing outside this
folder. Run them alone with `uv run pytest tests/integration`."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from conftest import check_searches, fake_sources, read_guide

from owpp.bundle import bundle_function, load_function_files
from owpp.check import bundle_parts, check_bundle
from owpp.importer import import_code
from owpp.lint import lint_notes, lint_plugin
from owpp.manifest import read_manifest
from owpp.openwebui import upgrade_source
from owpp.sources import Sources
from owpp.testing import Harness, plugin_source

EXAMPLES = Path(__file__).resolve().parents[2] / "examples" / "plugins"
NAMES = sorted(p.name for p in EXAMPLES.iterdir() if (p / "plugin.yaml").exists())
# Examples whose code is all in this repository (no `source:`): they bundle without git.
LOCAL = [n for n in NAMES if not read_manifest(EXAMPLES / n).get("source")]


def _bundle(folder: Path) -> str:
    with Sources() as sources:
        return bundle_function(sources.resolve(folder))


@pytest.fixture(scope="module")
def bundles():
    return {f.id: f for f in load_function_files(EXAMPLES, fake_sources())}


def test_every_example_bundles(bundles):
    assert sorted(bundles) == NAMES


@pytest.mark.parametrize("name", LOCAL)
def test_a_local_example_compiles_without_undefined_names(bundles, name):
    assert check_bundle(bundles[name].content, f"{name}.py") is None


@pytest.mark.parametrize("name", NAMES)
def test_the_guide_of_the_function_and_its_tool_is_true(bundles, name):
    """Each bundle starts with a guide below its header, and each search in its table finds the
    text only where the table says, in the code and in what the bundle carries as JSON."""
    for part, code in bundle_parts(bundles[name]):
        guide = check_searches(code)
        assert read_guide(upgrade_source(code)).text == guide.text  # as Open-WebUI stores it
        assert ("WHAT IT ADDS" in guide.text) != part.startswith("tool ")


@pytest.mark.parametrize("name", NAMES)
def test_its_header_description_is_one_line(bundles, name):
    description = bundles[name].meta.description
    assert len(description) > 20 and ">" not in description


@pytest.mark.parametrize("name", NAMES)
def test_it_imports_on_the_test_harness(name):
    with Harness():
        plugin_source(EXAMPLES / name)


@pytest.mark.parametrize("name", LOCAL)
def test_deployed_it_imports_back_to_a_plugin_whose_bundle_is_the_same(tmp_path, name):
    """What `owpp import --instance` reads for a function owpp deployed is its bundle: the
    libraries, their data and the runtime (with the tool and skills) come back out as
    include:, files and tool.py, and bundling the import gives the same code again."""
    deployed = _bundle(EXAMPLES / name)
    imported = import_code(tmp_path, deployed, name, "Open-WebUI")
    assert _bundle(imported.folder) == deployed


@pytest.mark.parametrize("name", NAMES)
def test_it_lints_clean(name):
    assert lint_plugin(EXAMPLES / name, name) == []


# The files that mount routes without a sign-in, and why that is safe.
PUBLIC = {
    # GitHub's webhook: it answers only requests that GitHub signed with the secret of the board.
    "banjo": ["banjo/events/webhooks.py"],
}


@pytest.mark.parametrize("name", NAMES)
def test_it_serves_nothing_publicly_unless_listed(name):
    notes = lint_notes(EXAMPLES / name, name)
    assert [note.file for note in notes] == PUBLIC.get(name, [])
    assert all('access="public"' in note.message for note in notes)


@pytest.mark.parametrize("name", NAMES)
def test_its_readme_shows_how_to_test_and_deploy_it(name):
    readme = (EXAMPLES / name / "README.md").read_text()
    for heading in ("## Test", "## Deploy"):
        assert f"\n{heading}" in readme, f'{name}/README.md needs a "{heading}" section'
    assert f"owpp check {name}" in readme
    assert f"owpp test {name}" in readme


@pytest.mark.parametrize("name", NAMES)
def test_it_has_unit_tests(name):
    assert list((EXAMPLES / name / "tests").glob("test_*.py")), f"{name}/tests/ has no tests"


def test_the_live_tests_are_marked_with_examples_that_exist():
    """A wrong id would never run on a change to its example (tools/affected_tests.py)."""
    marks = {
        name
        for path in (EXAMPLES.parents[1] / "tools" / "live").glob("test_*.py")
        for name in re.findall(r'mark\.example\("([^"]*)"\)', path.read_text())
    }
    assert marks and marks <= set(NAMES)


def test_a_live_test_file_with_the_name_of_an_example_is_all_about_it():
    """A change to the file runs only the live tests of its example (tools/affected_tests.py), so a
    test there without the mark would not run."""
    for path in (EXAMPLES.parents[1] / "tools" / "live").glob("test_*.py"):
        name = path.stem.removeprefix("test_")
        if name in NAMES:
            assert f'\npytestmark = pytest.mark.example("{name}")\n' in path.read_text(), path.name
