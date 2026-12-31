# Somebody wrote in the chat of a card, or its agent finished an answer there. Open-WebUI sends no such
# events for the runs that the board starts itself: those report to the board on their own.

from __future__ import annotations

from owpp.lib import PluginEvents, on

from shared.boards import DATA_KEY, in_background
from shared.needs import watch
from shared.steps import board_of, one_at_a_time, run_step


class ChatTurns(PluginEvents):
    @on("message.created")
    async def message_written(self, event):
        data = (event or {}).get("data") or {}
        if data.get("role") == "user" and data.get("chat_id"):
            in_background(self.follow_chat(data["chat_id"], turn=True))

    @on("chat.response_completed")
    async def answer_finished(self, event):
        in_background(self.follow_chat(event["subject"]["id"]))

    async def follow_chat(self, chat_id: str, turn: bool = False) -> None:
        """The user started the agent in a prepared chat, or the agent finished the work: the card
        moves, or the pull request opens. A `turn` that begins now can come to need the user."""
        from open_webui.internal.db import get_async_db_context
        from open_webui.models.chats import Chat
        from sqlalchemy import select

        async with get_async_db_context() as db:  # only this: a chat can be large
            task_id = await db.scalar(select(Chat.task_id).where(Chat.id == chat_id))
        found = await board_of(task_id) if task_id else None
        if found and found[0].data[DATA_KEY].get("chat") == chat_id:
            _, board, user = found
            async with one_at_a_time(board):
                await run_step(user, board, "submit_issue")
            if turn:
                await watch(user, board.folder_id, chat_id)
