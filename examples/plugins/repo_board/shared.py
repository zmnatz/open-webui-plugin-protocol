# What the function (the schedule) and the tool (creating a board) share: the columns, the calls to
# the issue tracker and the machine, and the sync. Everything here acts as the board's owner.

from __future__ import annotations

import asyncio
import json
import logging
import re
import shlex
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from fnmatch import fnmatchcase
from typing import Any, Literal
from uuid import NAMESPACE_URL, uuid5

from pydantic import BaseModel, Field, field_validator

from owpp.lib import PLUGIN_ID, plugin_app, plugin_claim, plugin_unclaim

# The columns, in order. An open issue's column is the label with the column's id, so the ids are
# the label names. "done" has no label: it is an issue closed as completed.
COLUMNS = [
    {"id": "needs-triage", "name": "Needs triage", "glyph": "backlog", "color": "gray"},
    {"id": "needs-info", "name": "Needs info", "glyph": "waiting", "color": "amber"},
    {"id": "ready-for-agent", "name": "Ready for agent", "glyph": "todo", "color": "blue"},
    {"id": "ready-for-human", "name": "Ready for human", "glyph": "todo", "color": "gray"},
    {"id": "in-progress", "name": "In progress", "glyph": "in_progress", "color": "amber"},
    {"id": "in-review", "name": "In review", "glyph": "in_progress", "color": "violet"},
    {"id": "done", "name": "Done", "glyph": "done", "color": "violet"},
    {"id": "wontfix", "name": "Won't fix", "glyph": "canceled", "color": "gray"},
]
STATE_LABELS = [column["id"] for column in COLUMNS if column["id"] != "done"]
DATA_KEY = "repo_board"  # what a task's `data` keeps about its issue
ON_ITS_WAY = 60  # seconds that a card moved by hand stays before the sync puts it back
LOST_AFTER = 300  # a run with no sign of life for this many seconds died with its process


# How a tracker says that this connection may not write: GitHub's status, or no such tool, which is
# how a read-only connection looks. Or it shows a form and waits for somebody to submit it, because
# Open-WebUI can show one: nobody is there, and GitHub's server says that it changed nothing.
# Anything else, such as a timeout, may have done its work.
REFUSED = re.compile(
    r":\s*40[34]\b|not accessible|unknown tool|tool .*not (?:found|available)|read-only|scope"
    r"|interactive form .* has NOT been (updated|created) yet",
    re.IGNORECASE | re.DOTALL,
)


class BoardError(Exception):
    """Something the user can act on: its text is shown to them."""


class WorkSettings(BaseModel):
    """The function's valves that the tool obeys, too."""

    WORK_ISSUES: bool = Field(
        default=False,
        description=(
            "Let agents work the issues labelled ready-for-agent. Off, the boards only show "
            "the issues."
        ),
    )
    MAX_RUN_MINUTES: int = Field(
        default=120,
        ge=1,
        description="Hand an issue to a person when its agent is not done after this long.",
    )


class Part(BaseModel):
    """One part of the system, on the architecture diagram."""

    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    name: str = Field(min_length=1, max_length=80, pattern=r"^[^\n]*$")
    paths: list[str] = Field(default_factory=list)  # as in .gitignore: src/game/, src/*.css
    shape: Literal["rectangle", "cylinder", "cloud", "person", "hexagon"] = "rectangle"
    area: str = Field(default="", max_length=80, pattern=r"^[^\n]*$")  # the frame around it

    @property
    def node(self) -> str:
        return f"part-{self.id}"

    def match(self, file: str) -> int:
        """How closely it names the file: the length of the pattern that fits best, or 0."""

        def fits(path: str) -> bool:
            # Next.js has files like pages/[id].tsx: a bracket is only a bracket.
            pattern = path.replace("[", "[[]")
            return fnmatchcase(file, f"{pattern}*" if path.endswith("/") else pattern)

        return max((len(path) for path in self.paths if fits(path)), default=0)


class Board(BaseModel):
    """One repository's board, kept in its owner's own user valves, which only they can write."""

    folder_id: str = ""
    repo: str  # owner/name
    server: str = "github"  # the id of the MCP connection
    machine_id: str
    model: str  # an agent model, "agent:<machine>:<provider>:<model>"
    directory: str  # the repository's checkout on the machine
    base: str
    only_mine: bool = True  # pick up only issues that are assigned to the owner
    canvas_id: str = ""  # the architecture diagram, once somebody made one
    parts: list[Part] = Field(default_factory=list)
    layout: int = 0  # the LAYOUT of tool.py that the diagram has
    # Comments on the cards from before this moment (in nanoseconds) stay here: nobody who wrote
    # them knew that they would go to GitHub.
    comments_since: int = 0

    @field_validator("repo")
    @classmethod
    def _repo(cls, value: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", value):
            raise ValueError("use owner/name")
        return value

    @field_validator("base")
    @classmethod
    def _base(cls, value: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./-]*", value) or ".." in value:
            raise ValueError("not a branch name")
        return value

    @field_validator("directory")
    @classmethod
    def _directory(cls, value: str) -> str:
        if not value.startswith("/") or value.rstrip("/") == "":
            raise ValueError("use the absolute path of the checkout")
        return value.rstrip("/")

    def part_of(self, file: str) -> Part | None:
        """The part that names the file most closely."""
        best = max(self.parts, key=lambda part: part.match(file), default=None)
        return best if best and best.match(file) else None

    def branch(self, issue: int) -> str:
        return f"agent/issue-{issue}"

    def worktree(self, issue: int) -> str:
        return f"{self.directory}-worktrees/issue-{issue}"


class Issue(BaseModel):
    number: int
    title: str
    body: str = ""
    state: str = "open"
    state_reason: str = ""
    url: str = ""
    labels: list[str] = Field(default_factory=list)
    assignees: list[str] = Field(default_factory=list)
    updated: str = ""  # also changes with a new comment

    @property
    def state_labels(self) -> list[str]:
        return [label for label in STATE_LABELS if label in self.labels]

    @property
    def column(self) -> str:
        """The column the labels put it in. Nothing is guessed: an open issue with no state label,
        or with two that disagree, needs triage."""
        if self.state == "closed":
            dropped = self.state_reason in ("not_planned", "duplicate") or "wontfix" in self.labels
            return "wontfix" if dropped else "done"
        return self.state_labels[0] if len(self.state_labels) == 1 else "needs-triage"

    def labels_for(self, column: str) -> list[str]:
        """Its labels once it is in `column`: that state label, and all that are not states."""
        kept = [label for label in self.labels if label not in STATE_LABELS]
        return kept if column == "done" else [*kept, column]


# ---- the owner's boards --------------------------------------------------------------------------


async def load_boards(user_id: str) -> list[Board]:
    from open_webui.models.functions import Functions

    stored = await Functions.get_user_valves_by_id_and_user_id(PLUGIN_ID, user_id) or {}
    return [Board(**board) for board in stored.get("boards") or []]


async def save_boards(user_id: str, boards: list[Board]) -> None:
    from open_webui.models.functions import Functions

    stored = await Functions.get_user_valves_by_id_and_user_id(PLUGIN_ID, user_id) or {}
    stored["boards"] = [board.model_dump() for board in boards]
    await Functions.update_user_valves_by_id_and_user_id(PLUGIN_ID, user_id, stored)


async def change_board(user_id: str, folder_id: str, **changes: Any) -> None:
    """Change one board. Reads them again first: another step can have changed them."""
    boards = await load_boards(user_id)
    await save_boards(
        user_id,
        [b.model_copy(update=changes) if b.folder_id == folder_id else b for b in boards],
    )


@asynccontextmanager
async def claimed(key: str, seconds: int = 120):
    """One at a time, on all workers. Waits for its turn."""
    deadline = time.monotonic() + seconds
    while not await plugin_claim(key, seconds):
        if time.monotonic() > deadline:
            raise BoardError("Another step on this card takes too long. Try again.")
        await asyncio.sleep(0.2)
    try:
        yield
    finally:
        await plugin_unclaim(key)


def in_background(job) -> None:
    """Run it without the caller. The set keeps the run: the event loop does not. It is the
    server's, so it also outlives this module, which every deploy replaces."""
    state = plugin_app().state
    if not hasattr(state, "repo_board_runs"):
        state.repo_board_runs = set()
    run = asyncio.get_running_loop().create_task(job)
    state.repo_board_runs.add(run)
    run.add_done_callback(state.repo_board_runs.discard)


# ---- acting as the owner -------------------------------------------------------------------------


async def owner_of(user_id: str):
    """The user, if they may still run things while they are away: the check Open-WebUI makes
    before each run of an automation."""
    from open_webui.models.config import Config
    from open_webui.utils.access_control import has_permission
    from open_webui.utils.auth import get_verified_user_by_id

    user = await get_verified_user_by_id(user_id)
    if user is None:
        return None
    if user.role != "admin" and not await has_permission(
        user.id, "features.automations", await Config.get("user.permissions")
    ):
        return None
    return user


async def owner_request(user):
    """A request signed in as the owner, as Open-WebUI builds one for an automation. Make a new one
    for each step: its token lasts an hour."""
    from fastapi.security import HTTPAuthorizationCredentials
    from open_webui.models.auths import Auths
    from open_webui.utils.auth import create_token
    from open_webui.utils.subagents import build_internal_request

    auth = await Auths.get_auth_by_id(user.id)
    if auth is None:
        raise BoardError("The board's owner no longer exists.")
    token = create_token(
        data={"id": user.id, "typ": "automation", "session_stamp": auth.session_stamp},
        expires_delta=timedelta(hours=1),
    )
    request = await build_internal_request(plugin_app(), "/api/v1/automations/internal")
    request.state.token = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    request.state.enable_api_keys = False
    return request


async def call_tool(user, source: dict, **arguments: Any) -> Any:
    """One tool that the user has access to, called as them and without a model."""
    from open_webui.utils.oauth import get_system_oauth_token
    from open_webui.utils.tools import call_tool_source

    request = await owner_request(user)
    extra = {
        "__user__": user.model_dump(),
        "__request__": request,
        "__metadata__": {},
        "__event_emitter__": None,
        "__event_call__": None,
        "__oauth_token__": await get_system_oauth_token(request, user),
    }
    return await call_tool_source(request, user, source, arguments, extra, {})


async def call_mcp(user, server: str, tool: str, **arguments: Any) -> Any:
    """One tool of an MCP server that the user is connected to."""
    source = {"type": "mcp", "server_id": server, "name": tool}
    return await call_tool(user, source, **arguments)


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


# ---- the board -----------------------------------------------------------------------------------


async def board_tasks(folder_id: str) -> dict[int, Any]:
    """The folder's tasks that are issues, by issue number."""
    from open_webui.internal.db import get_async_db_context
    from open_webui.models.tasks import Task, TaskModel
    from sqlalchemy import select

    async with get_async_db_context() as db:
        rows = (await db.scalars(select(Task).where(Task.folder_id == folder_id))).all()
        tasks = [TaskModel.model_validate(row) for row in rows]
    return {
        task.data[DATA_KEY]["issue"]: task
        for task in tasks
        if ((task.data or {}).get(DATA_KEY) or {}).get("issue")
    }


async def show_issue(user, board: Board, issue: Issue, task: Any = None) -> Any:
    """Make the card match the issue. The issue wins: a card that somebody moved by hand goes back,
    unless the move is still on its way to the issue. The card keeps the column that the issue had,
    which is how a move by hand shows."""
    from open_webui.models.tasks import TaskForm, Tasks

    wanted = {
        "title": f"#{issue.number} {issue.title}",
        "description": f"{issue.url}\n\n{issue.body}".strip(),
        "status": issue.column,
    }
    if task is None:
        form = TaskForm(
            folder_id=board.folder_id,
            data={DATA_KEY: {"issue": issue.number, "column": issue.column}},
            **wanted,
        )
        return await Tasks.insert_new_task(user.id, form, COLUMNS)
    task = (
        await Tasks.get_task_by_id(task.id) or task
    )  # it can have changed since the caller read it
    kept = task.data[DATA_KEY]
    changes: dict[str, Any] = {k: value for k, value in wanted.items() if getattr(task, k) != value}
    if kept.get("column") != issue.column:
        changes["data"] = {**task.data, DATA_KEY: {**kept, "column": issue.column}}
    elif moved_by_hand(task) and now() - task.status_at < ON_ITS_WAY:
        changes.pop("status", None)
    if changes:
        task = await Tasks.update_task(task.id, user.id, changes, COLUMNS)
        if changes.keys() != {"data"}:
            await tell_browsers(user, task)
    await place_chats(user, task)
    return task


def moved_by_hand(task: Any) -> bool:
    """Whether the card is in another column than its issue was at the last sync."""
    return (task.data[DATA_KEY].get("column") or task.status) != task.status


async def put_back(user, task: Any) -> None:
    """Undo a move by hand."""
    from open_webui.models.tasks import Tasks

    change = {"status": task.data[DATA_KEY]["column"]}
    task = await Tasks.update_task(task.id, user.id, change, COLUMNS)
    await place_chats(user, task)
    await tell_browsers(user, task)


async def tell_browsers(user, task: Any) -> None:
    """Show the change on boards that are open. Open-WebUI does this only for its own changes."""
    from open_webui.internal.db import get_async_db_context
    from open_webui.routers.tasks import notify_task_change

    try:
        async with get_async_db_context() as db:
            await notify_task_change(task, user.id, db)
    except Exception:  # they show it when they load again
        logging.getLogger(__name__).debug("Repo Board: open boards were not told", exc_info=True)


async def place_chats(user, task: Any) -> None:
    """Put the chats of a card in the card's column. A chat has a column of its own."""
    from open_webui.internal.db import get_async_db_context
    from open_webui.models.chats import Chat, Chats
    from open_webui.socket.main import sio
    from sqlalchemy import select

    async with get_async_db_context() as db:
        found = select(Chat.id, Chat.meta).where(
            Chat.task_id == task.id, Chat.folder_id == task.folder_id, Chat.user_id == user.id
        )
        chats = (await db.execute(found)).all()
    for chat_id, meta in chats:
        if (meta or {}).get("folder_status") != task.status:
            await Chats.update_chat_folder_status_by_id(
                chat_id, task.folder_id, user.id, task.status
            )
            await sio.emit(
                "events",
                {"chat_id": chat_id, "data": {"type": "chat:list"}},
                room=f"user:{user.id}",
            )


async def note(user, task_id: str, **values: Any) -> Any:
    """Keep something about the run with the card: its chat, its pull request, why it stopped."""
    from open_webui.models.tasks import Tasks

    task = await Tasks.get_task_by_id(task_id)
    if task is None:
        raise BoardError("The issue's card was deleted.")
    data = dict(task.data or {})
    data[DATA_KEY] = {**(data.get(DATA_KEY) or {}), **values}
    return await Tasks.update_task(task_id, user.id, {"data": data}, COLUMNS)


async def sync_board(user, board: Board) -> dict[int, tuple[Issue, Any]]:
    """Bring every card up to date. Returns the open issues with their cards."""
    tracker = Tracker(user, board)
    tasks = await board_tasks(board.folder_id)
    shown = {}
    for issue in await tracker.open_issues():
        shown[issue.number] = (
            issue,
            await show_issue(user, board, issue, tasks.pop(issue.number, None)),
        )
    for number, task in tasks.items():  # no longer open: ask what became of the ones that moved
        if task.status not in ("done", "wontfix"):
            await show_issue(user, board, await tracker.issue(number), task)
    return shown


# ---- comments ------------------------------------------------------------------------------------


async def sync_comments(user, board: Board, number: int, task: Any, updated: str = "") -> dict:
    """New comments go both ways between an issue and its card. To GitHub go only the owner's own
    comments: it would show anybody else's as the owner's, and agents trust those. With `updated`,
    the issue is read only when it changed since the last time.

    A comment's `meta` has the id that it has on GitHub, or None while it is on its way."""
    from open_webui.internal.db import get_async_db_context
    from open_webui.models.comments import Comment
    from open_webui.models.config import Config
    from open_webui.models.tasks import Tasks
    from open_webui.routers.comments import changed
    from sqlalchemy import select

    if not await Config.get("comments.enable"):
        return {}
    if not board.comments_since:
        board.comments_since = time.time_ns()
        await change_board(user.id, board.folder_id, comments_since=board.comments_since)

    async def change(id: str, **values: Any) -> None:
        async with get_async_db_context() as db:
            comment = await db.get(Comment, id)
            if comment is not None and not comment.deleted_at:
                for name, value in values.items():
                    setattr(comment, name, value)
                await db.commit()

    state = plugin_app().state
    if not hasattr(state, "repo_board_seen"):
        state.repo_board_seen = {}  # by card: when its issue last changed. Lost with the process.
    result = {"from_github": 0, "to_github": 0}
    async with claimed(f"comments:{task.id}"):
        task = await Tasks.get_task_by_id(task.id) or task
        async with get_async_db_context() as db:
            here = select(Comment).where(
                Comment.resource_type == "task", Comment.resource_id == task.id
            )
            mine = (await db.scalars(here.order_by(Comment.created_at))).all()
        waiting = [
            c
            for c in mine
            if c.user_id == user.id
            and not c.deleted_at
            and c.created_at >= board.comments_since
            and (c.meta or {}).get(DATA_KEY, {}).get("id") is None
        ]
        if updated and state.repo_board_seen.get(task.id) == updated and not waiting:
            return result
        tracker = Tracker(user, board)
        theirs, me = await tracker.comments(number), (await tracker.me()).lower()

        # The ids of comments sent from here are with the card as well: a deleted comment has no
        # meta, and must not come back from GitHub.
        sent = set((task.data[DATA_KEY] or {}).get("sent") or [])
        known = {(c.meta or {}).get(DATA_KEY, {}).get("id"): c for c in mine} | dict.fromkeys(sent)
        ids = {c.id for c in mine}

        async def arrived(comment: Any, id: int) -> None:
            await change(comment.id, meta={**(comment.meta or {}), DATA_KEY: {"id": id}})
            known[id] = comment
            sent.add(id)

        # On its way when something went wrong: maybe it did arrive.
        for comment in [c for c in waiting if DATA_KEY in (c.meta or {})]:
            for other in theirs:
                same = (other.get("body") or "").split() == comment.content.split()
                if same and other["id"] not in known and author(other).lower() == me:
                    await arrived(comment, other["id"])
                    waiting.remove(comment)
                    break

        for place, other in enumerate(theirs):  # which keeps the order within a second
            body, login = (other.get("body") or "").strip(), author(other)
            by_me = login.lower() == me
            text = body if by_me else f"[{login}](https://github.com/{login}) on GitHub:\n\n{body}"
            old = known.get(other["id"])
            if other["id"] in known:
                # An edit on GitHub. What was written here stays as it is here.
                if old is not None and other["id"] not in sent and old.content != text and body:
                    await change(old.id, content=text, updated_at=time.time_ns())
                    result["from_github"] += 1
                continue
            id = str(uuid5(NAMESPACE_URL, f"{board.repo}#{task.id}/{other['id']}"))
            if id in ids or not body:  # the user deleted it here
                continue
            async with get_async_db_context() as db:
                db.add(
                    Comment(
                        id=id,
                        # GitHub's people are nobody here: such a comment has no author.
                        user_id=user.id if by_me else None,
                        resource_type="task",
                        resource_id=task.id,
                        content=text,
                        meta={DATA_KEY: {"id": other["id"]}},
                        created_at=(at := nanoseconds(other.get("created_at")) + place),
                        updated_at=at,
                    )
                )
                await db.commit()
            result["from_github"] += 1

        try:
            for comment in waiting:
                await change(comment.id, meta={**(comment.meta or {}), DATA_KEY: {"id": None}})
                id = await tracker.say(number, comment.content)
                result["to_github"] += 1
                if id:
                    await arrived(comment, id)
        finally:
            if sent != set((task.data[DATA_KEY] or {}).get("sent") or []):
                await note(user, task.id, sent=sorted(sent))
            if any(result.values()):
                await changed("task", task.id)
        if updated:
            state.repo_board_seen[task.id] = updated
    return result


def author(comment: dict) -> str:
    return (comment.get("user") or {}).get("login") or "ghost"


def nanoseconds(when: str | None) -> int:
    try:
        return int(datetime.fromisoformat(when or "").timestamp()) * 10**9
    except ValueError:
        return time.time_ns()


# ---- making a board ------------------------------------------------------------------------------


async def own_folder(user, wanted: str) -> Any:
    """The user's folder with this id, link or name."""
    from open_webui.models.folders import Folders

    folders = await Folders.get_folders_by_user_id(user.id)
    id = wanted.strip().rstrip("/").split("/")[-1]
    found = [f for f in folders if f.id == id] or [
        f for f in folders if f.name.lower() == wanted.strip().lower()
    ]
    if not found:
        names = ", ".join(sorted(f.name for f in folders)[:30]) or "none"
        raise BoardError(f"You have no folder {wanted}. Your folders: {names}.")
    if len(found) > 1:
        ids = ", ".join(f.id for f in found)
        raise BoardError(f"Several of your folders have the name {wanted}. Use an id: {ids}.")
    return found[0]


async def adopt_folder(user, folder: Any, board: Board) -> None:
    """Give a folder the board's columns. All that is in it stays: cards and chats go to the column
    that is closest to the one they are in. Its own machine and directory stay, if it has them."""
    from open_webui.internal.db import get_async_db_context
    from open_webui.models.chats import Chat, Chats
    from open_webui.models.folders import Folders, FolderUpdateForm
    from open_webui.models.tasks import Tasks, matching_status, status_glyph, task_statuses
    from sqlalchemy import select

    old, data = task_statuses(folder.meta), folder.data or {}
    form = {"meta": {"statuses": COLUMNS}}
    if not any(data.get(k) for k in ("machine_id", "terminal_id", "working_directory")):
        form["data"] = {"machine_id": board.machine_id, "working_directory": board.directory}
    if not await Folders.update_folder_by_id_and_user_id(
        folder.id, user.id, FolderUpdateForm(**form)
    ):
        raise BoardError("Open-WebUI did not change the folder.")
    await Tasks.remap_statuses(folder.id, old, COLUMNS)
    async with get_async_db_context() as db:
        chats = (
            await db.execute(select(Chat.id, Chat.meta).where(Chat.folder_id == folder.id))
        ).all()
    ids = [column["id"] for column in COLUMNS]
    for chat_id, meta in chats:
        status = (meta or {}).get("folder_status")
        if status and status not in ids:
            closest = matching_status(COLUMNS, status_glyph(old, status))
            await Chats.update_chat_folder_status_by_id(chat_id, folder.id, None, closest)


DUTY = re.compile(r"\n*<repo-board>.*?</repo-board>", re.DOTALL)


async def tell_chats(user, board: Board) -> None:
    """The folder's instructions, which every chat in it gets, tell to keep the diagram true. Only
    the board's own block changes: the user's instructions stay. No text of an issue or of an agent
    goes in here."""
    from open_webui.models.folders import Folders, FolderUpdateForm

    folder = await Folders.get_folder_by_id_and_user_id(board.folder_id, user.id)
    if folder is None or not board.canvas_id:
        return
    before = (folder.data or {}).get("system_prompt") or ""
    duty = f"""<repo-board>
This folder is the Repo Board of {board.repo}. The canvas {board.canvas_id} in it shows the \
architecture of the repository, and the tickets in work on it.

Keep the canvas true to the work. A change is not finished while the canvas shows the system as it \
was before. That is so when you add, remove, rename or move a part of the system, change what calls \
or feeds what, or add source files that no part has. Then update the canvas before you say that you \
are done:

- With the Repo Board tool: `read_architecture`, then `update_architecture` with only what changed.
- When you work an issue of the board: as the issue's message says.
- Otherwise: say in your last message what is to change on the canvas.

Do not draw the parts with `manage_canvas`: the board replaces them.
</repo-board>"""
    after = f"{DUTY.sub('', before).strip()}\n\n{duty}".strip()
    if after != before:
        form = FolderUpdateForm(data={"system_prompt": after})
        await Folders.update_folder_by_id_and_user_id(folder.id, user.id, form)


async def create_board(user, board: Board, folder_name: str = "", check=None) -> Board:
    """Make the board, in a new folder or in one that the user has. `check` is the caller's own
    last check: when it raises, nothing was made or changed."""
    from open_webui.models.folders import FolderForm, Folders
    from open_webui.routers.folders import check_folders_permission

    if await owner_of(user.id) is None:
        raise BoardError("You need the permission to use automations: a board works on its own.")
    boards = await load_boards(user.id)
    for other in boards:
        if other.repo.lower() == board.repo.lower() and await Folders.get_folder_by_id_and_user_id(
            other.folder_id, user.id
        ):
            raise BoardError(f"You already have a board for {board.repo}.")
    await check_folders_permission(await owner_request(user), user)
    folder = await own_folder(user, folder_name) if folder_name.strip() else None
    if folder and (taken := next((b.repo for b in boards if b.folder_id == folder.id), None)):
        raise BoardError(f"The folder {folder.name} is the board of {taken} already.")
    await Machine(user, board).check()
    # Read first, so that a repository it cannot read leaves no folder behind, or a changed one.
    await Tracker(user, board).open_issues()
    if check:
        await check()
    if folder:
        await adopt_folder(user, folder, board)
    else:
        folder = await Folders.insert_new_folder(
            user.id,
            FolderForm(
                name=board.repo,
                data={"machine_id": board.machine_id, "working_directory": board.directory},
                meta={"statuses": COLUMNS},
            ),
        )
        if folder is None:
            raise BoardError("Open-WebUI did not create the folder.")
    board = board.model_copy(update={"folder_id": folder.id, "comments_since": time.time_ns()})
    others = [b for b in boards if b.repo.lower() != board.repo.lower()]
    await save_boards(user.id, [*others, board])
    await sync_board(user, board)
    return board


def now() -> int:
    return int(time.time())
