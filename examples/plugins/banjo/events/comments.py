# A person wrote a comment on a task.
#
# Open-WebUI waits for a handler while a person waits for their click. So the work goes on in the
# background. Changes that the plugin makes itself send no events.

from __future__ import annotations

from owpp.lib import PluginEvents, on, plugin_background

from shared.answers import give_answer
from shared.boards import DATA_KEY
from shared.needs import watch
from shared.steps import board_of, one_at_a_time, run_step


class Comments(PluginEvents):
    @on("comment.created")
    async def comment_written(self, event):
        plugin_background(self.follow_comment(event["subject"]["id"]))

    async def follow_comment(self, comment_id: str) -> None:
        """The owner wrote a comment on a task: it goes to the issue. If the agent of the task has an open
        question, it is the answer, too."""
        from open_webui.internal.db import get_async_db_context
        from open_webui.models.comments import Comment

        async with get_async_db_context() as db:
            comment = await db.get(Comment, comment_id)
        if comment is None or comment.resource_type != "task":
            return
        found = await board_of(comment.resource_id)
        if found and comment.user_id == found[2].id:
            task, board, user = found
            chat_id = await give_answer(user, board, task.id, comment.content or "")
            await run_step(user, board, "sync_issue_comments", issue=task.data[DATA_KEY]["issue"])
            if chat_id:  # Open-WebUI does not tell when a turn ends that a person did not send
                await watch(user, board.folder_id, chat_id)
                async with one_at_a_time(board):
                    await run_step(user, board, "submit_issue")
