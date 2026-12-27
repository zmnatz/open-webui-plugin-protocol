# Git and `gh` on the machine that has the repository's checkout.

from __future__ import annotations

import json
import re
import shlex

from shared.boards import Board, BoardError
from shared.owner import owner_request


class Machine:
    """Git and `gh` on the owner's machine, with the credentials they have there."""

    def __init__(self, user, board: Board):
        self.user, self.board = user, board

    async def run(self, command: str, what: str, env: dict | None = None) -> str:
        from open_webui.utils.machines import get_machine_json

        result = await get_machine_json(
            await owner_request(self.user),
            self.user,
            {"machine_id": self.board.machine_id},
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
        if result.get("exit_code") != 0:
            raise BoardError(f"{what} failed: {output[-1000:]}")
        return output

    async def git(self, *arguments: str, cwd: str | None = None) -> str:
        command = shlex.join(["git", "-C", cwd or self.board.directory, *arguments])
        what = next(a for a in arguments if a != "-c" and "=" not in a)
        return await self.run(command, f"git {what}")

    async def gh(self, *arguments: str) -> str:
        return await self.run(shlex.join(["gh", *arguments]), f"gh {arguments[0]}")

    async def gh_api(self, method: str, path: str, body: dict) -> str:
        """One REST request. Returns the page of what it changed. The body goes in through the
        environment, so that no text of an issue is ever part of a command."""
        request = shlex.join(["gh", "api", "-X", method, path, "--input", "-", "--jq", ".html_url"])
        return await self.run(
            f'printf %s "$REPO_BOARD_BODY" | {request}',
            f"gh api {method} {path}",
            {"REPO_BOARD_BODY": json.dumps(body)},
        )

    async def check(self) -> None:
        """Refuses a directory that is not a checkout of the board's repository."""
        url = await self.git("remote", "get-url", "origin")
        path = re.sub(r"\.git$", "", url.splitlines()[-1].strip())
        if not re.search(rf"[/:]{re.escape(self.board.repo)}$", path, re.IGNORECASE):
            raise BoardError(f"{self.board.directory} is not a checkout of {self.board.repo}.")

    async def add_worktree(self, issue: int) -> str:
        path, base = self.board.worktree(issue), self.board.base
        await self.git("fetch", "origin", base)
        await self.git("worktree", "add", "-b", self.board.branch(issue), path, f"origin/{base}")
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

    async def changed_files(self, issue: int) -> list[str]:
        """What the issue's worktree changed since it left the base branch, committed or not."""
        path = self.board.worktree(issue)
        base = await self.git("merge-base", f"origin/{self.board.base}", "HEAD", cwd=path)
        quiet = ("-c", "core.quotePath=false")
        changed = await self.git(*quiet, "diff", "--name-only", base, cwd=path)
        new = await self.git(*quiet, "ls-files", "--others", "--exclude-standard", cwd=path)
        return sorted({*changed.splitlines(), *new.splitlines()})

    async def finished_work(self, issue: int) -> str:
        """The commit to push. Refuses work that is not committed, or no work at all."""
        path = self.board.worktree(issue)
        if await self.git("status", "--porcelain", cwd=path):
            raise BoardError("The agent left changes that it did not commit.")
        branch = await self.git("branch", "--show-current", cwd=path)
        if branch != self.board.branch(issue):
            raise BoardError("The agent left the issue's branch.")
        made = await self.git("rev-list", "--count", f"origin/{self.board.base}..HEAD", cwd=path)
        if int(made) == 0:
            raise BoardError("The agent made no commits.")
        return await self.git("rev-parse", "HEAD", cwd=path)

    async def push(self, issue: int) -> None:
        branch = self.board.branch(issue)
        await self.git(
            "push", "origin", f"HEAD:refs/heads/{branch}", cwd=self.board.worktree(issue)
        )

    async def has_worktree(self, issue: int) -> bool:
        path = self.board.worktree(issue)
        listed = await self.git("worktree", "list", "--porcelain")
        return f"worktree {path}" in listed.splitlines()

    async def remove_worktree(self, issue: int, merged_sha: str) -> None:
        """After the merge. Git refuses a worktree with changes, and the branch goes only when all
        of it was in the pull request."""
        await self.git("worktree", "remove", self.board.worktree(issue))
        branch = self.board.branch(issue)
        if merged_sha and await self.git("rev-parse", branch) == merged_sha:
            await self.git("branch", "-D", branch)
