# What the board needs from the site that a repository is on, the same for GitHub, GitLab and Forgejo.
# Each site has a file that asks for it with the site's own command-line tool: shared/github.py,
# shared/gitlab.py and shared/forgejo.py. The README has the table that compares them.

from __future__ import annotations

import json
import re
import secrets
import shlex
from base64 import b64decode
from collections.abc import Sequence
from typing import Any, NamedTuple

from pydantic import BaseModel, Field

from shared.boards import FORGES, BoardError, Issue, Ticket
from shared.machine import Shell

# Runs commands one after the other, up to the first that fails. Each can read the body of a request on
# its standard input. After each comes a line with $1, its exit code and what it printed, in base64: a
# terminal has one output for all, and changes some of it. Other lines are what the command said on its
# error output.
RUN_ALL = """
exec 3>&1
mark=$1
run() {
  out=$(printf %s "$BANJO_BODY" | "$@" 2>&3)
  code=$?
  printf '\\n%s%s:' "$mark" "$code"
  printf %s "$out" | base64 | tr -d '\\n'
  echo
  [ "$code" = 0 ] || exit 0
}
"""


class Remark(BaseModel):
    """A comment on an issue or a pull request."""

    id: Ticket
    body: str = ""
    author: str = ""
    mine: bool = False  # the board's owner wrote it
    trusted: bool = False  # its author may give an agent work: anyone can comment on a public issue
    created: str = ""
    reply_to: Ticket | None = None  # the comment it answers, if the site says


class Pull(BaseModel):
    """A pull request, or a merge request on GitLab."""

    number: int
    branch: str = ""
    sha: str = ""  # the last commit of the branch
    base: str = ""
    is_open: bool = True
    merged: bool = False
    draft: bool = False
    title: str = ""
    body: str = ""
    # Only from `open_pulls`, for the reviews of shared/reviewer.py.
    asked: bool = False  # the board's owner has to review it, and did not yet
    trusted: bool = False  # its author can write to the repository


class LineRemark(BaseModel):
    """A reviewer's comment on a line of a file."""

    path: str
    line: int | None = None
    body: str = ""


class Review(BaseModel):
    """A review that asks for changes, if its author did not take that back."""

    id: int
    author: str
    trusted: bool = False  # its author can write to the repository
    sha: str = (
        ""  # the commit that it is about, or "" for an earlier one that the site does not say
    )
    url: str = ""
    body: str = ""


class Hook(BaseModel):
    """A webhook of the repository."""

    id: int
    url: str = ""
    works: bool | None = None  # whether the last delivery arrived. None: the site does not say.
    events: list[str] = Field(default_factory=list)


class NotInstalled(BoardError):
    """The machine does not have the command-line tool."""


class Answer(NamedTuple):
    """What a command answered."""

    code: int
    out: str
    said: str  # on its error output


class Asking(Shell):
    """Commands whose whole answer counts, such as those of an API."""

    def not_installed(self) -> BoardError:
        """The command is not on the machine."""
        raise NotImplementedError

    async def ask(self, *commands: Sequence[str], body: Any = None, what: str = "") -> list[Answer]:
        """What the commands answer, one after the other, up to the first that fails. The body goes in
        through the environment, so that no text of an issue is ever part of a command."""
        said_first = commands[0][2:] if commands[0][0] == "env" else commands[0]
        mark, what = f"banjo-{secrets.token_hex(8)}:", what or " ".join(said_first[:2])
        script = RUN_ALL + "\n".join(f"run {shlex.join(command)}" for command in commands)
        env = {"BANJO_BODY": "" if body is None else json.dumps(body)}
        output = await self.run(shlex.join(["sh", "-c", script, "sh", mark]), what, env)
        answers, said = [], []
        for line in output.splitlines():
            found = re.fullmatch(rf"{mark}(\d+):([A-Za-z0-9+/=]*)\s*", line)
            if not found:
                said.append(line.rstrip())
                continue
            out = b64decode(found[2]).decode("utf-8", "replace")
            answers.append(Answer(int(found[1]), out, "\n".join(said).strip()))
            said = []
        if not answers or (len(answers) < len(commands) and answers[-1].code == 0):
            raise BoardError(f"{what} gave no full answer: {output[-200:]}")
        if answers[-1].code == 127:
            raise self.not_installed()
        return answers


class Forge(Asking):
    """One repository, through the command-line tool of its site, as the user that it is signed in
    as."""

    key = ""  # in FORGES
    sign_in = ""  # how a person signs in, after "Sign in"
    ci_files: tuple[str, ...] = ()  # a change of these changes what CI checks

    def __init__(self, user, machine_id: str, repo: str = "", host: str = ""):
        super().__init__(user, machine_id)
        self.repo, self.host = repo, host or FORGES[self.key].home
        self._me = ""

    @property
    def title(self) -> str:
        return FORGES[self.key].title

    @property
    def server(self) -> str:
        """The address of the site."""
        return self.host if "://" in self.host else f"https://{self.host}"

    def unusable(self, problem: str, first: str = "Sign in") -> BoardError:
        """The tool cannot do anything here yet: what the user has to do."""
        return BoardError(
            f"The {self.title} CLI {problem} on the board's machine. {first} {self.sign_in}"
        )

    def not_installed(self) -> BoardError:
        cli = FORGES[self.key].cli
        return NotInstalled(
            str(self.unusable("is not installed", f"Install `{cli}` there, and sign in"))
        )

    async def me(self) -> str:
        """The owner's name on the site. It has no case. Asked once for each step."""
        if not self._me:
            self._me = (await self.login()).lower()
        return self._me

    def not_an_issue(self) -> BoardError:
        return BoardError(f"{self.title} did not answer with an issue.")

    # What each site does in its own way

    async def login(self) -> str:
        """Who the tool is signed in as: the board acts as this user."""
        raise NotImplementedError

    async def hosts(self) -> list[str]:
        """The servers that the tool is signed in to."""
        raise NotImplementedError

    async def search(self, query: str, everywhere: bool) -> list[dict]:
        """Repositories that match, the user's own unless `everywhere`. Without words, those of
        theirs that changed last."""
        raise NotImplementedError

    async def open_issues(self) -> list[Issue]:
        raise NotImplementedError

    async def issue(self, number: Ticket) -> Issue:
        raise NotImplementedError

    async def can_merge(self, login: str, branch: str) -> bool:
        """Whether the site lets this person merge into the branch. False when it does not say it."""
        raise NotImplementedError

    async def may_give_work(self, login: str, branch: str) -> bool:
        """Whether an agent may start by itself on an issue of this author. It can label its own issue
        on some sites, so the label does not say it. The board's owner always may."""
        return bool(login) and (
            login.lower() == await self.me() or await self.can_merge(login, branch)
        )

    async def comments(self, number: Ticket) -> list[Remark]:
        """The oldest first."""
        raise NotImplementedError

    async def change(self, number: Ticket, labels: list[str], state: str = "") -> None:
        """Give the issue exactly these labels, which the repository can lack. With `state`, open or
        close it, as completed."""
        raise NotImplementedError

    async def assign(self, number: Ticket, mine: bool) -> None:
        """Assign the issue to the owner, or take it from them. The other assignees stay."""
        raise NotImplementedError

    async def labels(self) -> dict[str, str]:
        """The repository's labels, with what each one is for."""
        raise NotImplementedError

    async def make_label(self, name: str, color: str, about: str) -> None:
        raise NotImplementedError

    async def create(self, title: str, body: str, labels: list[str], mine: bool) -> int:
        """A new issue. Returns its number."""
        raise NotImplementedError

    async def block(self, number: Ticket, by: Ticket) -> None:
        """Make an issue wait for another one, with the site's own link between them."""
        raise NotImplementedError

    async def say(self, number: Ticket, body: str) -> Ticket | None:
        """Comment as the owner. Returns the comment's id, if the answer has it."""
        raise NotImplementedError

    async def find_pull(self, branch: str) -> int | None:
        """The pull request that is open for a branch of this repository."""
        raise NotImplementedError

    async def open_pull(self, branch: str, base: str, title: str, text: str) -> int:
        raise NotImplementedError

    async def pull(self, number: int) -> Pull:
        raise NotImplementedError

    async def open_pulls(self) -> list[Pull]:
        """The open pull requests, without their texts. Those of other people say whether the owner is
        asked to review them: each site has its own way to say that a request has its review."""
        raise NotImplementedError

    async def checks(self, pull: Pull) -> list[dict[str, str]]:
        """The checks of the last commit: the name, the link, and whether it is `running`, `failed` or
        `passed`."""
        raise NotImplementedError

    async def ci(self, pull: Pull) -> tuple[str, list[str]]:
        """What CI says of the last commit, before a merge: "passed", "failed" with the names of what
        failed, "running", or "none" when nothing passed or failed."""
        raise NotImplementedError

    async def more_checks_come(self, pull: Pull) -> bool:
        """Whether CI runs that has checks which `checks` cannot list yet."""
        return False

    async def reviews(self, pull: Pull) -> list[Review]:
        """The reviews that ask for changes now."""
        raise NotImplementedError

    async def line_remarks(self, pull: Pull, reviews: list[Review]) -> dict[int, list[LineRemark]]:
        """The comments on lines that belong to these reviews, by the id of the review."""
        raise NotImplementedError

    async def changes_requested(self, pull: Pull) -> bool:
        """Whether a reviewer's last verdict asks for changes."""
        return bool(await self.reviews(pull))

    async def files(self, pull: Pull) -> list[str]:
        """The files that a pull request changes, with the old name of a renamed one."""
        raise NotImplementedError

    async def changes_ci(self, files: list[str]) -> bool:
        """Whether a change of these files changes what CI checks."""
        return any(file.startswith(self.ci_files) for file in files)

    async def merge(self, pull: Pull) -> None:
        """Merge the pull request, only if its last commit is still this one."""
        raise NotImplementedError

    async def hooks(self) -> list[Hook]:
        raise NotImplementedError

    async def add_hook(self, url: str, secret: str) -> None:
        raise NotImplementedError

    async def remove_hook(self, id: int) -> None:
        raise NotImplementedError

    async def renew_hook(self, hook: Hook) -> None:
        """Let a webhook from an older version report all that the board follows now."""


def one_line(text: str | None) -> str:
    """The name of a check, so that it is only a name wherever it shows."""
    return " ".join(re.sub(r"[<>`\[\]]", " ", text or "").split())[:120]


def link_of(url: str | None) -> str:
    """A link that a service gave, if it is one and nothing else."""
    return url if url and re.fullmatch(r"https?://[^\s<>`()\[\]]{1,500}", url) else ""


def check_entry(name: str | None, url: str | None, state: str) -> dict[str, str]:
    return {"name": one_line(name), "url": link_of(url), "state": state}
