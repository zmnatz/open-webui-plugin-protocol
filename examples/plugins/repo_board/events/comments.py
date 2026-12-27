# A person wrote a comment on a card.
#
# Open-WebUI waits for a handler while a person waits for their click. So the work goes on in the
# background. Changes that the plugin makes itself send no events.

from __future__ import annotations

from owpp.lib import PluginEvents, on

from shared.boards import DATA_KEY, in_background
from shared.steps import board_of, run_step


class Comments(PluginEvents):
    @on("comment.created")
    async def comment_written(self, event):
        in_background(self.follow_comment(event["subject"]["id"]))

    async def follow_comment(self, comment_id: str) -> None:
        """The owner wrote a comment on a card: it goes to the issue."""
        from open_webui.internal.db import get_async_db_context
        from open_webui.models.comments import Comment

        async with get_async_db_context() as db:
            comment = await db.get(Comment, comment_id)
        if comment is None or comment.resource_type != "task":
            return
        found = await board_of(comment.resource_id)
        if found and comment.user_id == found[2].id:
            task, board, user = found
            await run_step(user, board, "sync_issue_comments", issue=task.data[DATA_KEY]["issue"])
