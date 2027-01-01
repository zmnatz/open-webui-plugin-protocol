"""tools/affected_tests.py: which tests a change runs, in CI and before a push."""

from __future__ import annotations

import ast
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("affected_tests", ROOT / "tools/affected_tests.py")
affected_tests = importlib.util.module_from_spec(spec)
sys.modules["affected_tests"] = affected_tests  # its dataclass looks its module up
spec.loader.exec_module(affected_tests)

ALL = ["owls", "owls_two"]


LIVE = {"owls"}  # owls_two has no live tests
EVERY = ["all"]


def example(touched=(), tests=(), live=(), docs=False):
    """The plan of a change that owpp's own tests and the wheel do not read."""
    return affected_tests.Plan(
        False, True, docs, False, list(touched), list(tests), list(tests), list(live)
    )


def of_owpp(tests=(), check=(), live=()):
    """The plan of a change to owpp: all its own tests, which include tests/integration/."""
    return affected_tests.Plan(True, False, False, True, [], list(tests), list(check), list(live))


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        # An example: its own tests, and the checks of that example. Not owpp's tests.
        (["examples/plugins/owls/function.py"], example(["owls"], ["owls"], ["owls"])),
        (["examples/plugins/owls_two/tool.py"], example(["owls_two"], ["owls_two"])),
        (["examples/plugins/owls/tests/test_owls.py"], example(["owls"], ["owls"])),
        (["examples/plugins/banjo/tests/fake_github.py"], example()),  # no such example
        (["examples/plugins/owls/skills/x/SKILL.md"], example(["owls"], ["owls"], ["owls"])),
        (["examples/plugins/owls/README.md"], example(["owls"])),
        (["examples/plugins/removed/function.py"], example()),
        (["examples/legacy/old/function.py"], affected_tests.Plan(*[False] * 4, [], [], [], [])),
        # What comes with an example outside its folder adds only the tests that read the docs.
        (
            [
                "docs/assets/owls/logo.svg",
                "docs/blog/owls.md",
                "docs/screenshots/owls/after.png",
                "examples/plugins/owls/function.py",
                "tools/screenshots/shots_owls.py",
            ],
            example(["owls"], ["owls"], ["owls"], docs=True),
        ),
        (["tools/screenshots/shots_owls.py"], example()),
        # Only docs: the tests that read them.
        (["docs/faq.md", "README.md"], example(docs=True)),
        (["AGENTS.md", "skills/owpp/SKILL.md", "zensical.toml"], example(docs=True)),
        # The live tests of one example, in files with its name.
        (["tools/live/test_owls.py"], example(live=["owls"])),
        (["tools/screenshots/owls.py"], example(live=["owls"])),
        (["tools/live/test_removed.py"], of_owpp(live=EVERY)),  # no such example
        # The repository to copy (examples/gitops) has no plugin code: only the checks over it.
        (
            ["examples/gitops/plugins/x/plugin.yaml"],
            affected_tests.Plan(False, True, False, True, [], [], [], []),
        ),
        # Only owpp: no example's tests.
        (["tests/test_bundle.py"], of_owpp()),
        (["src/owpp/wizard.py"], of_owpp()),
        (["src/owpp/lint.py"], of_owpp(check=ALL)),
        # The live suite itself, and what it runs on.
        (["src/owpp/live/command.py"], of_owpp(live=EVERY)),
        (["tools/live/test_live.py"], of_owpp(live=EVERY)),
        (["tools/screenshots/aimock/models.json"], of_owpp(live=EVERY)),
        ([".github/workflows/live.yml"], of_owpp(live=EVERY)),
        # Both. owpp's own tests include tests/integration/, for every example.
        (["action.yml", "examples/plugins/owls/a.py"], of_owpp(["owls"], ["owls"], ["owls"])),
        (["src/owpp/testing/harness.py"], of_owpp(ALL, ALL, EVERY)),
        (["src/owpp/runtime/lib/plugin_jobs.py"], of_owpp(ALL, ALL, EVERY)),
        (["uv.lock"], of_owpp(ALL, ALL, EVERY)),
        ([".github/workflows/ci.yml"], of_owpp(ALL, ALL)),
        (["something_new.cfg"], of_owpp(ALL, ALL, EVERY)),
        (["examples/something_new.yaml"], of_owpp(ALL, ALL, EVERY)),
        ([], affected_tests.Plan(*[False] * 4, [], [], [], [])),
    ],
)
def test_a_change_runs_only_the_tests_it_can_break(files, expected):
    assert affected_tests.plan(files, ALL, LIVE) == expected


def collected(folder: str, *args) -> str:
    """What pytest collects in the folder."""
    command = [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"]
    done = subprocess.run(
        [*command, folder, *args], cwd=ROOT, capture_output=True, text=True, check=True
    )
    return done.stdout


def live_tests(*args) -> str:
    return collected("tools/live", *args)


def test_the_integration_tests_check_only_the_examples_they_are_given():
    some = collected("tests/integration", "--examples", "stale_data")
    assert "test_it_lints_clean[stale_data]" in some and "stale_data::test_" in some
    for other in ("stale_data_artifact", "banjo"):
        assert f"[{other}]" not in some and f"[{other}::" not in some
    # Not about one example, so they always run.
    always = ("test_every_example_bundles", "test_gitops_example.py", "test_documented_commands.py")
    none = collected("tests/integration", "--examples", "")
    assert all(name in some and name in none for name in always)
    assert "test_it_lints_clean" not in none
    assert "test_it_lints_clean[banjo]" in collected("tests/integration")


def test_the_live_suite_runs_only_the_tests_of_the_examples_it_is_given():
    some = live_tests("--examples", "vision_router stale_data")
    assert "test_an_inlet_can_send" in some and "installed_and_active[stale_data]" in some
    assert "test_banjo" not in some and "[page_banners]" not in some
    assert "test_the_scripted_model" not in some  # about owpp, not an example
    assert "test_the_scripted_model" in live_tests()


def imported_by(module: Path) -> set[Path]:
    """The files of owpp that this one imports, also inside a function."""
    package = ROOT / "src" / "owpp"
    found = set()
    for node in ast.walk(ast.parse(module.read_text())):
        if isinstance(node, ast.ImportFrom):
            if node.level:
                base = module.parents[node.level - 1]
            elif (node.module or "").split(".")[0] == "owpp":
                base = package.parent
            else:
                continue
            base = base.joinpath(*(node.module or "").split(".")) if node.module else base
            found |= {base, *(base / alias.name for alias in node.names)}
        elif isinstance(node, ast.Import):
            found |= {package.parent.joinpath(*alias.name.split(".")) for alias in node.names}
    files = {f for path in found for f in (path.with_suffix(".py"), path / "__init__.py")}
    return {f for f in files if f.is_file() and f.is_relative_to(package)}


def test_the_test_harness_imports_nothing_that_skips_the_examples_tests():
    """Else a change to that file could break an example, and CI would not run its tests."""
    todo = list((ROOT / "src/owpp/testing").glob("*.py"))
    seen = set(todo)
    while todo:
        new = imported_by(todo.pop()) - seen
        seen |= new
        todo += new
    used = {path.relative_to(ROOT).as_posix() for path in seen}
    assert "src/owpp/deploy.py" in used and "src/owpp/bundle.py" in used
    skipped = affected_tests.COMMANDS | affected_tests.CHECKERS
    assert not used & skipped
    assert all((ROOT / file).is_file() for file in skipped)


def test_the_changed_files_are_those_since_the_branch_left(tmp_path):
    """Not what the other branch got since. A renamed file counts at both names, and a file that
    is not committed yet counts too. A commit that git does not have gives None: all tests run."""

    def git(*args):
        who = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
        subprocess.run(["git", *who, *args], cwd=tmp_path, check=True, capture_output=True)

    def commit(name, text="x\n"):
        (tmp_path / name).write_text(text)
        git("add", ".")
        git("commit", "-m", name)

    git("init", "-b", "develop")
    commit("old name.py", "one\ntwo\n")
    git("checkout", "-b", "work")
    git("mv", "old name.py", "new.py")
    git("commit", "-m", "rename")
    git("checkout", "develop")
    commit("theirs.py")
    git("checkout", "work")
    (tmp_path / "draft.py").write_text("x\n")
    assert affected_tests.changed_files(tmp_path, "develop") == [
        "draft.py",
        "new.py",
        "old name.py",
    ]
    assert affected_tests.changed_files(tmp_path, "0" * 40) is None


def test_only_the_tests_for_a_change_to_the_docs_read_them():
    """Else a change to the docs could break a test that CI does not run for it."""
    path = re.compile(r'(?:ROOT|\.parent|parents\[\d\]) / "(?:docs|skills|[A-Z]+\.md|zensical)')
    readers = {p.name for p in (ROOT / "tests").glob("*.py") if path.search(p.read_text())}
    listed = {Path(file).name for file in affected_tests.DOCS_TESTS}
    assert "test_skill.py" in readers and readers <= listed
    assert all((ROOT / file).is_file() for file in affected_tests.DOCS_TESTS)


def test_the_commands_name_the_examples():
    docs = " ".join(affected_tests.DOCS_TESTS)
    commands = affected_tests.Plan(False, True, True, False, ["owls"], ["owls"], ALL, []).commands()
    assert commands == [
        f'uv run pytest -n auto {docs} tests/integration --examples "owls"',
        "uv run owpp test --dir examples/plugins owls -- -n auto",
        "uv run owpp check --strict --dir examples/plugins owls owls_two",
    ]


def test_a_test_file_that_the_live_suite_has_too_runs_its_live_tests():
    [file] = affected_tests.LIVE_IN_EXAMPLES
    assert (ROOT / file).is_file()
    assert affected_tests.plan([file], ["banjo"], {"banjo"}).live == ["banjo"]


def test_ci_has_a_job_for_each_example(tmp_path):
    """A large example has one for each part of its tests, and comes first: it takes the longest."""
    for id, functions in {"none": 0, "small": 80, "two": 81, "large": 999}.items():
        tests = tmp_path / affected_tests.EXAMPLES / id / "tests"
        tests.mkdir(parents=True)
        (tests / "test_owls.py").write_text("def test_owl(): pass\n" * functions)
    jobs = affected_tests.jobs(tmp_path, ["large", "none", "small", "two", "without_tests"])
    assert [job["name"] for job in jobs] == [
        *(f"large {n}/4" for n in (1, 2, 3, 4)),
        *("two 1/2", "two 2/2"),
        "small",
    ]
    assert jobs[0] == {"name": "large 1/4", "id": "large", "part": "1/4"}
    assert jobs[-1] == {"name": "small", "id": "small", "part": "1/1"}
