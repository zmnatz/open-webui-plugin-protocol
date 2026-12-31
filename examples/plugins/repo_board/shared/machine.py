# Git and `gh` on the machine that has the repository's checkout.

from __future__ import annotations

import json
import re
import shlex
from base64 import b64decode
from contextlib import suppress
from typing import Any
from urllib.parse import urlencode

from shared.boards import Board, BoardError, Conflicts, NotFinished, Ticket
from shared.owner import owner_request

# What marks the Docker objects of an issue. Compose sets the second one itself.
LABEL = "com.open-webui.repo-board"
COMPOSE = "com.docker.compose.project"
# How to find each kind of object, and how to remove it. Containers go first: they use the others.
DOCKER = (
    (("ps", "-aq"), ("rm", "-f", "-v")),
    (("network", "ls", "-q"), ("network", "rm")),
    (("volume", "ls", "-q"), ("volume", "rm")),
    (("images", "-q"), ("image", "rm")),
)

# What `gh api` prints: a marked line for each item of the answer. `gh` can print hints too, and a
# terminal has one output for all. In base64, a terminal changes nothing in the text of an issue.
MARK = "repo-board:"
END = f"{MARK}end"  # after each page: without it, the answer is not all there
LINES = f'(if type == "array" then .[] else . end | "{MARK}" + (tojson | @base64)), "{END}"'


class Shell:
    """Commands on the owner's machine, and GitHub through its `gh`. Open-WebUI's own Git features use
    the same sign-in."""

    def __init__(self, user, machine_id: str):
        self.user, self.machine_id = user, machine_id

    async def run(self, command: str, what: str, env: dict | None = None) -> str:
        from open_webui.utils.machines import get_machine_json

        result = await get_machine_json(
            await owner_request(self.user),
            self.user,
            {"machine_id": self.machine_id},
            "/execute?wait=300",
            method="POST",
            body={
                "command": command,
                "env": {
                    "GIT_TERMINAL_PROMPT": "0",
                    "GIT_PAGER": "cat",  # the machine runs commands in a terminal
                    "GH_PAGER": "cat",
                    "GH_PROMPT_DISABLED": "1",
                    "GH_NO_UPDATE_NOTIFIER": "1",
                    "NO_COLOR": "1",
                    **(env or {}),
                },
            },
        )
        if not result:
            raise BoardError("The board's machine did not answer.")
        output = "".join(part.get("data", "") for part in result.get("output") or []).strip()
        code = result.get("exit_code")
        if what.startswith("gh ") and code in (4, 127):
            problem = "is not signed in" if code == 4 else "is not installed"
            raise BoardError(
                f"The GitHub CLI {problem} on the board's machine. It needs `gh auth login` there."
            )
        if code is None:
            raise BoardError(f"{what} was not done after 5 minutes.")
        if code != 0:
            raise BoardError(f"{what} failed: {output[-1000:]}")
        if result.get("truncated"):
            raise BoardError(f"The answer of {what} is too long for the machine's log.")
        return output

    async def read(self, path: str, pick: str = ".", **query: Any) -> list[dict]:
        """What GitHub's REST API has at this path: the items of a list, from all of its pages, or the
        one object. `pick` is a jq filter for each page."""
        if query:
            path += "?" + urlencode(query)
        pages = ["--paginate"] if "per_page" in query else []
        command = shlex.join(["gh", "api", *pages, path, "--jq", f"{pick} | {LINES}"])
        output = await self.run(command, f"gh api {path}")
        lines = [line.strip() for line in output.splitlines()]
        if END not in lines:
            raise BoardError(f"gh api {path} gave no full answer: {output[-200:]}")
        items = [x for x in lines if x.startswith(MARK) and x != END]
        return [json.loads(b64decode(x[len(MARK) :])) for x in items]

    async def write(self, method: str, path: str, body: dict) -> str:
        """One change. Returns the page of what it changed. The body goes in through the environment,
        so that no text of an issue is ever part of a command."""
        request = shlex.join(["gh", "api", "-X", method, path, "--input", "-", "--jq", ".html_url"])
        return await self.run(
            f'printf %s "$REPO_BOARD_BODY" | {request}',
            f"gh api {method} {path}",
            {"REPO_BOARD_BODY": json.dumps(body)},
        )

    async def login(self) -> str:
        """Who `gh` is signed in as: the board acts as this GitHub user."""
        return (await self.read("user"))[0]["login"]


class Machine(Shell):
    """Git in the checkout and the worktrees of a board, with the credentials of the machine."""

    def __init__(self, user, board: Board):
        super().__init__(user, board.machine_id)
        self.board = board

    async def git(self, *arguments: str, cwd: str | None = None) -> str:
        command = shlex.join(["git", "-C", cwd or self.board.directory, *arguments])
        what = next(a for a in arguments if a != "-c" and "=" not in a)
        return await self.run(command, f"git {what}")

    async def check(self) -> None:
        """Refuses a directory that is not a checkout of the board's repository."""
        url = await self.git("remote", "get-url", "origin")
        path = re.sub(r"\.git$", "", url.splitlines()[-1].strip())
        if not re.search(rf"[/:]{re.escape(self.board.repo)}$", path, re.IGNORECASE):
            raise BoardError(f"{self.board.directory} is not a checkout of {self.board.repo}.")

    async def add_worktree(self, issue: Ticket) -> str:
        """A new one from the latest base. What an earlier try left behind stays, to go on from."""
        path, branch, base = self.board.worktree(issue), self.board.branch(issue), self.board.base
        await self.make_folders(issue)
        await self.git("worktree", "prune")  # forget one whose folder somebody deleted
        await self.git("fetch", "origin", base)
        # In a rebase that somebody has to finish, the worktree is on no branch.
        there = f"test -e {shlex.quote(f'{path}/.git')} && echo yes || true"
        if await self.has_worktree(issue) or await self.run(there, "test"):
            return path
        if await self.git("branch", "--list", branch):
            await self.git("worktree", "add", path, branch)
        else:
            await self.git("worktree", "add", "-b", branch, path, f"origin/{base}")
        return path

    async def copy_base(self, issue: Ticket) -> None:
        """The files of the latest base in a folder of their own, without Git: an agent that only reads
        has nothing there to commit in or to push from."""
        path, base = self.board.copy_for(issue), self.board.base
        await self.remove_copy(issue)
        await self.git("fetch", "origin", base)
        await self.run(shlex.join(["mkdir", "-p", path]), "mkdir")
        # Not `git archive`: that leaves out the files that .gitattributes keeps from a release.
        git = ["git", "-C", self.board.directory]
        steps = (
            [*git, "read-tree", f"origin/{base}"],
            [*git, "checkout-index", "-a", f"--prefix={path}/"],
        )
        command = " && ".join(shlex.join(step) for step in steps)
        await self.run(command, "git checkout-index", {"GIT_INDEX_FILE": f"{path}.index"})
        await self.run(shlex.join(["rm", "-f", "--", f"{path}.index"]), "rm")

    async def remove_copy(self, issue: Ticket) -> None:
        path = self.board.copy_for(issue)
        await self.run(shlex.join(["rm", "-rf", "--", path, f"{path}.index"]), "rm")

    async def files(self) -> list[str]:
        """The files of the repository, as the checkout has them on the base branch."""
        base = f"origin/{self.board.base}"
        found = await self.git("-c", "core.quotePath=false", "ls-tree", "-r", "--name-only", base)
        return found.splitlines()

    async def working_files(self) -> list[str]:
        """The files that are in the checkout now, committed or not."""
        listed = ("ls-files", "--cached", "--others", "--exclude-standard")
        return (await self.git("-c", "core.quotePath=false", *listed)).splitlines()

    async def changed_files(self, issue: Ticket) -> list[str]:
        """What the issue's worktree changed since it left the base branch, committed or not."""
        path = self.board.worktree(issue)
        base = await self.git("merge-base", f"origin/{self.board.base}", "HEAD", cwd=path)
        quiet = ("-c", "core.quotePath=false")
        changed = await self.git(*quiet, "diff", "--name-only", base, cwd=path)
        new = await self.git(*quiet, "ls-files", "--others", "--exclude-standard", cwd=path)
        return sorted({*changed.splitlines(), *new.splitlines()})

    async def finished_work(self, issue: Ticket) -> str:
        """The commit to push. Refuses work that is not committed, or no work at all."""
        path = self.board.worktree(issue)
        if await self.git("status", "--porcelain", cwd=path):
            raise NotFinished("The agent left changes that it did not commit.")
        branch = await self.git("branch", "--show-current", cwd=path)
        if branch != self.board.branch(issue):
            raise NotFinished("The agent left the issue's branch.")
        made = await self.git("rev-list", "--count", f"origin/{self.board.base}..HEAD", cwd=path)
        if int(made) == 0:
            raise NotFinished("The agent made no commits.")
        return await self.git("rev-parse", "HEAD", cwd=path)

    async def rebase(self, issue: Ticket) -> None:
        """Put the issue's commits on top of the latest base. On a conflict, the worktree stays as it
        was."""
        path, base = self.board.worktree(issue), f"origin/{self.board.base}"
        await self.git("fetch", "origin", self.board.base, cwd=path)
        if await self.git("rev-list", "--count", f"HEAD..{base}", cwd=path) == "0":
            return
        # The agent can commit under a name of its own, on a machine where git has none.
        who = (await self.git("log", "-1", "--format=%cn%n%ce", cwd=path)).splitlines()
        settings = [f"user.name={who[0]}", f"user.email={who[-1]}", "rebase.updateRefs=false"]
        options = [part for setting in settings for part in ("-c", setting)]
        try:
            await self.git(*options, "rebase", base, cwd=path)
        except BoardError:
            unmerged = ("diff", "--name-only", "--diff-filter=U")
            files = await self.git("-c", "core.quotePath=false", *unmerged, cwd=path)
            with suppress(BoardError):  # it can have failed before it began
                await self.git("rebase", "--abort", cwd=path)
            if not files:
                raise
            raise Conflicts(
                f"The work conflicts with the latest {self.board.base} in "
                f"{', '.join(files.splitlines())}. Run `git rebase {base}` in {path}, and resolve it."
            ) from None
        if await self.git("rev-list", "--count", f"{base}..HEAD", cwd=path) == "0":
            raise NotFinished(f"All that the agent changed is on {self.board.base} already.")

    async def push(self, issue: Ticket, replace: bool = False) -> None:
        """With `replace`, the branch on GitHub can be from before a rebase. It is replaced only if this
        worktree had its last commit: what another person pushed there stays."""
        path, branch = self.board.worktree(issue), f"refs/heads/{self.board.branch(issue)}"
        lease = []
        if replace:
            listed = await self.git("ls-remote", "origin", branch, cwd=path)
            there = re.search(rf"^([0-9a-f]+)\s+{re.escape(branch)}\s*$", listed, re.MULTILINE)
            had = await self.git("log", "--walk-reflogs", "--format=%H", branch, cwd=path)
            if there and there[1] in had.split():
                lease = [f"--force-with-lease={branch}:{there[1]}"]
        await self.git("push", *lease, "origin", f"HEAD:{branch}", cwd=path)

    async def has_worktree(self, issue: Ticket) -> bool:
        listed = await self.git("worktree", "list", "--porcelain")
        return f"branch refs/heads/{self.board.branch(issue)}" in listed.splitlines()

    async def remove_unused(self, issue: Ticket) -> None:
        """A worktree that nobody worked in. One with changes or commits stays."""
        path, base = self.board.worktree(issue), f"origin/{self.board.base}"
        if not await self.has_worktree(issue) or await self.git("status", "--porcelain", cwd=path):
            return
        if await self.git("rev-list", "--count", f"{base}..HEAD", cwd=path) == "0":
            head = await self.git("rev-parse", "HEAD", cwd=path)
            await self.git("worktree", "remove", path)
            if await self.git("rev-parse", self.board.branch(issue)) == head:
                await self.git("branch", "-D", self.board.branch(issue))

    async def remove_worktree(
        self, issue: Ticket, pull: int | None, pull_head: str, merged: bool
    ) -> str:
        """Once the work is over. Returns why the worktree stays, or "". It stays when it has files
        that are not committed, or commits that are not on the remote. Ignored files, such as `.venv`,
        go with it. The local branch goes only when all of it was merged."""
        path, branch = self.board.worktree(issue), self.board.branch(issue)
        await self.git("worktree", "prune")
        if await self.run(f"test -e {shlex.quote(path)} && echo yes || true", "test"):
            if await self.git("status", "--porcelain", cwd=path):
                return f"The worktree {path} stays: it has files that are not committed."
            await self.git("fetch", "--prune", "origin")
            if pull:  # GitHub keeps the commits of a pull request, also without its branch
                with suppress(BoardError):
                    await self.git("fetch", "origin", f"refs/pull/{pull}/head")
            there = ["--remotes=origin", *([pull_head] if pull_head else [])]
            count = ("rev-list", "--count", "--ignore-missing", "HEAD", "--not", *there)
            if await self.git(*count, cwd=path) != "0":
                return f"The worktree {path} stays: it has commits that are not pushed."
            await self.git("worktree", "remove", path)
        there = merged and pull_head and await self.git("branch", "--list", branch)
        if there and await self.git("rev-parse", branch) == pull_head:
            await self.git("branch", "-D", branch)
        return ""

    async def make_folders(self, issue: Ticket) -> None:
        caches, temp = self.board.caches(issue), self.board.temp(issue)
        folders = shlex.join(["mkdir", "-p", f"{caches}/uv", f"{caches}/npm"])
        await self.run(f"{folders} && {shlex.join(['mkdir', '-p', '-m', '700', temp])}", "mkdir")

    async def remove_folders(self, issue: Ticket) -> None:
        """The issue's own caches and temporary files. Shared caches are never touched."""
        folders = [self.board.caches(issue), self.board.temp(issue)]
        await self.run(shlex.join(["rm", "-rf", "--", *folders]), "rm")

    async def docker(self, *arguments: str) -> str:
        what = " ".join(a for a in arguments[:2] if not a.startswith("-"))
        return await self.run(shlex.join(["docker", *arguments]), f"docker {what}")

    async def remove_docker(self, issue: Ticket) -> str:
        """The containers, networks, volumes, images and build cache of the issue. Returns why
        something stays, or "". Only what has the issue's name goes: there is no prune."""
        if not await self.run("command -v docker || true", "command"):
            return ""
        project, left = self.board.project(issue), []
        for find, remove in DOCKER:
            found = set()
            for label in (LABEL, COMPOSE):
                listed = await self.docker(*find, "--filter", f"label={label}={project}")
                found |= {line for line in listed.splitlines() if line and " " not in line}
            if found:
                try:
                    await self.docker(*remove, *sorted(found))
                except BoardError as e:  # in use, for example: the others still go
                    left.append(str(e))
        # A builder of its own holds the build cache of the issue.
        inspect = shlex.join(["docker", "buildx", "inspect", project])
        if await self.run(f"{inspect} >/dev/null 2>&1 && echo yes || true", "docker buildx"):
            await self.docker("buildx", "rm", project)
        return " ".join(left)
