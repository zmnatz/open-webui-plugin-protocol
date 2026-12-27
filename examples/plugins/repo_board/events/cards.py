# A person moved a card.
#
# Open-WebUI waits for a handler while a person waits for their click. So the work goes on in the
# background. Changes that the plugin makes itself send no events.

from __future__ import annotations

from owpp.lib import PluginEvents, on

from shared.boards import DATA_KEY, claimed, in_background
from shared.cards import moved_by_hand, note, put_back
from shared.steps import board_of, run_step


class Cards(PluginEvents):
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
