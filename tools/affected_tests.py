"""Which tests a change can break (docs/contributing.md#what-to-run-before-you-push).

    python3 tools/affected_tests.py origin/develop            # the commands to run
    python3 tools/affected_tests.py --github origin/develop   # the same, as outputs for ci.yml

It compares the files as they are now with the commit where this branch left <commit>. The rules
are in `plan`. A file that no rule names runs everything, so a new kind of file is never missed.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = "examples/plugins"

# Parts of owpp that no example's tests run: commands that write or read plugin folders.
# tests/test_affected_tests.py checks that the test harness imports none of them, nor CHECKERS.
COMMANDS = {
    f"src/owpp/{name}.py"
    for name in ("create", "importer", "migrate", "pull", "unbundle", "wizard", "writer")
} | {"src/owpp/live/command.py", "src/owpp/live/fixtures.py"}
# Parts that only `owpp check` runs.
CHECKERS = {
    f"src/owpp/{name}.py"
    for name in (
        "check", "imports", "lint", "open_webui_code", "open_webui_index", "open_webui_renames",
        "sandbox",
    )
}  # fmt: skip
# What owpp's own tests read, and the tests of an example do not.
OWPP_ONLY = re.compile(
    r"(tests|docs|skills|tools|\.github)/|(README|CHANGELOG|GLOSSARY|AGENTS|SECURITY|NOTICE)\.md$"
    r"|LICENSE$|action\.yml$|zensical\.toml$|\.gitignore$"
)
EVERYTHING = {".github/workflows/ci.yml", "tools/affected_tests.py"}
# No test reads these files of an example. tests/integration/ does.
PAGES = {"README.md", "CHANGELOG.md"}


@dataclass(frozen=True)
class Plan:
    owpp: bool  # owpp's own tests, with tests/integration/
    integration: bool  # tests/integration/ alone
    tests: list[str]  # the examples whose tests run
    check: list[str]  # the examples that `owpp check` reads

    def commands(self) -> list[str]:
        out = []
        if self.owpp:
            out.append("uv run pytest -n auto")
        if self.integration:
            out.append("uv run pytest -n auto tests/integration")
        if self.tests:
            out.append(f"uv run owpp test --dir {EXAMPLES} {' '.join(self.tests)} -- -n auto")
        if self.check:
            out.append(f"uv run owpp check --strict --dir {EXAMPLES} {' '.join(self.check)}")
        return out

    def outputs(self) -> list[str]:
        """For $GITHUB_OUTPUT. The ids are folder names in this repository: see `example_ids`."""
        return [
            f"owpp={json.dumps(self.owpp)}",
            f"integration={json.dumps(self.integration)}",
            f"tests={' '.join(self.tests)}",
            f"check={' '.join(self.check)}",
            f"examples={json.dumps(bool(self.integration or self.tests or self.check))}",
        ]


def example_ids(root: Path) -> list[str]:
    found = (path.parent.name for path in (root / EXAMPLES).glob("*/plugin.yaml"))
    return sorted(name for name in found if re.fullmatch(r"[a-z0-9_]+", name))


def plan(files: list[str], examples: list[str]) -> Plan:
    """The tests for a change of `files`, in a repository with these `examples`."""
    owpp = integration = False
    tests: set[str] = set()
    check: set[str] = set()
    for file in files:
        folder, _, inside = file.removeprefix(f"{EXAMPLES}/").partition("/")
        if file.startswith("examples/legacy/"):
            continue  # no job tests a legacy example
        if file.startswith(f"{EXAMPLES}/") and inside:
            integration = True
            if folder in examples and inside not in PAGES:  # one that was removed has no tests
                tests.add(folder)
                check.add(folder)
            continue
        owpp = True
        if file in COMMANDS or (file not in EVERYTHING and OWPP_ONLY.match(file)):
            continue
        check.update(examples)
        if file not in CHECKERS:
            tests.update(examples)
    return Plan(owpp, integration and not owpp, sorted(tests), sorted(check))


def changed_files(root: Path, commit: str) -> list[str] | None:
    """The files that differ from where this branch left `commit`, with those not committed yet.
    None when git does not have the commit (a new branch, or a history that was rewritten)."""

    def git(*arguments: str) -> list[str] | None:
        done = subprocess.run(["git", *arguments], cwd=root, capture_output=True, text=True)
        return (
            done.stdout.split("\0" if "-z" in arguments else "\n") if not done.returncode else None
        )

    left = git("merge-base", "--end-of-options", commit, "HEAD")
    if not left:
        return None
    # A renamed file counts at both names.
    changed = git("diff", "--name-only", "--no-renames", "-z", left[0])
    new = git("ls-files", "--others", "--exclude-standard", "-z")
    if changed is None or new is None:
        return None
    return sorted({file for file in changed + new if file})


def main(argv: list[str]) -> int:
    github = argv[:1] == ["--github"]
    if len(argv) != 1 + github:
        raise SystemExit("usage: affected_tests.py [--github] <commit>")
    examples = example_ids(ROOT)
    files = changed_files(ROOT, argv[-1])
    if files is None:
        print(f"git has no commit {argv[-1]!r} to compare with: everything runs", file=sys.stderr)
        files = ["pyproject.toml"]
    chosen = plan(files, examples)
    print("\n".join(chosen.outputs() if github else chosen.commands()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
