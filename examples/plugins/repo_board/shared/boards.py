# What a board, an issue and a part of the diagram are, and where a user's boards are kept.

from __future__ import annotations

import asyncio
import re
import time
from contextlib import asynccontextmanager
from fnmatch import fnmatchcase
from typing import Any, Literal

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
    layout: int = 0  # the LAYOUT of shared/layout.py that the diagram has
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


def now() -> int:
    return int(time.time())
