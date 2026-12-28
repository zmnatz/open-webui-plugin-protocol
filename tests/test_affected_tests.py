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


@pytest.mark.parametrize(
    ("files", "owpp", "integration", "tests", "check"),
    [
        # An example: its own tests, and the checks over every example. Not owpp's tests.
        (["examples/plugins/owls/function.py"], False, True, ["owls"], ["owls"]),
        (["examples/plugins/owls/tests/test_owls.py"], False, True, ["owls"], ["owls"]),
        (["examples/plugins/owls/skills/x/SKILL.md"], False, True, ["owls"], ["owls"]),
        (["examples/plugins/owls/README.md"], False, True, [], []),
        (["examples/plugins/removed/function.py"], False, True, [], []),
        (["examples/legacy/old/function.py"], False, False, [], []),
        # Only owpp: no example's tests.
        (["tests/test_bundle.py"], True, False, [], []),
        (["docs/faq.md", "README.md"], True, False, [], []),
        (["src/owpp/wizard.py"], True, False, [], []),
        (["src/owpp/lint.py"], True, False, [], ALL),
        # Both. owpp's own tests include tests/integration/.
        (["docs/faq.md", "examples/plugins/owls/tool.py"], True, False, ["owls"], ["owls"]),
        (["src/owpp/testing/harness.py"], True, False, ALL, ALL),
        (["src/owpp/runtime/lib/plugin_jobs.py"], True, False, ALL, ALL),
        (["uv.lock"], True, False, ALL, ALL),
        ([".github/workflows/ci.yml"], True, False, ALL, ALL),
        (["something_new.cfg"], True, False, ALL, ALL),
        (["examples/something_new.yaml"], True, False, ALL, ALL),
        ([], False, False, [], []),
    ],
)
def test_a_change_runs_only_the_tests_it_can_break(files, owpp, integration, tests, check):
    assert affected_tests.plan(files, ALL) == affected_tests.Plan(owpp, integration, tests, check)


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
    commands = affected_tests.Plan(False, True, ["owls"], ALL).commands()
    assert commands == [
        "uv run pytest -n auto tests/integration",
        "uv run owpp test --dir examples/plugins owls -- -n auto",
        "uv run owpp check --strict --dir examples/plugins owls owls_two",
    ]
