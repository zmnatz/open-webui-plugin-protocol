# Git and `gh` on the machine that has the repository's checkout.

from __future__ import annotations

import json
import re
import shlex
from base64 import b64decode
from typing import Any
from urllib.parse import urlencode

from shared.boards import Board, BoardError, NotFinished, Ticket
from shared.owner import owner_request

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

    async def read(self, path: str, **query: Any) -> list[dict]:
        """What GitHub's REST API has at this path: the items of a list, from all of its pages, or the
        one object."""
        if query:
            path += "?" + urlencode(query)
        pages = ["--paginate"] if "per_page" in query else []
        command = shlex.join(["gh", "api", *pages, path, "--jq", LINES])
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
        await self.git("worktree", "prune")  # forget one whose folder somebody deleted
        await self.git("fetch", "origin", base)
        if await self.has_worktree(issue):
            return path
        if await self.git("branch", "--list", branch):
            await self.git("worktree", "add", path, branch)
        else:
            await self.git("worktree", "add", "-b", branch, path, f"origin/{base}")
        return path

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

    async def push(self, issue: Ticket) -> None:
        branch = self.board.branch(issue)
        await self.git(
            "push", "origin", f"HEAD:refs/heads/{branch}", cwd=self.board.worktree(issue)
        )

    async def has_worktree(self, issue: Ticket) -> bool:
        listed = await self.git("worktree", "list", "--porcelain")
        return f"branch refs/heads/{self.board.branch(issue)}" in listed.splitlines()

    async def remove_unused(self, issue: Ticket) -> None:
        """A worktree that nobody worked in. One with changes or commits stays."""
        path, base = self.board.worktree(issue), f"origin/{self.board.base}"
        if not await self.has_worktree(issue) or await self.git("status", "--porcelain", cwd=path):
            return
        if await self.git("rev-list", "--count", f"{base}..HEAD", cwd=path) == "0":
            await self.remove_worktree(issue, await self.git("rev-parse", "HEAD", cwd=path))

    async def remove_worktree(self, issue: Ticket, merged_sha: str) -> None:
        """After the merge. Git refuses a worktree with changes, and the branch goes only when all
        of it was in the pull request."""
        await self.git("worktree", "remove", self.board.worktree(issue))
        branch = self.board.branch(issue)
        if merged_sha and await self.git("rev-parse", branch) == merged_sha:
            await self.git("branch", "-D", branch)
