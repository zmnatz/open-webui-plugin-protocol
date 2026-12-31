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

from shared.agent import (
    at_work,
    in_its_place,
    last_block,
    open_request,
    start_chat,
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
    in_background,
    now,
    ref,
)
from shared.cards import note, show_issue, text_of
from shared.machine import Machine
from shared.tracker import Remark, tracker_of

log = logging.getLogger(__name__)

TRIAGE_MINUTES = 15  # how long the agent can read
TRIAGE_LOST = 25 * 60  # seconds after which a triage without an end died with its process


async def triage(user, board: Board, number: Ticket, task: Any) -> dict:
    """Start the triage of an issue, and answer when its chat is there. An issue that did not change since
    its last triage keeps that answer."""
    tracker = tracker_of(user, board)
    issue = await tracker.issue(number)
    if issue.column != "needs-triage":
        raise BoardError(f"{ref(number)} is in {issue.column}, not in needs-triage.")
    comments = await tracker.comments(number)
    async with claimed(f"triage:{task.id}"):
        kept = (await note(user, task.id)).data[DATA_KEY].get("triage") or {}
        if under_way(kept):
            return {"issue": number, **state_of(kept)}
        seen = fingerprint(issue, comments)
        if kept.get("answer") and kept.get("seen") == seen:
            return {"issue": number, "unchanged": True, **state_of(kept)}
        await needs_permissions()
        kept = {"seen": seen, "text_of": text_of(issue), "started": now(), "copy": True}
        await note(user, task.id, triage=kept)
    started = asyncio.get_running_loop().create_future()
    in_background(
        read_issue(
            user,
            board,
            issue,
            task,
            triage_prompt(board, issue, comments, TRIAGE_MINUTES),
            kept,
            started,
        )
    )
    # Shielded: a chat that is stopped here must not stop the run.
    return {"issue": number, **await asyncio.shield(started)}


def fingerprint(issue: Issue, comments: list[Remark]) -> str:
    """What the agent reads of the issue. Its labels, and comments that no agent gets, are not in it."""
    heard = [remark.body for remark in comments if remark.trusted]
    return hashlib.sha256(json.dumps([text_of(issue), heard]).encode()).hexdigest()


async def needs_permissions() -> None:
    from open_webui.models.config import Config

    if not await Config.get("chat.tool_permissions.enable"):
        raise BoardError(
            "A triage needs Open-WebUI's tool permissions. Without them, Open-WebUI approves all that the "
            "agent asks for, and the text of an issue can come from anybody. An admin turns them on in the "
            "admin settings, or with ENABLE_TOOL_PERMISSIONS=true."
        )


def under_way(kept: dict) -> bool:
    return now() - (kept.get("started") or 0) < TRIAGE_LOST


def state_of(kept: dict) -> dict:
    """What a chat is told of a triage."""
    chat = {"chat": f"/c/{kept['chat']}"} if kept.get("chat") else {}
    if under_way(kept):
        return {"under_way": True, **chat}
    if kept.get("answer"):
        return {"answer": kept["answer"], "text": kept["text"], **chat}
    return {"problem": kept.get("problem") or "Open-WebUI stopped during the triage.", **chat}


def triages(tasks: dict[Ticket, Any]) -> dict[Ticket, dict]:
    """The triages of the cards that still wait for a decision."""
    shown = {}
    for number, task in tasks.items():
        kept = task.data[DATA_KEY].get("triage")
        if kept and task.status in TRIAGED_IN:
            old = {"outdated": True} if kept.get("outdated") else {}
            shown[number] = {**state_of(kept), **old}
    return shown


async def read_issue(
    user, board: Board, issue: Issue, task: Any, prompt: str, kept: dict, started: asyncio.Future
) -> None:
    """The run, from the copy of the code to the answer on the card. `started` gets the link of the chat, or
    why there is none."""
    chat_id = ""
    try:
        await Machine(user, board).copy_base(issue.number)
        chat_id, reply_id = await start_chat(user, board, issue, task, prompt, reading=True)
        kept = {**kept, "chat": chat_id}
        await note(user, task.id, triage=kept)
        started.set_result({"chat": f"/c/{chat_id}", "next": "The answer comes to the card."})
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


async def wait_for_answer(user, chat_id: str, reply_id: str) -> dict:
    from open_webui.models.chats import Chats

    deadline = now() + TRIAGE_MINUTES * 60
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
            raise BoardError(f"The agent was not done after {TRIAGE_MINUTES} minutes.")
        await asyncio.sleep(1)
    reply = await Chats.get_message_by_id_and_message_id(chat_id, reply_id) or {}
    if reply.get("error"):  # it came after the last look
        raise BoardError("The agent stopped with an error: see its chat.")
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
