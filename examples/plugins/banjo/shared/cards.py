# The tasks of a board, one for each issue.

from __future__ import annotations

import hashlib
import json
import logging
from typing import Any

from shared.boards import (
    COLUMNS,
    DATA_KEY,
    FEATURE_LABEL,
    LOST_AFTER,
    ON_ITS_WAY,
    TRIAGED_IN,
    Board,
    BoardError,
    Issue,
    Ticket,
    claimed,
    now,
    ref,
)

TRIAGE_LOST = 25 * 60  # seconds after which a triage without an end died with its process


async def folder_tasks(folder_id: str) -> list[Any]:
    from open_webui.internal.db import get_async_db_context
    from open_webui.models.tasks import Task, TaskModel
    from sqlalchemy import select

    async with get_async_db_context() as db:
        rows = (await db.scalars(select(Task).where(Task.folder_id == folder_id))).all()
        return [TaskModel.model_validate(row) for row in rows]


async def board_tasks(folder_id: str) -> dict[Ticket, Any]:
    """The folder's tasks that are issues, by issue number."""
    return {
        task.data[DATA_KEY]["issue"]: task
        for task in await folder_tasks(folder_id)
        if ((task.data or {}).get(DATA_KEY) or {}).get("issue")
    }


async def new_cards(folder_id: str) -> list[Any]:
    """The tasks that the owner added, and that have no issue yet."""
    kept = [(task, (task.data or {}).get(DATA_KEY) or {}) for task in await folder_tasks(folder_id)]
    return [task for task, data in kept if data.get("new") and not data.get("issue")]


async def show_issue(
    user,
    board: Board,
    issue: Issue,
    task: Any = None,
    settled: bool = False,
    seen: Any = None,
) -> Any:
    """Make the task match the issue. The issue wins: a task that somebody moved by hand goes back,
    unless the move is still on its way to the issue. With `settled`, it has arrived. The task
    keeps the column that the issue had, which is how a move by hand shows. It does the same for whether the issue is the owner's.

    `seen` is the task from before the `issue` was read. When the board moved the issue since then, the
    `issue` is old: this changes nothing and returns None."""
    from open_webui.models.tasks import TaskForm, Tasks

    wanted = {
        "title": f"{ref(issue.number)} {issue.title}",
        "description": description_of(issue, {}),
        "status": issue.column,
    }
    known = {
        "column": issue.column,
        "own_column": issue.own_column,
        "blocked": issue.blocked,
        "mine": issue.mine,
        "author": issue.author,
        "low_stakes": issue.low_stakes,
        "features": issue.features,
    }
    if issue.outside is not None:
        known["outside"] = issue.outside
    if task is None:
        form = TaskForm(
            folder_id=board.folder_id,
            assignee_id=user.id if issue.mine else None,
            data={DATA_KEY: {"issue": issue.number, **known}},
            **wanted,
        )
        return await Tasks.insert_new_task(user.id, form, COLUMNS)
    async with claimed(f"card:{task.id}"):
        task = await Tasks.get_task_by_id(task.id) or task  # it can have changed since
        kept = task.data[DATA_KEY]
        if seen and seen.data[DATA_KEY].get("column") != kept.get("column"):
            return None
        wanted["assignee_id"] = assignee(user, task, issue.mine)
        if triage := kept.get("triage"):
            known["triage"] = {**triage, "outdated": triage["digest"] != digest_of(issue)}
            wanted["description"] = description_of(issue, known["triage"])
        changes: dict[str, Any] = {k: v for k, v in wanted.items() if getattr(task, k) != v}
        news = {k: v for k, v in known.items() if (kept.get(k) or None) != (v or None)}
        if news:
            changes["data"] = {**task.data, DATA_KEY: {**kept, **news}}
        moving = not settled and moved_by_hand(task) and now() - task.status_at < ON_ITS_WAY
        if "column" not in news and moving:
            changes.pop("status", None)
        # A task does not say when it was assigned, only when it last changed.
        recent = now() - task.updated_at < ON_ITS_WAY
        if "mine" not in news and assigned_by_hand(user, task) and recent:
            changes.pop("assignee_id", None)
        if "description" in changes and "description" in task.data:
            # The page's own copy of the text, which it would show in the place of the new one.
            data = changes.get("data") or task.data
            changes["data"] = {k: v for k, v in data.items() if k != "description"}
        if changes:
            task = await Tasks.update_task(task.id, user.id, changes, COLUMNS)
    if changes and changes.keys() != {"data"}:
        await tell_browsers(user, task)
    await place_chats(user, task)
    return task


def digest_of(issue: Issue) -> str:
    """Changes only with the title or the text of the issue."""
    return hashlib.sha256(json.dumps([issue.title, issue.body]).encode()).hexdigest()


def under_way(kept: dict) -> bool:
    return now() - (kept.get("started") or 0) < TRIAGE_LOST


def state_of(kept: dict) -> dict:
    """What a chat is told of a triage."""
    chat = {"chat": f"/c/{kept['chat']}"} if kept.get("chat") else {}
    if under_way(kept):
        return {"under_way": True, **chat}
    if kept.get("answer"):
        return {"answer": kept["answer"], "text": kept["text"], **chat}
    return {"problem": kept.get("problem") or "Open-WebUI stopped during the triage.", **chat}


def description_of(issue: Issue, triage: dict) -> str:
    """The text of the issue. The answer of its triage is above it until a person decided. It stays in
    Open-WebUI: nothing sends the description of a task to its issue."""
    text = "\n\n".join(
        x for x in (issue.url, feature_line(issue.features), issue.body) if x
    ).strip()
    state = state_of(triage) if triage else {}
    if not state or state.get("under_way") or issue.own_column not in TRIAGED_IN:
        return text
    title = {
        "ready": "Triage: ready for an agent",
        "questions": "Triage: questions before the work starts",
        None: "Triage: no answer",
    }[state.get("answer")]
    parts = [f"**{title}**", state.get("text") or state["problem"]]
    if triage.get("outdated"):
        parts.append("*The issue changed after this triage. Ask for it again.*")
    if state.get("chat"):
        parts.append(f"[The chat of the triage]({state['chat']}). This is not on the issue.")
    return "\n\n".join([*parts, "---", text])


def feature_line(features: list[str]) -> str:
    if len(features) > 1:
        named = " and ".join(f"`{FEATURE_LABEL}{feature}`" for feature in features)
        return (
            f"**Part of more than one feature:** {named}. No work starts until one label is left."
        )
    if not features:
        return ""
    into = "The work starts from this branch, and the pull request goes into it."
    return f"**Part of the feature on `{features[0]}`.** {into}"


def moved_by_hand(task: Any) -> bool:
    """Whether the task is in another column than its issue was at the last sync."""
    return (task.data[DATA_KEY].get("column") or task.status) != task.status


def own_column(task: Any) -> str:
    """Where the task is, or where a blocked one goes when nothing blocks it any more."""
    kept = task.data[DATA_KEY].get("own_column")
    return kept if task.status == "blocked" and kept else task.status


def waits_for_split(task: Any) -> bool:
    """Whether the issue is in needs-info because its agent found it too large. An answer in its chat, or
    with a comment, still continues the work."""
    return own_column(task) == "needs-info" and bool(task.data[DATA_KEY].get("too_large"))


def assignee(user, task: Any, mine: bool) -> str | None:
    """Who the task is assigned to when the issue is the owner's, or is not. The board does not know
    who the other users are in the tracker, so one of them stays on a task that is not the owner's."""
    if mine:
        return user.id
    return None if task.assignee_id == user.id else task.assignee_id


def assigned_by_hand(user, task: Any) -> bool:
    """Whether the task became the owner's, or stopped being theirs, since the last sync."""
    return (task.assignee_id == user.id) != bool(task.data[DATA_KEY].get("mine"))


async def put_back(user, task: Any, *what: str) -> None:
    """Undo a change by hand of the task's `status` or `assignee_id`."""
    from open_webui.models.tasks import Tasks

    kept = task.data[DATA_KEY]
    old = {
        "status": kept.get("column") or task.status,
        "assignee_id": assignee(user, task, bool(kept.get("mine"))),
    }
    change = {field: old[field] for field in what}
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
        logging.getLogger(__name__).debug("Banjo: open boards were not told", exc_info=True)


async def place_chats(user, task: Any) -> None:
    """Put the chats of a task in the task's column. A chat has a column of its own."""
    from open_webui.internal.db import get_async_db_context
    from open_webui.models.chats import Chat, Chats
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
            await tell_chat_list(user, chat_id)


async def tell_chat_list(user, chat_id: str) -> None:
    """Show a change of the chat in the lists that are open. Open-WebUI does this only for its own
    changes."""
    from open_webui.socket.main import emit_to_users

    await emit_to_users("events", {"chat_id": chat_id, "data": {"type": "chat:list"}}, [user.id])


def is_alive(task: Any) -> bool:
    """Whether a run of this task showed a sign of life of late."""
    return now() - (task.data[DATA_KEY].get("alive") or 0) <= LOST_AFTER


def waits_until(task: Any, minutes: int) -> int | None:
    """When the agent of the task has waited so long for its user that the next issue may start. None
    when it does not wait."""
    waiting = task.data[DATA_KEY].get("waiting")
    return waiting["since"] + minutes * 60 if waiting else None


async def note(user, task_id: str, **values: Any) -> Any:
    """Keep something about the run with the task: its chat, its pull request, why it stopped."""
    from open_webui.models.tasks import Tasks

    # One at a time: a sign of life must not write over a request to stop.
    async with claimed(f"card:{task_id}"):
        task = await Tasks.get_task_by_id(task_id)
        if task is None:
            raise BoardError("The issue's task was deleted.")
        data = dict(task.data or {})
        data[DATA_KEY] = {**(data.get(DATA_KEY) or {}), **values}
        return await Tasks.update_task(task_id, user.id, {"data": data}, COLUMNS)
