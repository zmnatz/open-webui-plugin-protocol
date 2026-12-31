"""tools/affected_tests.py: which tests a change runs, in CI and before a push."""

from __future__ import annotations

import ast
import importlib.util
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


@pytest.mark.parametrize(
    ("files", "owpp", "integration", "tests", "check", "live"),
    [
        # An example: its own tests, and the checks over every example. Not owpp's tests.
        (["examples/plugins/owls/function.py"], False, True, ["owls"], ["owls"], ["owls"]),
        (["examples/plugins/owls_two/tool.py"], False, True, ["owls_two"], ["owls_two"], []),
        (["examples/plugins/owls/tests/test_owls.py"], False, True, ["owls"], ["owls"], []),
        (
            ["examples/plugins/repo_board/tests/fake_github.py"],
            False,
            True,
            [],
            [],
            [],
        ),  # no such example
        (["examples/plugins/owls/skills/x/SKILL.md"], False, True, ["owls"], ["owls"], ["owls"]),
        (["examples/plugins/owls/README.md"], False, True, [], [], []),
        (["examples/plugins/removed/function.py"], False, True, [], [], []),
        (["examples/legacy/old/function.py"], False, False, [], [], []),
        # The repository to copy (examples/gitops) has no plugin code: only the checks over it.
        (["examples/gitops/plugins/x/plugin.yaml"], False, True, [], [], []),
        # Only owpp: no example's tests.
        (["tests/test_bundle.py"], True, False, [], [], []),
        (["docs/faq.md", "README.md"], True, False, [], [], []),
        (["src/owpp/wizard.py"], True, False, [], [], []),
        (["src/owpp/lint.py"], True, False, [], ALL, []),
        # The live suite itself, and what it runs on.
        (["src/owpp/live/command.py"], True, False, [], [], EVERY),
        (["tools/live/test_live.py"], True, False, [], [], EVERY),
        (["tools/screenshots/aimock/models.json"], True, False, [], [], EVERY),
        ([".github/workflows/live.yml"], True, False, [], [], EVERY),
        (["tools/screenshots/shots_owls.py"], True, False, [], [], []),
        # Both. owpp's own tests include tests/integration/.
        (["docs/x.md", "examples/plugins/owls/a.py"], True, False, ["owls"], ["owls"], ["owls"]),
        (["src/owpp/testing/harness.py"], True, False, ALL, ALL, EVERY),
        (["src/owpp/runtime/lib/plugin_jobs.py"], True, False, ALL, ALL, EVERY),
        (["uv.lock"], True, False, ALL, ALL, EVERY),
        ([".github/workflows/ci.yml"], True, False, ALL, ALL, []),
        (["something_new.cfg"], True, False, ALL, ALL, EVERY),
        (["examples/something_new.yaml"], True, False, ALL, ALL, EVERY),
        ([], False, False, [], [], []),
    ],
)
def test_a_change_runs_only_the_tests_it_can_break(files, owpp, integration, tests, check, live):
    expected = affected_tests.Plan(owpp, integration, tests, check, live)
    assert affected_tests.plan(files, ALL, LIVE) == expected


def live_tests(*args) -> str:
    """What pytest collects in the live suite."""
    command = [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"]
    done = subprocess.run(
        [*command, "tools/live", *args], cwd=ROOT, capture_output=True, text=True, check=True
    )
    return done.stdout


def test_the_live_suite_runs_only_the_tests_of_the_examples_it_is_given():
    some = live_tests("--examples", "vision_router stale_data")
    assert "test_an_inlet_can_send" in some and "installed_and_active[stale_data]" in some
    assert "test_repo_board" not in some and "[page_banners]" not in some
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


def test_the_commands_name_the_examples():
    commands = affected_tests.Plan(False, True, ["owls"], ALL, ["owls"]).commands()
    assert commands == [
        "uv run pytest -n auto tests/integration",
        "uv run owpp test --dir examples/plugins owls -- -n auto",
        "uv run owpp check --strict --dir examples/plugins owls owls_two",
    ]


def test_a_test_file_that_the_live_suite_has_too_runs_its_live_tests():
    [file] = affected_tests.LIVE_IN_EXAMPLES
    assert (ROOT / file).is_file()
    assert affected_tests.plan([file], ["repo_board"], {"repo_board"}).live == ["repo_board"]
