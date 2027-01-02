# The triage: an agent reads one issue in needs-triage and the code, and says "ready", or what it would
# have to guess at. It moves nothing, and nothing of it goes to the issue.
#
# Open-WebUI has no mode in which an agent can only read, and anybody can write an issue. So only a person
# starts a triage, from a chat, and never the schedule. What can be done is done here: the agent gets a copy
# of the code without Git, and each request for an approval is refused.

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from contextlib import suppress
from typing import Any

from owpp.lib import plugin_background

from shared.agent import (
    ask,
    at_work,
    in_its_place,
    last_block,
    make_chat,
    open_request,
    stop_agent,
    triage_prompt,
)
from shared.boards import (
    DATA_KEY,
    TRIAGED_IN,
    Board,
    BoardError,
    Issue,
    Ticket,
    claimed,
    now,
    ref,
)
from shared.cards import digest_of, note, own_column, show_issue, state_of, under_way
from shared.features import open_features
from shared.machine import Machine
from shared.sync import sync_comments
from shared.tracker import Remark, tracker_of

log = logging.getLogger(__name__)

TRIAGE_MINUTES = 15  # how long the agent can read


async def triage(user, board: Board, number: Ticket, task: Any) -> dict:
    """Start the triage of an issue, and answer when its chat is there. An issue that did not change since
    its last triage keeps that answer."""
    tracker = tracker_of(user, board)
    issue = await tracker.issue(number)
    if issue.own_column != "needs-triage":
        raise BoardError(f"{ref(number)} is in {issue.own_column}, not in needs-triage.")
    # What the user wrote on the task belongs to the issue, too.
    await sync_comments(user, board, number, task)
    board = board.within(issue.features)
    features = await open_features(user, board)
    comments = await tracker.comments(number)
    async with claimed(f"triage:{task.id}"):
        kept = (await note(user, task.id)).data[DATA_KEY].get("triage") or {}
        if under_way(kept):
            return {"issue": number, **state_of(kept)}
        seen = fingerprint(issue, comments)
        if kept.get("answer") and kept.get("seen") == seen:
            return {"issue": number, "unchanged": True, **state_of(kept)}
        await needs_permissions()
        kept = {"seen": seen, "digest": digest_of(issue), "started": now(), "copy": True}
        await note(user, task.id, triage=kept)
    started = asyncio.get_running_loop().create_future()
    plugin_background(
        read_issue(
            user,
            board,
            issue,
            task,
            triage_prompt(board, issue, comments, TRIAGE_MINUTES, features),
            kept,
            started,
        )
    )
    # Shielded: a chat that is stopped here must not stop the run.
    return {"issue": number, **await asyncio.shield(started)}


def fingerprint(issue: Issue, comments: list[Remark]) -> str:
    """What the agent reads of the issue, and the branch that it reads. Its other labels, and comments that no
    agent gets, are not in it."""
    heard = [remark.body for remark in comments if remark.trusted]
    return hashlib.sha256(
        json.dumps([digest_of(issue), heard, *issue.features]).encode()
    ).hexdigest()


async def needs_permissions() -> None:
    from open_webui.models.config import Config

    if not await Config.get("chat.tool_permissions.enable"):
        raise BoardError(
            "A triage needs Open-WebUI's tool permissions. Without them, Open-WebUI approves all that the "
            "agent asks for, and the text of an issue can come from anybody. An admin turns them on in the "
            "admin settings, or with ENABLE_TOOL_PERMISSIONS=true."
        )


def triages(tasks: dict[Ticket, Any]) -> dict[Ticket, dict]:
    """The triages of the tasks that still wait for a decision."""
    shown = {}
    for number, task in tasks.items():
        kept = task.data[DATA_KEY].get("triage")
        if kept and own_column(task) in TRIAGED_IN:
            old = {"outdated": True} if kept.get("outdated") else {}
            shown[number] = {**state_of(kept), **old}
    return shown


async def read_issue(
    user, board: Board, issue: Issue, task: Any, prompt: str, kept: dict, started: asyncio.Future
) -> None:
    """The run, from the copy of the code to the answer on the task. `started` gets the link of the chat, or
    why there is none."""
    chat_id = ""
    try:
        copy, title = board.copy_for(issue.number), f"Triage: {ref(issue.number)} {issue.title}"
        await Machine(user, board).copy_base(issue.number)
        chat_id, question, reply_id = await make_chat(
            user, board, issue, task, prompt, reading=copy, title=title
        )
        kept = {**kept, "chat": chat_id}
        await note(user, task.id, triage=kept)
        await ask(user, board, issue.number, chat_id, question, reply_id, copy)
        started.set_result({"chat": f"/c/{chat_id}", "next": "The answer comes to the task."})
        result = await wait_for_answer(user, chat_id, reply_id)
    except Exception as e:
        result = {"problem": str(e) or type(e).__name__}
        if not isinstance(e, BoardError):
            log.exception("Banjo: the triage of %s %s failed", board.repo, ref(issue.number))
        if chat_id:
            with suppress(Exception):
                await stop_agent(chat_id)
    try:
        task = await note(user, task.id, triage={**kept, **result, "started": None})
        # As the issue is now: it can have moved.
        await show_issue(user, board, await tracker_of(user, board).issue(issue.number), task)
    except Exception as e:  # the next sync shows it
        log.warning("Banjo: triage of %s %s: %s", board.repo, ref(issue.number), e)
    finally:
        if not started.done():
            started.set_result(result)


async def read_alone(user, chat_id: str, reply_id: str, minutes: int) -> dict:
    """Wait for an agent that only reads, while nobody watches it: each request for an approval is
    refused. Returns its reply."""
    from open_webui.models.chats import Chats

    deadline = now() + minutes * 60
    while True:
        reply = await Chats.get_message_by_id_and_message_id(chat_id, reply_id)
        if reply is None:
            raise BoardError("The chat was deleted.")
        if reply.get("error"):
            raise BoardError("The agent stopped with an error: see its chat.")
        if not await at_work(chat_id, reply):
            break
        if asks := open_request(reply):
            await refuse(user, chat_id, reply_id, asks["id"])
        if now() > deadline:
            raise BoardError(f"The agent was not done after {minutes} minutes.")
        await asyncio.sleep(1)
    reply = await Chats.get_message_by_id_and_message_id(chat_id, reply_id) or {}
    if reply.get("error"):  # it came after the last look
        raise BoardError("The agent stopped with an error: see its chat.")
    return reply


async def wait_for_answer(user, chat_id: str, reply_id: str) -> dict:
    reply = await read_alone(user, chat_id, reply_id, TRIAGE_MINUTES)
    for kind, answer in (("question", "questions"), ("ready", "ready")):  # in doubt, it asks
        _, text = last_block(reply.get("content") or "", kind) or ("", "")
        if text:
            return {"answer": answer, "text": in_its_place(text[:4000])}
    raise BoardError("The agent gave no answer: see its chat.")


async def refuse(user, chat_id: str, reply_id: str, call_id: str) -> None:
    """Say no to what the agent wants to do, so that it goes on without it."""
    from fastapi import HTTPException
    from open_webui.utils.tool_approval import ResolveToolCallForm, resolve_tool_call_output

    form = ResolveToolCallForm(call_id=call_id, action="reject")
    with suppress(HTTPException):  # it has an answer already, and the agent did not take it yet
        await resolve_tool_call_output(chat_id, reply_id, form, user)
