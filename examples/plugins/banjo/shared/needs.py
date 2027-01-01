# What waits for the board's owner, on one task or another: the tag `needs-you`, the ✋ on the diagram and
# the list in the status all come from here.

from __future__ import annotations

import asyncio
import logging
from typing import Any

from owpp.lib import PLUGIN_ID, plugin_stored_valves

from shared.agent import at_work, current_reply, last_block, open_request, stopped
from shared.boards import (
    DATA_KEY,
    FEATURE_LABEL,
    Board,
    Ticket,
    WorkSettings,
    board_now,
    by_age,
    claimed,
    features_in,
    now,
)
from shared.calls import ITS_TURN, NO_REASON, call_owner
from shared.cards import board_tasks, is_alive, note, own_column, tell_browsers, waits_for_split
from shared.diagram import redraw
from shared.homes import home_of
from shared.limits import limit_in
from shared.offers import answered, answered_in
from shared.portal import refresh_dashboard

log = logging.getLogger(__name__)

NEEDS_TAG = "needs-you"


async def needs_of(board: Board, tasks: dict[Ticket, Any]) -> dict[Ticket, dict]:
    """The tasks that wait for the owner, the longest wait first. Each has its kind (start, question,
    approval, failure or review), what it is about, since when, and the link to where they act."""
    settings = await plugin_stored_valves(WorkSettings, PLUGIN_ID)
    needs = {}
    for number, task in tasks.items():
        if need := await need_of(board, task, settings) or await review_need(board, task):
            needs[number] = {**need, "since": since(task, need)}
    return dict(sorted(needs.items(), key=lambda item: (item[1]["since"], by_age(item[0]))))


async def need_of(board: Board, task: Any, settings: WorkSettings) -> dict | None:
    column = own_column(task)  # an agent can wait for the owner in a task that is blocked now
    if column == "ready-for-agent":
        return await start_of(board, task, settings)
    if column not in ("in-progress", "ready-for-human", "in-review") and not waits_for_split(task):
        return None
    kept = task.data[DATA_KEY]
    if column == "in-progress" and kept.get("alive"):  # the board's own run
        waiting = kept.get("waiting") if is_alive(task) else None  # else nobody can answer it
        if not waiting:
            return None
        about = {"kind": waiting["for"], "what": waiting["what"], "since": waiting["since"]}
        return {**about, "link": f"/c/{kept['chat']}"}

    reply = await current_reply(kept.get("chat"))
    link = f"/c/{kept['chat']}" if reply else f"/tasks/{task.id}"
    if reply and await at_work(kept["chat"], reply):  # the owner wrote there, and it goes on
        asked = open_request(reply)
        return {"kind": asked["for"], "what": asked["what"], "link": link} if asked else None
    if kept.get("limited") and limit_in(reply):  # the board goes on by itself after the limit
        return None
    text = reply.get("content") or ""
    finished = last_block(text, "pull_request")
    asks = last_block(text, "question") or last_block(text, "too_large")
    if asks and not finished:
        return {"kind": "question", "what": asks[1][:4000], "link": link}

    error = kept.get("error") or ""
    # Which reply the reason is about. The owner can have gone on in the chat after it.
    about = kept.get("stopped_at") if reply and error else None
    went_on = about not in (None, reply.get("id"))
    if last_block(text, "handoff") and not finished and (not error or went_on):
        return None  # the board starts the next chat
    if column == "in-review":
        if pull := kept.get("pull"):
            page = f"https://github.com/{board.repo}/pull/{pull}"
            # Without it, the task is from before the board looked at the checks.
            look = kept.get("look") or {"state": "ready", "why": ""}
            error = "" if went_on else error
            why = f"{look['why']} {error}".strip()
            if look["state"] == "ready":
                merges = settings.MERGE_LOW_STAKES and kept.get("low_stakes")
                if merges and kept.get("ci_wait") and not error:
                    return None  # the board merges it when CI passed (shared/merge.py)
                what = f"Pull request #{pull} waits for your review. {why}".strip()
                return {"kind": "review", "what": what, "link": page}
            if not why:  # its checks still run
                return None
            if kept.get("repair_waits") and settings.WORK_ISSUES and not error:
                return None  # the board starts the agent when the one at work is done
            need = {"kind": "failure", "what": why, "link": link if reply else page}
            return need if error else {**need, "commit": look["head"]}
        return (
            {"kind": "review", "what": error or "It is in review.", "link": link} if reply else None
        )
    if column == "ready-for-human" and not went_on:
        # Without a chat or a failed start, no agent was here: a person put the issue there.
        if not reply and not (kept.get("worked") and error):
            return None
        return {"kind": "failure", "what": error or NO_REASON, "link": link}
    if not reply:  # in progress, and not by the board
        return None
    if reply.get("error"):
        what = "The agent stopped with an error: see its chat."
    elif not reply.get("done"):
        what = "Open-WebUI stopped before the agent was done. Go on in its chat."
    elif not finished and (not about or went_on):
        return {"kind": "question", "what": ITS_TURN, "link": link}
    elif error and not went_on:
        what = error
    else:  # the board opens the pull request now
        return None
    return {"kind": "failure", "what": what, "link": link}


async def review_need(board: Board, task: Any) -> dict | None:
    """Another person's pull request that the owner was asked to review (shared/reviewer.py). Not while
    its checks run, or while the agent reads it."""
    for number, review in (task.data[DATA_KEY].get("reviews") or {}).items():
        if not review.get("asked") or not review.get("chat"):
            continue
        page = f"https://github.com/{board.repo}/pull/{number}"
        reply = await current_reply(review["chat"])
        if not reply:  # the owner deleted the chat
            then = ""
        elif await at_work(review["chat"], reply):
            if not open_request(reply):
                continue
            then = "Its agent waits for you in the chat."
        elif review.get("offer") and await answered_in(review["chat"], review["offer"]) is False:
            then = "Answer start in its chat, and an agent reads it first."
        elif reply.get("error") or not reply.get("done"):
            then = "The agent stopped before it was done: see its chat."
        else:
            then = "An agent read it: see its chat."
        what = f"You were asked to review pull request #{number}. {then}".strip()
        link = f"/c/{review['chat']}" if reply else page
        return {"kind": "review", "what": what, "link": link, "since": review["at"]}
    return None


async def start_of(board: Board, task: Any, settings: WorkSettings) -> dict | None:
    """The owner starts the agent, in the prepared chat or in the one that the ticket was made in."""
    kept = task.data[DATA_KEY]
    only_mine = board.only_mine and not settings.WORK_ANY_ISSUE
    if settings.WORK_ISSUES or kept.get("blocked") or (only_mine and not kept.get("mine")):
        return None
    if home := await home_of(board, task):
        chat = home.id
    elif kept.get("offer") and await answered(task) is False:
        chat = kept["chat"]
    else:
        return None
    return {"kind": "start", "what": "Answer start in its chat.", "link": f"/c/{chat}"}


def since(task: Any, need: dict) -> int:
    """When this wait began. The task keeps that. One from before it did has the time of its column."""
    kept = task.data[DATA_KEY]
    if "since" in need:
        return need["since"]
    before = kept.get("needs")
    # Another question is another wait. So is a failure of the agent's work after one of a check.
    asked = need["kind"] in ("question", "approval")
    same = before and all(before.get(key) == need.get(key) for key in ("kind", "commit"))
    if same and (not asked or before["what"] == need["what"]):
        return before["since"]
    first = "needs" not in kept and need["kind"] in ("failure", "review")
    return task.status_at if first else now()


async def show_work(user, folder_id: str) -> None:
    """Bring the tags of the tasks, the diagram and the dashboard up to date, and call the owner to a task
    that came to need them. All of this only shows the work, so a problem with it stops nothing."""
    try:
        async with claimed(f"needs:{folder_id}"):  # the last one to look must be the last to write
            board = await board_now(user.id, folder_id)
            if board:
                await tag_cards(user, board)
    except Exception:
        log.warning("Banjo: the tags of the tasks were not updated", exc_info=True)
    await redraw(user, folder_id)
    try:
        await refresh_dashboard(user)  # after the tags: it shows what needs the owner
    except Exception:
        log.warning("Banjo: the dashboard was not updated", exc_info=True)


async def tag_cards(user, board: Board) -> None:
    """The tag `needs-you`, and the one that says which feature an issue is part of. Both are the board's
    own on the tasks of issues: one that a person sets or removes there does not stay. Their other tags
    do."""
    from open_webui.models.tags import Tags, get_tag_id

    tasks = await board_tasks(board.folder_id)
    for number, task in tasks.items():
        kept = task.data[DATA_KEY]
        halted = own_column(task) in ("in-progress", "ready-for-human", "in-review") and kept.get(
            "error"
        )
        if halted and "stopped_at" not in kept:  # it stopped before the tasks kept that
            at = (await stopped(kept.get("chat"), ""))["stopped_at"]
            tasks[number] = await note(user, task.id, stopped_at=at)
    needs = await needs_of(board, tasks)
    tags = await Tags.get_tags_by_resources("task", [task.id for task in tasks.values()])
    for number, task in tasks.items():
        need = needs.get(number)
        if need:
            await call_owner(user, task, need)
        if task.data[DATA_KEY].get("needs") != need:
            task = await note(user, task.id, needs=need)
        # By id, which has no case, with the name.
        has = {tag["id"]: tag["name"] for tag in tags.get(task.id, [])}
        ours = {i: n for i, n in has.items() if i == get_tag_id(NEEDS_TAG) or features_in([n])}
        names = [
            f"{FEATURE_LABEL}{feature}" for feature in task.data[DATA_KEY].get("features") or []
        ]
        names += [NEEDS_TAG] if need else []
        # A tag has at most 64 characters. Only the label of another tracker can be longer.
        wanted = {get_tag_id(name): name for name in names if len(name) <= 64}
        for id in ours.keys() - wanted.keys():
            await Tags.remove_tag_from_resource("task", task.id, ours[id], user.id)
        for id in wanted.keys() - ours.keys():
            await Tags.add_tag_to_resource("task", task.id, wanted[id], user.id)
        if ours.keys() != wanted.keys():
            await tell_browsers(user, task)


async def watch(user, folder_id: str, chat_id: str) -> None:
    """Follow a turn that the owner started in the chat of a task. Open-WebUI does not tell when its
    agent asks something, gets the answer, or is stopped."""
    asked = ""
    reply = await current_reply(chat_id)
    while reply and await at_work(chat_id, reply):
        asks = (open_request(reply) or {}).get("id") or ""
        if asks != asked:
            asked = asks
            await show_work(user, folder_id)
        await asyncio.sleep(1)
        reply = await current_reply(chat_id)
    await show_work(user, folder_id)
