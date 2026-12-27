# A person added a card, or moved one.
#
# Open-WebUI waits for a handler while a person waits for their click. So the work goes on in the
# background. Changes that the plugin makes itself send no events.

from __future__ import annotations

from owpp.lib import PluginEvents, on

from shared.boards import DATA_KEY, claimed, in_background
from shared.cards import moved_by_hand, note, put_back
from shared.steps import board_of, run_step


class Cards(PluginEvents):
    @on("task.created")
    async def card_added(self, event):
        actor = ((event or {}).get("actor") or {}).get("id")
        in_background(self.make_issue(event["subject"]["id"], actor))

    async def make_issue(self, task_id: str, actor: str | None) -> None:
        """The owner added a card: it becomes an issue. A card of another person stays a task, because
        the issue would be the owner's, and agents trust those. The sync makes the issue, so it also
        tries again when this fails."""
        found = await board_of(task_id, issue=False)
        if found and actor == found[2].id:
            task, board, user = found
            await note(user, task.id, new="wanted")
            await run_step(user, board, "sync_repo_board")

    @on("task.updated")
    async def card_changed(self, event):
        actor = ((event or {}).get("actor") or {}).get("id")
        in_background(self.follow_card(event["subject"]["id"], actor))

    async def follow_card(self, task_id: str, actor: str | None) -> None:
        """A person moved a card: its issue gets the label of that column. Only the owner's moves
        count, because an agent then works as the owner. Another person's card goes back."""
        async with claimed(f"move:{task_id}"):  # two quick moves, one after the other
            found = await board_of(task_id)
            if not found or not moved_by_hand(found[0]):
                return
            task, board, user = found
            if actor != user.id:
                await put_back(user, task)
                return
            number = task.data[DATA_KEY]["issue"]
            answer = await run_step(user, board, "move_issue", issue=number, column=task.status)
            if answer.get("error"):
                await put_back(user, await note(user, task.id, error=answer["error"]))
