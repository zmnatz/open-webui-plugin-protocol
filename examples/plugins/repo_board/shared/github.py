# The repository's issues and pull requests on GitHub.

from __future__ import annotations

import json
import re
from typing import Any

from shared.boards import COLUMNS, Board, BoardError, Issue, load_boards
from shared.machine import Machine
from shared.owner import call_mcp

# How a tracker says that this connection may not write: GitHub's status, or no such tool, which is
# how a read-only connection looks. Or it shows a form and waits for somebody to submit it, because
# Open-WebUI can show one: nobody is there, and GitHub's server says that it changed nothing.
# Anything else, such as a timeout, may have done its work.
REFUSED = re.compile(
    r":\s*40[34]\b|not accessible|unknown tool|tool .*not (?:found|available)|read-only|scope"
    r"|interactive form .* has NOT been (updated|created) yet",
    re.IGNORECASE | re.DOTALL,
)


async def search_repos(user, query: str, everywhere: bool, server: str = "github") -> list[dict]:
    """Repositories that match, the user's own unless `everywhere`. Without words, those of theirs
    that changed last."""
    words = [query.strip()] if query.strip() else []
    if not everywhere or not words:
        login = (await call_mcp(user, server, "get_me"))["login"]
        words += [f"user:{login}", "fork:true"]
    order = {} if query.strip() else {"sort": "updated", "order": "desc"}
    found = await call_mcp(
        user, server, "search_repositories", query=" ".join(words), perPage=20, **order
    )
    if not isinstance(found, dict) or "items" not in found:
        raise BoardError(f"{server} did not list the repositories.")
    boards = {board.repo.lower() for board in await load_boards(user.id)}
    return [
        {
            "repo": repo["full_name"],
            "description": repo.get("description") or "",
            "default_branch": repo.get("default_branch") or "",
            "private": bool(repo.get("private")),
            "open_issues": repo.get("open_issues_count", 0),
            "has_board": repo["full_name"].lower() in boards,
        }
        for repo in found["items"] or []
        if not repo.get("archived")  # its issues are read-only
    ]


class Tracker:
    """The repository's issues, through the GitHub MCP server that the owner is connected to."""

    def __init__(self, user, board: Board):
        self.user, self.board = user, board
        self.owner, self.name = board.repo.split("/")
        self.machine = Machine(user, board)

    async def call(self, tool: str, **arguments: Any) -> Any:
        return await call_mcp(self.user, self.board.server, tool, **arguments)

    async def _repo(self, tool: str, **arguments: Any) -> Any:
        return await self.call(tool, owner=self.owner, repo=self.name, **arguments)

    async def _write(self, tool: str, method: str, path: str, body: dict, arguments: dict) -> Any:
        """A change, through the MCP server. When the connection may not make it, the same change
        through `gh` on the board's machine: `method`, `path` and `body` are its REST request."""
        try:
            return await self._repo(tool, **arguments)
        except Exception as refused:
            if not REFUSED.search(str(refused)):
                raise
            why = await self.gh_problem()
            if why:
                raise BoardError(
                    f"{self.board.server} refused {tool} ({refused}), and {why}"
                ) from refused
        return await self.machine.gh_api(method, f"repos/{self.board.repo}/{path}", body)

    async def gh_problem(self) -> str:
        """Why `gh` on the machine cannot stand in for the connection, or "". It must be the same
        GitHub user: nothing is ever written as somebody else."""
        try:
            login = await self.machine.gh("api", "user", "--jq", ".login")
        except BoardError:
            return "gh is not signed in on the board's machine."
        login, me = login.splitlines()[-1].strip() if login else "", await self.me()
        return "" if login.lower() == me.lower() else f"gh is signed in as {login}, not {me}."

    def _issue(self, raw: Any) -> Issue:
        if not isinstance(raw, dict) or "number" not in raw:
            raise BoardError(f"{self.board.server} did not answer with an issue.")

        def names(items, key):
            return [i if isinstance(i, str) else i.get(key, "") for i in items or []]

        return Issue(
            number=raw["number"],
            title=raw.get("title") or f"Issue {raw['number']}",
            body=raw.get("body") or "",
            state=(raw.get("state") or "open").lower(),
            state_reason=(raw.get("state_reason") or "").lower(),
            # The list of issues leaves it out.
            url=raw.get("html_url")
            or f"https://github.com/{self.board.repo}/issues/{raw['number']}",
            labels=names(raw.get("labels"), "name"),
            assignees=names(raw.get("assignees"), "login"),
            updated=raw.get("updated_at") or "",
        )

    async def me(self) -> str:
        return (await self.call("get_me"))["login"]

    async def open_issues(self) -> list[Issue]:
        issues, after = [], {}
        while True:
            page = await self._repo("list_issues", state="OPEN", perPage=100, **after)
            if not isinstance(page, dict) or "issues" not in page:
                raise BoardError(f"{self.board.server} did not list the issues.")
            issues += [self._issue(raw) for raw in page["issues"] or []]
            info = page.get("pageInfo") or {}
            if not info.get("hasNextPage"):
                return issues
            after = {"after": info["endCursor"]}

    async def issue(self, number: int) -> Issue:
        found = await self._repo("issue_read", method="get", issue_number=number)
        # GitHub's server answers {"issue": {...}}, and older ones the issue itself.
        return self._issue(found.get("issue", found) if isinstance(found, dict) else found)

    async def comments(self, number: int) -> list[dict]:
        comments: list[dict] = []
        for page in range(1, 100):
            found = await self._repo(
                "issue_read", method="get_comments", issue_number=number, perPage=100, page=page
            )
            # GitHub's server answers {"comments": [...]}, and older ones the list itself.
            found = found if isinstance(found, list) else (found or {}).get("comments") or []
            comments += found
            if len(found) < 100:
                break
        return comments

    async def move(self, issue: Issue, column: str, reopen: bool = False) -> Issue:
        """Change the state label, which is what moves the card. Reads the issue first, because
        the call replaces all of its labels. `reopen` is for a person who moves a finished one."""
        if column not in [c["id"] for c in COLUMNS]:
            raise BoardError(f"There is no column {column}.")
        issue = await self.issue(issue.number)
        change: dict[str, Any] = {"labels": issue.labels_for(column)}
        if column == "done":
            change |= {"state": "closed", "state_reason": "completed"}
        elif reopen and issue.state == "closed" and column != "wontfix":
            change |= {"state": "open"}
        await self._write(
            "issue_write",
            "PATCH",
            f"issues/{issue.number}",
            change,
            {"method": "update", "issue_number": issue.number, **change},
        )
        return issue.model_copy(
            update={
                "labels": change["labels"],
                "state": change.get("state", issue.state),
                "state_reason": change.get("state_reason", issue.state_reason),
            }
        )

    async def comment(self, number: int, text: str) -> int | None:
        """What the plugin itself has to say."""
        return await self.say(number, f"> *This was generated by AI (Repo Board).*\n\n{text}")

    async def say(self, number: int, body: str) -> int | None:
        """Comment as the owner. Returns the comment's id on GitHub, if the answer has it."""
        made = await self._write(
            "add_issue_comment",
            "POST",
            f"issues/{number}/comments",
            {"body": body},
            {"issue_number": number, "body": body},
        )
        found = re.search(r"#issuecomment-(\d+)", json.dumps(made))
        return int(found.group(1)) if found else None

    async def open_pull(self, issue: Issue, branch: str, title: str = "", text: str = "") -> int:
        """Opens the pull request, or finds the one that is open for the branch, and leaves that one
        as it is. The merge must close the issue, so the text always says so."""
        found = await self._repo("list_pull_requests", state="open", head=f"{self.owner}:{branch}")
        # GitHub's server answers {"results": [...]}, and older ones the list itself.
        pulls = found if isinstance(found, list) else (found or {}).get("results") or []
        for pull in pulls:
            if (pull.get("head") or {}).get("ref") == branch:
                return pull["number"]
        text = text[:60_000] or "The agent did not describe this change. See its commits."
        if not re.search(
            rf"\b(?:close|fix|resolve)[sd]?(?:es|ed)?:? #{issue.number}\b", text, re.I
        ):
            text = f"Closes #{issue.number}\n\n{text}"
        pull = {
            "title": title[:250] or issue.title,
            "head": branch,
            "base": self.board.base,
            "body": f"{text}\n\n> *This was generated by AI (Repo Board).*",
        }
        made = await self._write("create_pull_request", "POST", "pulls", pull, pull)
        # The server answers with the new pull request's URL.
        number = re.search(r"/pull/(\d+)", json.dumps(made))
        if not number:
            raise BoardError("The tracker did not say which pull request it opened.")
        return int(number.group(1))

    async def pull(self, number: int) -> dict:
        return await self._repo("pull_request_read", method="get", pullNumber=number)
