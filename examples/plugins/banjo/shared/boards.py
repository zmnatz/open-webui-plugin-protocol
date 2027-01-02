# What a board, an issue and a part of the diagram are, and where a user's boards are kept.

from __future__ import annotations

import asyncio
import hashlib
import re
import time
from collections.abc import Callable
from contextlib import asynccontextmanager
from fnmatch import fnmatchcase
from typing import Any, Literal, NamedTuple

from pydantic import BaseModel, Field, field_validator, model_validator

from owpp.lib import PLUGIN_ID, plugin_app, plugin_claim, plugin_unclaim

# The columns, in order. An open issue's column is the label with the column's id, so the ids are
# the label names. Two have no label: "done" is an issue closed as completed, and "blocked" is one that
# waits for others. Its label says where it goes after that.
# Open-WebUI puts a new task in the first column with the glyph "todo", when nobody chose one. That
# must not be ready-for-agent: an agent would start on it.
COLUMNS = [
    {"id": "needs-triage", "name": "Needs triage", "glyph": "todo", "color": "gray"},
    {"id": "needs-info", "name": "Needs info", "glyph": "waiting", "color": "amber"},
    {"id": "blocked", "name": "Blocked", "glyph": "waiting", "color": "red"},
    {"id": "ready-for-agent", "name": "Ready for agent", "glyph": "todo", "color": "blue"},
    {"id": "ready-for-human", "name": "Ready for human", "glyph": "todo", "color": "gray"},
    {"id": "in-progress", "name": "In progress", "glyph": "in_progress", "color": "amber"},
    {"id": "in-review", "name": "In review", "glyph": "in_progress", "color": "violet"},
    {"id": "done", "name": "Done", "glyph": "done", "color": "violet"},
    {"id": "wontfix", "name": "Won't fix", "glyph": "canceled", "color": "gray"},
]
STATE_LABELS = [column["id"] for column in COLUMNS if column["id"] not in ("done", "blocked")]
TRIAGED_IN = STATE_LABELS[:2]  # where a task shows the answer of its triage: nobody decided yet
FINISHED = ("done", "wontfix")
NEW_IN = STATE_LABELS[:4]  # where a new issue can start: nobody works on it, and it is open
DATA_KEY = "banjo"  # what a task's `data` keeps about its issue
ON_ITS_WAY = 60  # seconds that a task moved by hand stays before the sync puts it back
LOST_AFTER = 300  # a run with no sign of life for this many seconds died with its process
# An issue with this label says that its pull request can be merged without a review, once CI passed.
LOW_STAKES = "low-stakes"
# A label that starts with this says which feature the issue is part of: part-of:feat/night. The rest is
# the branch that the feature is built on. The task has a tag with the same name.
FEATURE_LABEL = "part-of:"
BRANCH = r"[A-Za-z0-9_][A-Za-z0-9_./-]*"


class Site(NamedTuple):
    """What differs between the sites that keep repositories, apart from their commands."""

    title: str
    cli: str  # the command of its command-line tool
    home: str  # the host of a board that names none
    pull: str  # the page of a pull request, after the repository's
    head: str  # where git finds the commits of a pull request, also without its branch


FORGES = {
    "github": Site("GitHub", "gh", "github.com", "/pull/{}", "refs/pull/{}/head"),
    "gitlab": Site(
        "GitLab", "glab", "gitlab.com", "/-/merge_requests/{}", "refs/merge-requests/{}/head"
    ),
    "forgejo": Site("Forgejo", "tea", "codeberg.org", "/pulls/{}", "refs/pull/{}/head"),
}


# An issue's number, or its key in a tracker that has keys, such as OWL-12.
Ticket = int | str
KEY = r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}"  # it is part of the branch and of the worktree's path


class BoardError(Exception):
    """Something the user can act on: its text is shown to them."""


class NotFinished(BoardError):
    """The work itself is not ready, so another try with the same work fails too."""


class Conflicts(NotFinished):
    """The work changes the same lines as the latest base, so git cannot join them by itself."""

    def __init__(self, text: str, target: str, command: str):
        super().__init__(text)
        self.target, self.command = target, command  # the branch, and the rebase that stopped


class WorkSettings(BaseModel):
    """The function's valves that the tool obeys, too."""

    WORK_ISSUES: bool = Field(
        default=False,
        description=(
            "Start an agent on the issues labelled ready-for-agent, if their author can merge into the "
            "repository. Off, or for another author, each of them gets a chat with the work prepared, "
            "and the agent starts when you answer there. The same is true for a pull request that needs "
            "a change, such as one with a failed check."
        ),
    )
    WORK_ANY_ISSUE: bool = Field(
        default=False,
        description=(
            "Pull every open issue of the repository and work each one labelled ready-for-agent, "
            "also one that is assigned to somebody else or to nobody. Off, a board pulls only the "
            "issues in its owner's scope and works only those assigned to its owner, unless the "
            "board was made for all issues."
        ),
    )
    ASSIGN_NEW_ISSUES: bool = Field(
        default=True,
        description=(
            "Assign the issues that a board makes to its owner, if the task has no other assignee. "
            "Off, they are assigned to nobody, unless the owner assigned the task to themselves. "
            "With WORK_ANY_ISSUE off, most boards leave these alone until you assign them."
        ),
    )
    MERGE_LOW_STAKES: bool = Field(
        default=True,
        description=(
            "Merge the pull request of an issue labelled low-stakes once CI passed. Off, the board "
            "never merges."
        ),
    )
    MAX_RUN_MINUTES: int = Field(
        default=120,
        ge=1,
        description=(
            "Hand an issue to a person when its agent is not done after this long. The time that the "
            "agent waits for you does not count."
        ),
    )
    WAIT_FOR_ANSWER_MINUTES: int = Field(
        default=15,
        ge=0,
        description=(
            "Start the next ready issue when an agent has waited this long for your answer or your "
            "approval. The agent that waits goes on after your answer."
        ),
    )
    MAX_REPAIRS: int = Field(
        default=1,
        ge=0,
        description=(
            "With WORK_ISSUES on, how many times in a row an agent starts by itself on a pull "
            "request that needs a change, such as one with a failed check. After that, you start "
            "it in the chat. The count starts again when the pull request is ready for your review. "
            "With 0, you always start it."
        ),
    )
    REVIEW_PULL_REQUESTS: bool = Field(
        default=True,
        description=(
            "When somebody asks you to review a pull request of an issue, and all its checks "
            "passed, make a chat on the task in which an agent helps you with the review. For an "
            "issue that you neither created nor are assigned to, make it only after somebody "
            "@mentions you or replies to your comment. With WORK_ISSUES on, the agent starts by "
            "itself. Off, it starts when you answer there."
        ),
    )
    JIRA_ISSUES: bool = Field(
        default=False,
        description=(
            "Experimental, and not tested on a real Jira yet. Let a board take its issues from a "
            "project in Jira, in the cloud or on a server of your own. Pull requests stay on the "
            "repository's site. The setup asks which column each status of the project stands for. "
            "Off, no board reads or changes Jira."
        ),
    )


class Part(BaseModel):
    """One part of the system, on the architecture diagram."""

    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    name: str = Field(min_length=1, max_length=80, pattern=r"^[^\n]*$")
    # What it does, for somebody who does not write code. It stands under the name.
    about: str = Field(default="", max_length=120, pattern=r"^[^\n]*$")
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


class Stage(BaseModel):
    """A status of a Jira project, and the columns that it stands for. With more than one, the state
    label of the issue says which."""

    status: str = Field(min_length=1, max_length=255)
    columns: list[str] = Field(min_length=1)

    @field_validator("columns")
    @classmethod
    def _columns(cls, value: list[str]) -> list[str]:
        if strange := [column for column in value if column not in (*STATE_LABELS, "done")]:
            raise ValueError(
                f"no status can stand for {', '.join(strange)}. The columns are: "
                f"{', '.join([*STATE_LABELS, 'done'])}"
            )
        finished = [column in FINISHED for column in value]
        if any(finished) and not all(finished):
            raise ValueError("a status is for open issues or for finished ones, not for both")
        return list(dict.fromkeys(value))


class JiraProject(BaseModel):
    """Where a board has its issues, when they are in Jira."""

    site: str  # its server: owls.atlassian.net, or jira.example.com/jira
    key: str  # such as OWL
    # Which issues of the project the board has. A project can have those of many repositories.
    jql: str
    labels: list[str] = Field(default_factory=list)  # for a new issue, so that the query finds it
    # What the user chose in the setup. A column can be in more than one: the board moves an issue to
    # the first.
    stages: list[Stage]

    @field_validator("site")
    @classmethod
    def _site(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("give the site of Jira, such as owls.atlassian.net")
        scheme, rest = re.fullmatch(r"(https?://)?(.*)", value.strip(), re.IGNORECASE).groups()
        host, _, path = rest.rstrip("/").partition("/")  # a server can have Jira at /jira
        if path and not re.fullmatch(
            r"[A-Za-z0-9_-][A-Za-z0-9._-]*(/[A-Za-z0-9_-][A-Za-z0-9._-]*)*", path
        ):
            raise ValueError("use the address of Jira itself, such as jira.example.com/jira")
        site = server_of(f"{scheme or ''}{host}")
        if site.startswith("http://") and site.endswith(".atlassian.net"):
            raise ValueError("use https: without it, everybody on the way can read the token")
        return f"{site}/{path}" if path else site

    @field_validator("key")
    @classmethod
    def _key(cls, value: str) -> str:
        value = value.strip().upper()
        if not re.fullmatch(r"[A-Z][A-Z0-9_]+", value):
            raise ValueError("use the key of the project in Jira, such as OWL")
        return value

    @field_validator("jql")
    @classmethod
    def _jql(cls, value: str) -> str:
        """It goes between parentheses, and must not end them."""
        value = " ".join(value.split())
        bare = re.sub(r"""\"(?:\\.|[^"\\])*\"|'(?:\\.|[^'\\])*'""", "x", value)
        if not bare:
            raise ValueError("say with a JQL query which issues of the project the board has")
        if re.search(r"\border\s+by\b", bare, re.IGNORECASE):
            raise ValueError("leave out ORDER BY: the board has an order of its own")
        depth = 0
        for sign in bare:
            depth += (sign == "(") - (sign == ")")
            if depth < 0:
                break
        if depth or '"' in bare or "'" in bare:
            raise ValueError("a parenthesis or a quote in the query has no partner")
        return value

    @field_validator("labels")
    @classmethod
    def _labels(cls, value: list[str]) -> list[str]:
        if strange := [x for x in value if not re.fullmatch(r"\S{1,255}", x) or x in STATE_LABELS]:
            raise ValueError(
                f"{', '.join(map(repr, strange))} cannot be a label of each new issue. Jira takes no "
                "spaces, and the state labels are the board's own"
            )
        return list(dict.fromkeys(value))

    @field_validator("stages")
    @classmethod
    def _stages(cls, value: list[Stage]) -> list[Stage]:
        names = [stage.status.lower() for stage in value]
        if twice := sorted({name for name in names if names.count(name) > 1}):
            raise ValueError(f"these are there more than once: {', '.join(twice)}")
        there = {column for stage in value for column in stage.columns}
        if missing := [column for column in (*STATE_LABELS, "done") if column not in there]:
            raise ValueError(f"no status stands for {', '.join(missing)}")
        return value

    def stage(self, status: str) -> Stage | None:
        return next((s for s in self.stages if s.status.lower() == status.lower()), None)

    def column_of(self, status: str, finished: bool, labels: list[str]) -> str:
        """The column of an issue. The status decides, and the state label only among its columns. An
        agent starts on ready-for-agent, so that is never a guess."""
        stage = self.stage(status)
        if stage is None:  # somebody added it to the project after the setup
            return "done" if finished else "needs-triage"
        said = [column for column in stage.columns if column in labels]
        if len(said) == 1:
            return said[0]
        likely = [c for c in ("needs-triage", "done", *stage.columns) if c in stage.columns]
        return next((c for c in likely if c != "ready-for-agent"), stage.columns[0])


class Board(BaseModel):
    """One repository's board, kept in its owner's own user valves, which only they can write."""

    folder_id: str = ""
    repo: str  # owner/name, and on GitLab also group/subgroup/name
    forge: Literal["github", "gitlab", "forgejo"] = "github"  # which kind of site it is on
    host: str = ""  # its server, if it is not the usual one: git.example.com, or http://host:port
    # The command that reaches the repository's own tracker, on the machine. Empty: the site's issues.
    tracker: str = ""
    jira: JiraProject | None = None  # the project in Jira that has the issues instead
    machine_id: str
    model: str  # an agent model, "agent:<machine>:<provider>:<model>"
    directory: str  # the repository's checkout on the machine
    base: str
    only_mine: bool = True  # pick up only issues that are assigned to the owner
    canvas_id: str = ""  # the architecture diagram, once somebody made one
    parts: list[Part] = Field(default_factory=list)
    layout: int = 0  # the LAYOUT of shared/layout.py that the diagram has
    # Comments on the tasks from before this moment (in nanoseconds) stay here: nobody who wrote
    # them knew that they would go to the issue.
    comments_since: int = 0
    # The webhook of shared/hooks.py: the secret that its deliveries show, and whether they arrive.
    hook_secret: str = ""
    hook_works: bool = False
    labelled: bool = False  # the repository has the label `low-stakes`, or the board made it
    # The branch of the feature that one issue is part of. Only on the copy that `within` makes.
    feature: str = Field(default="", exclude=True)

    @field_validator("repo")
    @classmethod
    def _repo(cls, value: str) -> str:
        # No name starts with a dash: a command would read it as an option.
        if not re.fullmatch(r"[A-Za-z0-9_.][A-Za-z0-9_.-]*(/[A-Za-z0-9_.][A-Za-z0-9_.-]*)+", value):
            raise ValueError("use owner/name")
        return value

    @field_validator("host")
    @classmethod
    def _host(cls, value: str) -> str:
        return server_of(value)

    @model_validator(mode="after")
    def _forge(self) -> Board:
        if self.repo.count("/") > 1 and self.forge != "gitlab":
            raise ValueError("use owner/name")
        if self.forge == "github" and self.host not in ("", "github.com"):
            raise ValueError("a board works with github.com only, not with another GitHub server")
        if self.jira and self.tracker:
            raise ValueError(
                "the issues are in Jira or behind the command of a tracker, not in both"
            )
        return self

    @field_validator("base")
    @classmethod
    def _base(cls, value: str) -> str:
        if not is_branch(value):
            raise ValueError("not a branch name")
        return value

    @field_validator("tracker")
    @classmethod
    def _tracker(cls, value: str) -> str:
        if value and not value.startswith("/"):
            raise ValueError("use the absolute path of the command")
        return value

    @field_validator("directory")
    @classmethod
    def _directory(cls, value: str) -> str:
        if not value.startswith("/") or value.rstrip("/") == "":
            raise ValueError("use the absolute path of the checkout")
        return value.rstrip("/")

    def within(self, features: list[str] | None) -> Board:
        """The board for an issue that is part of these features. An issue can go into one branch only."""
        if not features:
            return self
        if len(features) > 1:
            named = ", ".join(f"{FEATURE_LABEL}{feature}" for feature in features)
            raise BoardError(
                f"The issue is part of more than one feature: {named}. Keep one label."
            )
        if not is_branch(features[0]):
            raise BoardError(
                f"{features[0][:80]!r} in the label {FEATURE_LABEL} is not a branch name."
            )
        return self.model_copy(update={"feature": "" if features[0] == self.base else features[0]})

    @property
    def target(self) -> str:
        """The branch that the work starts from, and that its pull request goes into."""
        return self.feature or self.base

    @property
    def elsewhere(self) -> bool:
        """Whether the issues are in another place than the repository's site."""
        return bool(self.tracker or self.jira)

    @property
    def site(self) -> Site:
        return FORGES[self.forge]

    @property
    def server(self) -> str:
        """The host as its command-line tool knows it."""
        return self.host or self.site.home

    @property
    def page(self) -> str:
        """The repository's page."""
        where = self.server if "://" in self.server else f"https://{self.server}"
        return f"{where}/{self.repo}"

    def pull_page(self, number: int) -> str:
        return self.page + self.site.pull.format(number)

    def part_of(self, file: str) -> Part | None:
        """The part that names the file most closely."""
        best = max(self.parts, key=lambda part: part.match(file), default=None)
        return best if best and best.match(file) else None

    def branch(self, issue: Ticket) -> str:
        return f"agent/issue-{issue}"

    def worktree(self, issue: Ticket) -> str:
        return f"{self.directory}-worktrees/issue-{issue}"

    def caches(self, issue: Ticket) -> str:
        """The package caches of the issue's agent. The board deletes them."""
        return f"{self.directory}-caches/issue-{issue}"

    def copy_for(self, issue: Ticket) -> str:
        """The code that a triage reads. It is no Git repository."""
        return f"{self.directory}-triage/issue-{issue}"

    def review_copy(self, pull: int) -> str:
        """The worktree in which an agent reads a pull request that the owner has to review."""
        return f"{self.directory}-reviews/pull-{pull}"

    def temp(self, issue: Ticket) -> str:
        """Its temporary files. The path is short: a Unix socket's path has a low limit."""
        return f"/tmp/banjo-{self._checkout}-{issue}"

    def project(self, issue: Ticket) -> str:
        """The name that its Docker objects have, as a Compose project or as a label."""
        name = re.sub(r"[^a-z0-9_-]", "-", self.repo.split("/")[-1].lower())
        return f"banjo-{name}-{self._checkout}-{issue}".lower()

    @property
    def _checkout(self) -> str:
        """Tells apart two checkouts on one machine."""
        return hashlib.sha256(self.directory.encode()).hexdigest()[:8]


def server_of(value: str) -> str:
    """A server's name as a board keeps it."""
    value = value.strip().rstrip("/").lower().removeprefix("https://")
    if value and not re.fullmatch(r"(http://)?[a-z0-9][a-z0-9.-]*(:[0-9]{1,5})?", value):
        raise ValueError("use the name of the server, such as git.example.com")
    return value


def is_branch(name: str) -> bool:
    return bool(re.fullmatch(BRANCH, name)) and ".." not in name


def features_in(labels: list[str]) -> list[str]:
    """The branches that labels or tags with FEATURE_LABEL name. Its case does not count, on any site."""
    return [x[len(FEATURE_LABEL) :].strip() for x in labels if x.lower().startswith(FEATURE_LABEL)]


def ticket(value: Any) -> Ticket:
    """The issue that a person or a tracker means: 12, "12", "#12" or "OWL-12"."""
    text = str(value).strip().removeprefix("#")
    if not re.fullmatch(KEY, text):
        raise BoardError(f"{text[:80]!r} is not an issue's number or key.")
    return int(text) if text.isdecimal() else text


def ref(number: Ticket) -> str:
    """How people write it: #12, or OWL-12."""
    return f"#{number}" if isinstance(number, int) else number


def by_age(number: Ticket) -> tuple[str, int]:
    """The order of the issues, the oldest first: OWL-9 is before OWL-10."""
    name, digits = re.fullmatch(r"(.*?)(\d*)", str(number)).groups()
    return name, int(digits or 0)


class Issue(BaseModel):
    number: Ticket
    title: str
    body: str = ""
    state: str = "open"
    state_reason: str = ""
    url: str = ""
    labels: list[str] = Field(default_factory=list)
    mine: bool = False  # it is assigned to the board's owner
    updated: str = ""  # also changes with a new comment
    blocked: int = 0  # how many open issues must be done first
    parent: Ticket | None = None  # the issue of the repository that it is a sub-issue of
    author: str = ""  # who made it, by their name on the site. "" when nobody can say it
    # Whether the query of the board leaves it out: no agent starts on it. None: nobody looked.
    outside: bool | None = None
    at: str = ""  # its column, when a tracker of the repository's own or a status of Jira says it

    @property
    def state_labels(self) -> list[str]:
        return [label for label in STATE_LABELS if label in self.labels]

    @property
    def low_stakes(self) -> bool:
        """Whether it has the label. Its case does not count, on any site."""
        return LOW_STAKES in [label.lower() for label in self.labels]

    @property
    def features(self) -> list[str]:
        """The branch of the feature that it is part of. More than one is a mistake of a person."""
        return features_in(self.labels)

    @property
    def column(self) -> str:
        """The column of its task. One that waits for other issues is blocked, unless somebody works
        on it already."""
        return "blocked" if self.blocked and self.own_column in NEW_IN else self.own_column

    @property
    def own_column(self) -> str:
        """The column the labels put it in, also while it is blocked. Nothing is guessed: an open
        issue with no state label, or with two that disagree, needs triage."""
        if self.at:
            return self.at
        if self.state == "closed":
            dropped = self.state_reason in ("not_planned", "duplicate") or "wontfix" in self.labels
            return "wontfix" if dropped else "done"
        return self.state_labels[0] if len(self.state_labels) == 1 else "needs-triage"

    def labels_for(self, column: str) -> list[str]:
        """Its labels once it is in `column`: that state label, and all that are not states."""
        kept = [label for label in self.labels if label not in STATE_LABELS]
        return kept if column == "done" else [*kept, column]


async def load_boards(user_id: str) -> list[Board]:
    from open_webui.models.functions import Functions

    stored = await Functions.get_user_valves_by_id_and_user_id(PLUGIN_ID, user_id) or {}
    return [Board(**board) for board in stored.get("boards") or []]


async def boards_of(user) -> list[Board]:
    """The user's boards. Who deletes the folder of a board deletes the board with it."""
    from open_webui.models.folders import Folders

    return [
        board
        for board in await load_boards(user.id)
        if await Folders.get_folder_by_id_and_user_id(board.folder_id, user.id)
    ]


async def board_now(user_id: str, folder_id: str) -> Board | None:
    """The board as it is now: a run can be older than its diagram."""
    return next((b for b in await load_boards(user_id) if b.folder_id == folder_id), None)


async def save_boards(user_id: str, change: Callable[[list[Board]], list[Board]]) -> None:
    """Change the boards as they are now: another step can have changed them."""

    def change_boards(stored: dict[str, Any]) -> None:
        boards = change([Board(**board) for board in stored.get("boards") or []])
        stored["boards"] = [board.model_dump() for board in boards]

    await change_stored(user_id, change_boards)


async def change_stored(user_id: str, change: Callable[[dict[str, Any]], None]) -> None:
    """Change what the plugin keeps for a user: the boards, the pauses of
    shared/limits.py and the dashboard of shared/portal.py."""
    from open_webui.models.functions import Functions

    async with claimed(f"boards:{user_id}"):
        stored = await Functions.get_user_valves_by_id_and_user_id(PLUGIN_ID, user_id) or {}
        change(stored)
        await Functions.update_user_valves_by_id_and_user_id(PLUGIN_ID, user_id, stored)


async def change_board(user_id: str, folder_id: str, **changes: Any) -> None:
    await save_boards(
        user_id,
        lambda boards: [
            b.model_copy(update=changes) if b.folder_id == folder_id else b for b in boards
        ],
    )


@asynccontextmanager
async def claimed(key: str, seconds: int = 120):
    """One at a time, on all workers. Waits for its turn."""
    deadline = time.monotonic() + seconds
    while not await plugin_claim(key, seconds):
        if time.monotonic() > deadline:
            raise BoardError("Another step takes too long. Try again.")
        await asyncio.sleep(0.2)
    try:
        yield
    finally:
        await plugin_unclaim(key)


def in_background(job) -> None:
    """Run it without the caller. The set keeps the run: the event loop does not. It is the
    server's, so it also outlives this module, which every deploy replaces."""
    state = plugin_app().state
    if not hasattr(state, "banjo_runs"):
        state.banjo_runs = set()
    run = asyncio.get_running_loop().create_task(job)
    state.banjo_runs.add(run)
    run.add_done_callback(state.banjo_runs.discard)


def now() -> int:
    return int(time.time())
