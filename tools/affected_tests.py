"""Which tests a change can break (docs/contributing.md#what-to-run-before-you-push).

    python3 tools/affected_tests.py origin/develop            # the commands to run
    python3 tools/affected_tests.py --github origin/develop   # the same, as outputs for ci.yml

It compares the files as they are now with the commit where this branch left <commit>. The rules
are in `plan`. The first form leaves the live suite (tools/live) to CI: it needs Docker. A file that no rule names runs everything, so a new kind of file is never missed.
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
ALL = "all"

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
OWPP_ONLY = re.compile(r"(tests|tools|\.github)/|LICENSE$|action\.yml$|\.gitignore$")
# The docs, also those that come with an example, such as its blog post. docs.yml builds the site.
DOCS = re.compile(r"(docs|skills)/|[A-Z]+\.md$|zensical\.toml$")
# The only tests of owpp that read them, besides tests/integration/. tests/test_affected_tests.py
# checks that no other does.
DOCS_TESTS = tuple(
    f"tests/test_{name}.py"
    for name in (
        "command_docs", "env_docs", "library_docs", "release", "release_notes", "skill",
        "troubleshooting_docs",
    )
)  # fmt: skip
# The screenshots script of an example. No test reads it.
SHOTS = re.compile(r"tools/screenshots/shots_\w+\.py$")
# The live tests of one example, when <id> is an example. Each test in the first is marked with it
# (tests/integration/test_examples.py checks that). The second is what they and its pictures share.
EXAMPLE_LIVE = re.compile(r"tools/(?:live/test_|screenshots/)(?P<id>\w+)\.py$")
EVERYTHING = {".github/workflows/ci.yml", "tools/affected_tests.py"}
# What the live suite runs on, besides owpp and the examples. The screenshots' own scripts are not.
LIVE = re.compile(r"tools/(live|screenshots)/(?!shots_)|\.github/workflows/live\.yml$")
# The live suite has this file of an example too (tools/screenshots/compose.yaml).
LIVE_IN_EXAMPLES = {f"{EXAMPLES}/banjo/tests/fake_github.py"}
# CI splits the tests of a large example between runners (tools/shard.py): one part for each
# PART_SIZE test functions, and at most MOST_PARTS.
PART_SIZE = 80
MOST_PARTS = 4
TEST = re.compile(r"^\s*(?:async )?def test_", re.M)
# No test reads these files of an example. tests/integration/ does.
PAGES = {"README.md", "CHANGELOG.md"}


@dataclass(frozen=True)
class Plan:
    owpp: bool  # owpp's own tests, with tests/integration/
    integration: bool  # tests/integration/ alone
    docs: bool  # with that, the tests that read the docs (DOCS_TESTS)
    package: bool  # the built wheel, and examples/gitops with it
    touched: list[str]  # the examples that tests/integration/ alone checks
    tests: list[str]  # the examples whose tests run
    check: list[str]  # the examples that `owpp check` reads
    live: list[str]  # the examples whose live tests run, or [ALL]

    def commands(self) -> list[str]:
        out = []
        if self.owpp:
            out.append("uv run pytest -n auto")
        if self.integration:
            files = " ".join([*self.docs_tests(), "tests/integration"])
            ids = " ".join(self.touched)
            out.append(f'uv run pytest -n auto {files} --examples "{ids}"')
        if self.tests:
            out.append(f"uv run owpp test --dir {EXAMPLES} {' '.join(self.tests)} -- -n auto")
        if self.check:
            out.append(f"uv run owpp check --strict --dir {EXAMPLES} {' '.join(self.check)}")
        return out

    def docs_tests(self) -> tuple[str, ...]:
        return DOCS_TESTS if self.docs else ()

    def outputs(self) -> list[str]:
        """For $GITHUB_OUTPUT. The ids are folder names in this repository: see `example_ids`."""
        return [
            f"owpp={json.dumps(self.owpp)}",
            f"integration={json.dumps(self.integration)}",
            f"docs={' '.join(self.docs_tests())}",
            f"package={json.dumps(self.package)}",
            f"touched={' '.join(self.touched)}",
            f"check={' '.join(self.check)}",
            f"live={' '.join(self.live)}",
            f"checks={json.dumps(bool(self.integration or self.check))}",
        ]


def example_ids(root: Path) -> list[str]:
    found = (path.parent.name for path in (root / EXAMPLES).glob("*/plugin.yaml"))
    return sorted(name for name in found if re.fullmatch(r"[a-z0-9_]+", name))


def jobs(root: Path, ids: list[str]) -> list[dict[str, str]]:
    """CI's jobs for the tests of these examples: one for each example that has tests, or one for
    each part of them. The example with the most tests comes first, as it takes the longest."""
    sizes = {}
    for id in ids:
        files = (root / EXAMPLES / id / "tests").rglob("*.py")
        found = (TEST.findall(path.read_text(encoding="utf-8")) for path in files)
        sizes[id] = sum(map(len, found))
    out = []
    for id in sorted((id for id in ids if sizes[id]), key=lambda id: -sizes[id]):
        parts = min(MOST_PARTS, -(-sizes[id] // PART_SIZE))
        for n in range(1, parts + 1):
            part = f"{n}/{parts}"
            out.append({"name": f"{id} {part}" if parts > 1 else id, "id": id, "part": part})
    return out


def with_live_tests(root: Path) -> set[str]:
    """The examples that a test in tools/live is marked with."""
    found: set[str] = set()
    for path in (root / "tools/live").glob("test_*.py"):
        found.update(re.findall(r'mark\.example\("([a-z0-9_]+)"\)', path.read_text()))
    return found


def plan(files: list[str], examples: list[str], live_tested: set[str]) -> Plan:
    """The tests for a change of `files`, in a repository with these `examples`, of which those in
    `live_tested` have live tests."""
    owpp = integration = docs = gitops = all_live = False
    touched: set[str] = set()
    live: set[str] = set()
    tests: set[str] = set()
    check: set[str] = set()
    for file in files:
        folder, _, inside = file.removeprefix(f"{EXAMPLES}/").partition("/")
        if file.startswith("examples/legacy/"):
            continue  # no job tests a legacy example
        if file.startswith("examples/gitops/"):  # CI's `package` job checks its plugins
            integration = gitops = True
            continue
        if DOCS.match(file):
            integration = docs = True
            continue
        if SHOTS.match(file):
            integration = True
            continue
        if (own := EXAMPLE_LIVE.match(file)) and own["id"] in examples:
            integration = True
            live.update({own["id"]} & live_tested)
            continue
        if file.startswith(f"{EXAMPLES}/") and inside:
            integration = True
            touched.update({folder} & set(examples))
            if folder in examples and inside not in PAGES:  # one that was removed has no tests
                tests.add(folder)
                check.add(folder)
                if not inside.startswith("tests/") or file in LIVE_IN_EXAMPLES:
                    live.update({folder} & live_tested)
            continue
        owpp = True
        all_live = all_live or bool(LIVE.match(file)) or file.startswith("src/owpp/live/")
        if file in COMMANDS or (file not in EVERYTHING and OWPP_ONLY.match(file)):
            continue
        check.update(examples)
        if file not in CHECKERS:
            tests.update(examples)
            all_live = all_live or file != ".github/workflows/ci.yml"
    return Plan(
        owpp,
        integration and not owpp,
        docs and not owpp,
        owpp or gitops,
        [] if owpp else sorted(touched),
        sorted(tests),
        sorted(check),
        [ALL] if all_live else sorted(live),
    )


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
    chosen = plan(files, examples, with_live_tests(ROOT))
    lines = chosen.commands()
    if github:
        lines = [*chosen.outputs(), f"jobs={json.dumps(jobs(ROOT, chosen.tests))}"]
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
