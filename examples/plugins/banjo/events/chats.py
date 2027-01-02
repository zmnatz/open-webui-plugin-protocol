# Somebody wrote in the chat of a task, or its agent finished an answer there. Open-WebUI sends no such
# events for the runs that the board starts itself: those report to the board on their own.

from __future__ import annotations

from owpp.lib import PluginEvents, on, plugin_background

from shared.answers import back_to_work
from shared.boards import DATA_KEY
from shared.needs import watch
from shared.steps import board_of, heed_limit, one_at_a_time, run_step


class ChatTurns(PluginEvents):
    @on("message.created")
    async def message_written(self, event):
        data = (event or {}).get("data") or {}
        actor = ((event or {}).get("actor") or {}).get("id")
        if data.get("role") == "user" and data.get("chat_id"):
            plugin_background(self.follow_chat(data["chat_id"], turn=True, actor=actor))

    @on("chat.response_completed", "chat.response_failed")
    async def answer_finished(self, event):
        plugin_background(self.follow_chat(event["subject"]["id"], answered=True))

    async def follow_chat(
        self, chat_id: str, turn: bool = False, actor: str | None = None, answered: bool = False
    ) -> None:
        """The user started the agent in a prepared chat, or the agent finished the work: the task
        moves, or the pull request opens. A `turn` that begins now can come to need the user. When the
        owner began it, a task in ready-for-human, or one that was too large, goes back to in-progress. When the agent `answered`,
        that also shows whether it has usage left."""
        from open_webui.internal.db import get_async_db_context
        from open_webui.models.chats import Chat
        from sqlalchemy import select

        async with get_async_db_context() as db:  # only this: a chat can be large
            task_id = await db.scalar(select(Chat.task_id).where(Chat.id == chat_id))
        found = await board_of(task_id) if task_id else None
        reviews = (found[0].data[DATA_KEY].get("reviews") or {}).values() if found else ()
        if chat_id in [review.get("chat") for review in reviews]:  # it is no work on the issue
            _, board, user = found
            if answered:
                await heed_limit(user, board, chat_id)
            if turn:
                await watch(user, board.folder_id, chat_id)
        elif found and found[0].data[DATA_KEY].get("chat") == chat_id:
            task, board, user = found
            if turn and actor == user.id:
                await back_to_work(user, board, task.id, "ready-for-human")
            if answered:
                await heed_limit(user, board, chat_id)
            async with one_at_a_time(board):
                await run_step(user, board, "submit_issue")
            if turn:
                await watch(user, board.folder_id, chat_id)
