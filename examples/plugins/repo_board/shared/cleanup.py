# What the work on an issue leaves on the machine, and when it goes. The work is over when its pull
# request is merged or closed, or its issue is closed. Then the worktree, the issue's own folders and
# its Docker objects go. After each run of the agent, only the folders go. What cannot go stays on
# the card, and the next sync tries again.

from __future__ import annotations

import logging
from typing import Any

from shared.boards import DATA_KEY, LOST_AFTER, Board, Ticket, claimed, now, ref
from shared.cards import note, own_column, under_way
from shared.github import Pulls
from shared.machine import Machine

log = logging.getLogger(__name__)


async def tidy(user, board: Board, task: Any, pull: dict | None = None) -> str:
    """Remove what the card's work does not need any more. Returns "", as a step that moves nothing."""
    from open_webui.models.tasks import Tasks

    task = await Tasks.get_task_by_id(task.id) or task  # it can have changed since
    kept = task.data[DATA_KEY]
    await drop_copy(user, board, task)
    closed = bool(kept.get("pull")) and kept.get("closed") == kept["pull"]
    over = task.status in ("done", "wontfix") or closed
    if kept.get("cleaned") and not over:  # the issue was reopened
        await note(user, task.id, cleaned=None)
    made = any(kept.get(key) for key in ("worked", "chat", "pull", "spent", "left"))
    everything = over and made and not kept.get("cleaned")
    if not everything and not kept.get("spent"):
        return ""
    if kept.get("alive") and now() - kept["alive"] <= LOST_AFTER:  # a run is under way
        return ""
    if await is_answering(kept.get("chat")):
        if everything:
            busy = "An agent still answers in the chat of the card, so nothing is removed yet."
            await note(user, task.id, left=busy)
        return ""
    machine, issue = Machine(user, board), kept["issue"]
    if everything:
        left = await remove_work(user, board, machine, issue, kept.get("pull"), pull)
    else:
        left = await problem_of(machine.remove_folders(issue))
    if left and left != kept.get("left"):
        log.warning("Banjo: %s %s is not tidied up: %s", board.repo, ref(issue), left)
    done = {} if left else {"spent": None, **({"cleaned": True} if everything else {})}
    await note(user, task.id, left=left or None, **done)
    return ""


async def drop_copy(user, board: Board, task: Any) -> None:
    """The copy of the code that a triage read goes when a person moved the issue on."""
    if (
        not (task.data[DATA_KEY].get("triage") or {}).get("copy")
        or own_column(task) == "needs-triage"
    ):
        return
    async with claimed(f"triage:{task.id}"):  # the issue can come back, and get another triage
        task = await note(user, task.id)
        triage = task.data[DATA_KEY]["triage"]
        if own_column(task) == "needs-triage" or under_way(triage):
            return
        if why := await problem_of(Machine(user, board).remove_copy(task.data[DATA_KEY]["issue"])):
            log.warning("Banjo: a copy for a triage of %s stays: %s", board.repo, why)
        else:
            await note(user, task.id, triage={**triage, "copy": None})


async def remove_work(
    user, board: Board, machine: Machine, issue: Ticket, number: int | None, pull: dict | None
) -> str:
    """All that the work on the issue made. Returns what stays, and why."""

    async def worktree() -> str:
        found = pull or (await Pulls(user, board).read(number) if number else {})
        head = found.get("head") or {}
        ours = head.get("ref") == board.branch(issue)
        sha = head.get("sha") or "" if ours else ""
        merged = bool(ours and found.get("merged"))
        return await machine.remove_worktree(issue, number, sha, merged)

    steps = (machine.remove_docker(issue), machine.remove_folders(issue), worktree())
    return " ".join([why for step in steps if (why := await problem_of(step))])


async def problem_of(step) -> str:
    """Why a step of the cleanup did not do all, or ""."""
    try:
        return await step or ""
    except Exception as e:  # the machine is off, for example
        return str(e) or type(e).__name__


async def is_answering(chat_id: str | None) -> bool:
    """Whether an agent is at work in the chat now, also one that the user started."""
    from open_webui.models.chats import Chats

    chat = await Chats.get_chat_by_id(chat_id) if chat_id else None
    history = (chat.chat.get("history") or {}) if chat else {}
    last = (history.get("messages") or {}).get(history.get("currentId")) or {}
    return last.get("role") == "assistant" and not (last.get("done") or last.get("error"))
