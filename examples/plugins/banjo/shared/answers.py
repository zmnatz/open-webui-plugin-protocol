# The owner answers an agent, in the chat of a task or with a comment on the task. The work goes on in the
# same chat, and the task goes back to in-progress: nobody drags it.

from __future__ import annotations

import logging
from typing import Any
from uuid import uuid4

from owpp.lib import PLUGIN_ID, plugin_stored_valves

from shared.agent import answer_request, ask, at_work, current_reply, finished_turn, stopped
from shared.boards import DATA_KEY, Board, BoardError, WorkSettings, claimed
from shared.cards import note, own_column, show_issue, waits_for_split
from shared.homes import agent_of
from shared.machine import Machine
from shared.needs import need_of, show_work
from shared.tracker import tracker_of

log = logging.getLogger(__name__)

MOVED = (
    "*Banjo: your branch starts from `{branch}` now, and the pull request goes there. Nobody had worked "
    "on it yet. Build what the issue asks for.*"
)
ANSWERED_IN = ("ready-for-human", "in-review")  # where a task with an open question can be


async def give_answer(user, board: Board, task_id: str, text: str) -> str:
    """The owner commented on a task. If its agent has an open question, the comment is the answer: a run
    that waits goes on with it, and for one that stopped it is the next message in the chat. Returns the id
    of the chat that has a new message, or ""."""
    from open_webui.models.tasks import Tasks

    async with claimed(f"answer:{task_id}", 300):  # of two quick comments, one starts the agent
        task = await Tasks.get_task_by_id(task_id)
        settings = await plugin_stored_valves(WorkSettings, PLUGIN_ID)
        need = await need_of(board, task, settings) if task and text.strip() else None
        if not need or need["kind"] != "question":
            return ""
        chat_id = task.data[DATA_KEY]["chat"]
        reply = await current_reply(chat_id)
        if reply.get("done") and task.data[DATA_KEY].get("alive"):
            return ""  # it has its answer and finished: the board's run did not look since
        if not reply.get("done") and await at_work(chat_id, reply):
            if await answer_request(user, chat_id, reply, text):
                await back_to_work(user, board, task_id, *ANSWERED_IN)
            return ""
        try:
            await send(user, board, task, reply, text)
        except Exception as e:
            log.warning("Banjo: a comment did not reach the agent of %s", task_id, exc_info=True)
            why = f"Your comment did not reach the agent: {str(e) or type(e).__name__}"
            await note(user, task_id, **await stopped(chat_id, why))
            await show_work(user, board.folder_id)
            return ""
        await back_to_work(user, board, task_id, *ANSWERED_IN)
        return chat_id


async def send(user, board: Board, task: Any, last: dict, text: str) -> str:
    """The next message in the chat of the task, after its last reply. Returns the id of the new reply."""
    from open_webui.models.chats import Chats

    kept = task.data[DATA_KEY]
    chat = await Chats.get_chat_by_id(kept["chat"])
    board = board.model_copy(update={"model": agent_of(chat, board) or board.model})
    if not kept.get("pull"):
        # The answer can be that the issue is part of a feature.
        try:
            within = board.within(kept.get("features"))
            if await Machine(user, within).add_worktree(kept["issue"]):
                text += "\n\n" + MOVED.format(branch=within.target)
        except BoardError as e:  # the end of the work says it again
            log.warning("Banjo: the worktree of %s did not move: %s", kept["issue"], e)
    question = {"id": str(uuid4()), "parentId": last["id"], "role": "user", "content": text}
    reply = str(uuid4())
    await ask(user, board, kept["issue"], chat.id, question, reply)
    return reply


async def back_to_work(user, board: Board, task_id: str, *columns: str) -> None:
    """The agent has its answer: a task in one of the `columns` goes to in-progress, and so does one that
    was too large. When that fails, the agent works all the same, and its pull request still opens."""
    from open_webui.models.tasks import Tasks

    try:
        async with claimed(f"go-on:{task_id}", 300):  # not while a step submits its work
            task = await Tasks.get_task_by_id(task_id)
            if task is None or (own_column(task) not in columns and not waits_for_split(task)):
                return
            if await finished_turn(task.data[DATA_KEY].get("chat")):  # it was quick
                return
            tracker = tracker_of(user, board)
            issue = await tracker.issue(task.data[DATA_KEY]["issue"])
            if issue.column != task.status:  # it moved: the next sync shows where
                return
            moved = await tracker.move(issue, "in-progress")
            await show_issue(
                user, board, moved, await note(user, task_id, error=None, too_large=None)
            )
        await show_work(user, board.folder_id)
    except Exception as e:
        log.warning("Banjo: the task %s did not go to in-progress: %s", task_id, e)
