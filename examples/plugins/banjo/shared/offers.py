# With WORK_ISSUES off, no agent starts by itself. With it on, none starts by itself on an issue of a person
# who cannot merge into the repository. Each such ready issue gets a chat with the work prepared,
# and the user starts the agent with an answer in it. Open-WebUI gives the agent the whole chat then.

from __future__ import annotations

import logging
from typing import Any

from shared.agent import make_chat, set_directory
from shared.boards import DATA_KEY, Board, BoardError, Issue, ref
from shared.cards import note
from shared.machine import Machine

log = logging.getLogger(__name__)

OFFER = """\
**{ref} is ready, and I have not started.** {why}Answer **start**, and I do the work above in a worktree of \
its own. You can also tell me first what to do differently.

When I am done, the board opens the pull request.

*Banjo wrote this.*"""
BY_ANOTHER = (
    "As far as I can see, its author cannot merge into the repository, so read the issue first: I work on "
    "your machine, with your access. "
)


async def answered(task: Any) -> bool | None:
    """Whether the user wrote something in the prepared chat. None when they deleted it."""
    kept = task.data[DATA_KEY]
    return await answered_in(kept.get("chat"), kept["offer"])


async def answered_in(chat_id: str | None, offer: str) -> bool | None:
    """The same, for the chat that ends with the reply `offer`."""
    from open_webui.models.chats import Chats

    chat = await Chats.get_chat_by_id(chat_id) if chat_id else None
    return (chat.chat.get("history") or {}).get("currentId") != offer if chat else None


async def drop_chat(user, chat_id: str) -> None:
    """Delete a prepared chat that nobody answered in."""
    from open_webui.models.chats import Chats
    from open_webui.socket.main import sio

    await Chats.delete_chat_by_id(chat_id)
    event = {"chat_id": chat_id, "data": {"type": "chat:list"}}
    await sio.emit("events", event, room=f"user:{user.id}")


async def make_offer(
    user, board: Board, issue: Issue, task: Any, prompt: str, why: str = ""
) -> str:
    """A chat that waits for the user. Returns its id."""
    await Machine(user, board.within(issue.features)).add_worktree(issue.number)
    chat, question, reply = await make_chat(
        user, board, issue, task, prompt, OFFER.format(ref=ref(issue.number), why=why)
    )
    await set_directory(user, board, issue.number, chat)
    await note(
        user,
        task.id,
        chat=chat,
        offer=reply,
        offered=issue.updated,
        question=question["id"],
        worked=True,
        **dict.fromkeys(("error", "pull", "stop", "files", "turn", "look", "fix", "limited")),
        **dict.fromkeys(("closed", "cleaned", "spent", "left", "handoffs", "too_large")),
    )
    return chat


async def renew_offer(user, issue: Issue, task: Any, prompt: str) -> None:
    """The issue changed while its chat waits. Only the prompt's own message changes, so an answer
    that the user sends at this moment stays."""
    from open_webui.models.chats import Chats

    kept = task.data[DATA_KEY]
    await Chats.upsert_message_to_chat_by_id_and_message_id(
        kept["chat"], kept["question"], {"content": prompt}, touch=False
    )
    await note(user, task.id, offered=issue.updated)


async def withdraw(user, board: Board, task: Any, worktree: bool = True) -> None:
    """The issue does not wait for the user any more. The prepared chat goes, unless they answered in
    it, and so does its unused `worktree`."""
    kept = task.data[DATA_KEY]
    if await answered(task) is False:
        await drop_chat(user, kept["chat"])
    await note(user, task.id, chat=None, offer=None)
    if worktree:
        machine = Machine(user, board)
        try:
            await machine.remove_unused(kept["issue"])
            await machine.remove_folders(kept["issue"])
        except BoardError as e:  # it is only in the way of nobody
            await note(user, task.id, spent=True)  # the next sync tries the folders again
            log.info("Banjo: kept the worktree of %s: %s", ref(kept["issue"]), e)
