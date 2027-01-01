# The chat that a ticket was made in. It knows why the ticket is there, so it moves to the board's folder,
# and the agent works the ticket in it.

from __future__ import annotations

import asyncio
from typing import Any
from uuid import uuid4

from owpp.lib import plugin_app

from shared.agent import ask, work_in
from shared.boards import DATA_KEY, Board, BoardError, Issue, now, ref
from shared.cards import note, place_chats

IDLE_AFTER = 15 * 60  # seconds to wait for the end of the turn that a chat is in
SOON_IDLE = 60  # seconds, when the agent finished its turn already


def agent_of(chat: Any, board: Board) -> str:
    """The chat's coding agent, if it is on the board's machine."""
    models = chat.chat.get("models") or []
    ours = len(models) == 1 and models[0].startswith(board.model.rsplit(":", 2)[0] + ":")
    return models[0] if ours else ""


async def model_in(board: Board, chat_id: str | None) -> str:
    """The model that the board's work in this chat uses."""
    from open_webui.models.chats import Chats

    chat = await Chats.get_chat_by_id(chat_id) if chat_id else None
    return (agent_of(chat, board) if chat else "") or board.model


async def can_move(user, board: Board, chat_id: str) -> Any:
    """The chat, if it can become the chat of a new ticket: it is the user's, it belongs to no other
    task, and it does not run on another machine than the folder."""
    from open_webui.models.chats import Chats

    chat = await Chats.get_chat_by_id(chat_id) if chat_id else None
    if chat is None or chat.user_id != user.id or chat.task_id:
        return None
    return chat if chat.chat.get("machine_id") in (None, "", board.machine_id) else None


async def move_in(user, board: Board, task: Any, chat: Any) -> str:
    """Put the chat on the task. Returns what the user can expect of it."""
    from open_webui.internal.db import get_async_db_context
    from open_webui.models.chats import Chat
    from open_webui.socket.main import sio

    async with get_async_db_context() as db:
        row = await db.get(Chat, chat.id)
        row.folder_id, row.task_id, row.archived = board.folder_id, task.id, False
        await db.commit()
    await place_chats(user, task)
    event = {"chat_id": chat.id, "data": {"type": "chat:list"}}
    await sio.emit("events", event, room=f"user:{user.id}")
    if not agent_of(chat, board):
        return "This chat is on the task now. The work gets a chat of its own, with a coding agent."
    await note(user, task.id, home=chat.id)
    return (
        "This chat is on the task now, and the ticket is worked in it. Change no files for it before "
        "that. When the user wants to start, call start_issue."
    )


async def home_of(board: Board, task: Any) -> Any:
    """The chat that the ticket was made in, if its agent can work the ticket there."""
    from open_webui.models.chats import Chats

    kept = task.data[DATA_KEY].get("home")
    chat = await Chats.get_chat_by_id(kept) if kept else None
    here = chat and chat.task_id == task.id and chat.folder_id == board.folder_id
    return chat if here and agent_of(chat, board) else None


async def work_at_home(user, board: Board, issue: Issue, chat_id: str, prompt: str) -> str:
    """Go on in that chat with the work, once it is quiet. Returns the id of the reply."""
    board, last = await when_quiet(board, issue, chat_id, IDLE_AFTER)
    await work_in(user, board, issue.number, chat_id, last)
    return await ask_next(user, board, issue, chat_id, last, prompt)


async def ask_again(user, board: Board, issue: Issue, chat_id: str, prompt: str) -> str:
    """Ask the agent for more, in the chat that it works the issue in. Returns the id of the reply."""
    board, last = await when_quiet(board, issue, chat_id, SOON_IDLE)
    return await ask_next(user, board, issue, chat_id, last, prompt)


async def when_quiet(board: Board, issue: Issue, chat_id: str, seconds: int) -> tuple[Board, str]:
    """Wait for the end of the chat's turn. Returns the board with the chat's own agent, and the id of
    the last reply."""
    from open_webui.models.chats import Chats
    from open_webui.runs import has_active_runs

    deadline = now() + seconds
    while True:
        chat = await Chats.get_chat_by_id(chat_id)
        if chat is None:
            raise BoardError("The chat was deleted.")
        history = chat.chat.get("history") or {}
        last = (history.get("messages") or {}).get(history.get("currentId")) or {}
        quiet = last.get("role") == "assistant" and (last.get("done") or last.get("error"))
        if quiet and not await has_active_runs(plugin_app().state.redis, chat_id):
            break
        if now() > deadline:
            raise BoardError(f"The chat of {ref(issue.number)} was busy for too long.")
        await asyncio.sleep(1)
    return board.model_copy(update={"model": agent_of(chat, board) or board.model}), last["id"]


async def ask_next(user, board: Board, issue: Issue, chat_id: str, last: str, prompt: str) -> str:
    """Send the message that comes after the reply `last`. Returns the id of the agent's reply."""
    question = {"id": str(uuid4()), "parentId": last, "role": "user", "content": prompt}
    reply = str(uuid4())
    await ask(user, board, issue.number, chat_id, question, reply)
    return reply
