# The cards of a board: Open-WebUI's tasks, one for each issue.

from __future__ import annotations

import logging
from typing import Any

from shared.boards import (
    COLUMNS,
    DATA_KEY,
    ON_ITS_WAY,
    Board,
    BoardError,
    Issue,
    Ticket,
    claimed,
    now,
    ref,
)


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
    """The cards that the owner added, and that have no issue yet."""
    kept = [(task, (task.data or {}).get(DATA_KEY) or {}) for task in await folder_tasks(folder_id)]
    return [task for task, data in kept if data.get("new") and not data.get("issue")]


async def show_issue(user, board: Board, issue: Issue, task: Any = None) -> Any:
    """Make the card match the issue. The issue wins: a card that somebody moved by hand goes back,
    unless the move is still on its way to the issue. The card keeps the column that the issue had,
    which is how a move by hand shows."""
    from open_webui.models.tasks import TaskForm, Tasks

    wanted = {
        "title": f"{ref(issue.number)} {issue.title}",
        "description": f"{issue.url}\n\n{issue.body}".strip(),
        "status": issue.column,
    }
    if task is None:
        form = TaskForm(
            folder_id=board.folder_id,
            data={
                DATA_KEY: {
                    "issue": issue.number,
                    "column": issue.column,
                    "blocked": issue.blocked,
                }
            },
            **wanted,
        )
        return await Tasks.insert_new_task(user.id, form, COLUMNS)
    async with claimed(f"card:{task.id}"):
        task = await Tasks.get_task_by_id(task.id) or task  # it can have changed since
        kept = task.data[DATA_KEY]
        changes: dict[str, Any] = {k: v for k, v in wanted.items() if getattr(task, k) != v}
        if kept.get("column") != issue.column:
            changes["data"] = {**task.data, DATA_KEY: {**kept, "column": issue.column}}
        elif moved_by_hand(task) and now() - task.status_at < ON_ITS_WAY:
            changes.pop("status", None)
        if (kept.get("blocked") or 0) != issue.blocked:
            data = changes.get("data") or task.data
            changes["data"] = {**data, DATA_KEY: {**data[DATA_KEY], "blocked": issue.blocked}}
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

    # One at a time: a sign of life must not write over a request to stop.
    async with claimed(f"card:{task_id}"):
        task = await Tasks.get_task_by_id(task_id)
        if task is None:
            raise BoardError("The issue's card was deleted.")
        data = dict(task.data or {})
        data[DATA_KEY] = {**(data.get(DATA_KEY) or {}), **values}
        return await Tasks.update_task(task_id, user.id, {"data": data}, COLUMNS)
