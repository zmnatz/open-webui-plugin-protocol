# A person added a task, moved one, or assigned one.
#
# Open-WebUI waits for a handler while a person waits for their click. So the work goes on in the
# background. Changes that the plugin makes itself send no events.

from __future__ import annotations

from owpp.lib import PluginEvents, on, plugin_background

from shared.agent import stopped
from shared.boards import DATA_KEY, claimed
from shared.cards import assigned_by_hand, moved_by_hand, note, put_back
from shared.steps import board_of, run_step


class Cards(PluginEvents):
    @on("task.created")
    async def card_added(self, event):
        actor = ((event or {}).get("actor") or {}).get("id")
        plugin_background(self.make_issue(event["subject"]["id"], actor))

    async def make_issue(self, task_id: str, actor: str | None) -> None:
        """The owner added a task: it becomes an issue. A task of another person stays without one, because
        the issue would be the owner's, and agents trust those. The sync makes the issue, so it also
        tries again when this fails."""
        found = await board_of(task_id, issue=False)
        if found and actor == found[2].id:
            task, board, user = found
            await note(user, task.id, new="wanted")
            await run_step(user, board, "sync_board")

    @on("task.updated")
    async def card_changed(self, event):
        actor = ((event or {}).get("actor") or {}).get("id")
        plugin_background(self.follow_card(event["subject"]["id"], actor))

    async def follow_card(self, task_id: str, actor: str | None) -> None:
        """A person moved a task: its issue gets the label of that column. Or they assigned it to the
        owner, or took it from them: the same happens to the issue. Only the owner's changes count,
        because an agent then works as the owner. Another person's task goes back."""
        async with claimed(f"move:{task_id}"):  # two quick changes, one after the other
            found = await board_of(task_id)
            if not found:
                return
            task, board, user = found
            number, steps = task.data[DATA_KEY]["issue"], {}
            if assigned_by_hand(user, task):
                mine = task.assignee_id == user.id
                steps["assignee_id"] = "assign_issue", {"issue": number, "to_me": mine}
            if moved_by_hand(task):
                steps["status"] = "move_issue", {"issue": number, "column": task.status}
            if steps and actor != user.id:
                await put_back(user, task, *steps)
                return
            failed = {}
            for field, (name, arguments) in steps.items():
                answer = await run_step(user, board, name, **arguments)
                if answer.get("error"):
                    failed[field] = answer["error"]
            if failed:
                why = await stopped(task.data[DATA_KEY].get("chat"), " ".join(failed.values()))
                task = await note(user, task.id, **why)
                await put_back(user, task, *failed)
