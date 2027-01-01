# The owner as a reviewer. Somebody asks them to review a pull request, and its issue has a task on the
# board. Once all checks passed, the task gets a chat in which an agent reads the change for them. It
# writes nothing on GitHub. The pull requests of the board's own agents are in shared/reviews.py: GitHub
# asks nobody to review their own.
#
# Anybody can open a pull request, and a CODEOWNERS file then asks for the review by itself. So the agent
# starts by itself only for an author who can write to the repository. The owner starts all others.

from __future__ import annotations

import logging
import re
from contextlib import suppress
from typing import Any

from owpp.lib import PLUGIN_ID, plugin_claim, plugin_stored_valves, plugin_unclaim

from shared.agent import (
    ask,
    at_work,
    current_reply,
    make_chat,
    review_prompt,
    set_directory,
    stop_agent,
)
from shared.boards import (
    DATA_KEY,
    Board,
    BoardError,
    Ticket,
    WorkSettings,
    in_background,
    now,
    ref,
)
from shared.cards import board_tasks, note
from shared.github import Pulls, one_line
from shared.limits import limit_in, pause, paused
from shared.machine import Machine
from shared.merge import NO_CI_AFTER
from shared.needs import show_work
from shared.offers import answered_in, drop_chat
from shared.reviews import SETTLES
from shared.tracker import TRUSTED, tracker_of
from shared.triage import read_alone

log = logging.getLogger(__name__)

REVIEW_OFFER = """\
**You were asked to review this pull request, and I have not started.** {why}Answer **start**, and I read \
the change and tell you what matters. You can also tell me first what to look at.

I write nothing on GitHub: the review is yours.

*Banjo wrote this.*"""
BY_A_STRANGER = "Its author cannot write to the repository, so look at the change first: I read it on your machine. "
RUNS = "Its checks still run."
NOT_SEEN = "No check ran yet."


def reviews_of(task: Any) -> dict[str, dict]:
    """What the task keeps of the pull requests that the owner was asked to review, by number: whether
    they still are (`asked`), the commit, what it `waits` for, and the chat with its `offer`. `tree` is
    the commit of the worktree."""
    return task.data[DATA_KEY].get("reviews") or {}


def reviews_in(board: Board, tasks: dict[Ticket, Any]) -> dict[Ticket, list[dict]]:
    """The same, for the status."""
    shown: dict[Ticket, list[dict]] = {}
    for issue, task in tasks.items():
        for number, review in reviews_of(task).items():
            if review.get("asked") or review.get("waits"):
                about = {"pull_request": f"https://github.com/{board.repo}/pull/{number}"}
                about |= {"waits": review["waits"]} if review.get("waits") else {}
                about |= {"chat": f"/c/{review['chat']}"} if review.get("chat") else {}
                shown.setdefault(issue, []).append(about)
    return shown


async def reviews_now(task: Any) -> dict[str, dict]:
    """Without a write: a task that nobody changed must not look changed."""
    from open_webui.models.tasks import Tasks

    return reviews_of(await Tasks.get_task_by_id(task.id) or task)


async def keep(user, task: Any, number: int, review: dict | None) -> None:
    """Only under the claim of `follow_requests`: nobody else writes the reviews."""
    reviews = await reviews_now(task)
    new = {k: v for k, v in reviews.items() if k != str(number)}
    new |= {str(number): review} if review else {}
    if new != reviews:
        await note(user, task.id, reviews=new or None)


async def follow_requests(user, board: Board) -> str:
    """Look at the pull requests that the owner was asked to review. Returns what went wrong, or ""."""
    settings = await plugin_stored_valves(WorkSettings, PLUGIN_ID)
    claim = f"reviews:{board.folder_id}"
    if not await plugin_claim(claim, 300):  # on another worker: twice would make two chats
        return ""
    try:
        tasks = await board_tasks(board.folder_id)
        places = {int(number): task for task in tasks.values() for number in reviews_of(task)}
        if not settings.REVIEW_PULL_REQUESTS and not places:
            return ""
        pulls, asked = Pulls(user, board), set()
        there = await pulls.all_open()
        if settings.REVIEW_PULL_REQUESTS and any(pull["reviewers"] for pull in there.values()):
            me = (await pulls.machine.login()).lower()
            asked = {
                number
                for number, pull in there.items()
                if me in [login.lower() for login in pull["reviewers"]]
            }
        failed = []
        for number in sorted(asked | places.keys()):
            task = places.get(number)
            try:
                if task is None:
                    task = tasks.get(ticket_of(board, await pulls.read(number), tasks))
                if task is None:  # without a task there is no place for the chat
                    log.info("Banjo: no task for pull request #%s of %s", number, board.repo)
                elif number in asked:
                    await follow_request(user, board, task, there[number], settings)
                else:
                    await end_request(user, board, task, number, number in there)
            except Exception as e:  # the others go on, and the next sync tries again
                log.warning("Banjo: the review of #%s of %s: %s", number, board.repo, e)
                why = str(e) or type(e).__name__
                failed.append(f"Review of #{number}: {why}")
                if task is not None:
                    review = (await reviews_now(task)).get(str(number)) or {}
                    review = {**review, "asked": number in asked, "waits": why}
                    await keep(user, task, number, review)
        return "; ".join(failed)
    except BoardError as e:
        return str(e)
    finally:
        await plugin_unclaim(claim)


def ticket_of(board: Board, pull: dict, tasks: dict[Ticket, Any]) -> Ticket | None:
    """The issue that the pull request is for, if it has a task. The branch of a board says it, or the
    words that close an issue on GitHub. For another tracker, its key or the line that a board writes."""
    branch, body = pull["head"]["ref"], pull.get("body") or ""
    for number in tasks:
        if branch == board.branch(number):
            return number
    repo = re.escape(board.repo)
    if board.tracker:
        text = f"{branch}\n{pull['title']}\n{body}"
        for number in tasks:
            key = re.escape(str(number))
            named = (
                rf"^Issue: \[?#?{key}\b"
                if isinstance(number, int)
                else rf"(?<![A-Za-z0-9_-]){key}(?![A-Za-z0-9_])"
            )
            if re.search(named, text, re.IGNORECASE | re.MULTILINE):
                return number
        return None
    closes = (
        r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?):?\s+"
        rf"(?:(?:{repo})?#|https://github\.com/{repo}/issues/)(\d+)\b"
    )
    named = (int(number) for number in re.findall(closes, body, re.IGNORECASE))
    return next((number for number in named if number in tasks), None)


async def end_request(user, board: Board, task: Any, number: int, is_open: bool) -> None:
    """The owner gave their review, or nobody asks for it any more. The chat stays if they used it. The
    worktree goes with the pull request."""
    review = {**reviews_of(task)[str(number)], "asked": False, "waits": None}
    await drop_unused(user, review)
    if not is_open and not await is_busy(review):
        left = await Machine(user, board).remove_review(number, review.get("tree") or "")
        review = {**review, "waits": left} if left else None
    await keep(user, task, number, review)


async def drop_unused(user, review: dict) -> bool:
    """Delete a prepared chat without an answer. Returns whether there was one."""
    if (
        not review.get("offer")
        or await answered_in(review.get("chat"), review["offer"]) is not False
    ):
        return False
    await drop_chat(user, review["chat"])
    review |= {"chat": None, "offer": None}
    return True


async def is_busy(review: dict) -> bool:
    reply = await current_reply(review.get("chat"))
    return bool(reply) and await at_work(review["chat"], reply)


async def follow_request(user, board: Board, task: Any, pull: dict, settings: WorkSettings) -> None:
    """One chat for each request. Later commits start no other one: the owner asks for that in the chat,
    or gets a new request after their review."""
    number, head = pull["number"], pull["head"]
    review = dict(reviews_of(task).get(str(number)) or {})
    made = review.get("asked") and review.get("chat")
    if made and (review["head"] == head or not await drop_unused(user, review)):
        return await keep(user, task, number, {**review, "waits": None})
    if await is_busy(review):  # the agent of an earlier request uses the worktree
        return
    if not review.get("asked") or review.get("head") != head:
        review = {"head": head, "seen": now(), "tree": review.get("tree")}
    review = {**review, "asked": True, "chat": None, "offer": None}
    alone = settings.WORK_ISSUES and pull["author_association"] in TRUSTED
    waits, checked = await why_not_yet(Pulls(user, board), pull, now() - review["seen"])
    if not waits and alone:
        waits = await paused(user.id, board.model)
        if not waits and await other_review(board):
            waits = "An agent reads another pull request first."
    review["waits"] = waits or None
    await keep(user, task, number, review)
    if not waits:
        await begin_review(user, board, task, pull, review, checked, settings, alone)


async def why_not_yet(pulls: Pulls, pull: dict, age: int) -> tuple[str, bool]:
    """What the review waits for, or "", and whether a check passed. Without any check after some time,
    the repository has none."""
    if pull["draft"]:
        return "It is a draft.", False
    checks = await pulls.checks(pull["head"])
    if failed := [check["name"] for check in checks if check["state"] == "failed"]:
        return f"Not all checks passed: {', '.join(failed)[:500]}.", False
    # A workflow that still runs can have jobs that do not show as checks yet.
    running = any(check["state"] == "running" for check in checks)
    if running or (await pulls.ci(pull["head"]))[0] == "running":
        return RUNS, False
    if age < (SETTLES if checks else NO_CI_AFTER):  # not all checks show at once
        return (RUNS if checks else NOT_SEEN), False
    return "", bool(checks)


async def other_review(board: Board) -> bool:
    """Whether an agent reads for the owner already."""
    for task in (await board_tasks(board.folder_id)).values():
        for review in reviews_of(task).values():
            if await is_busy(review):
                return True
    return False


async def begin_review(
    user,
    board: Board,
    task: Any,
    listed: dict,
    review: dict,
    checked: bool,
    settings: WorkSettings,
    alone: bool,
) -> None:
    """Make the chat. The agent starts `alone`, or waits for the owner."""
    number, machine = listed["number"], Machine(user, board)
    pull = await Pulls(user, board).read(number)
    if pull["state"] != "open" or pull["head"]["sha"] != listed["head"]:
        # It changed a moment ago. The schedule looks at the new commit.
        return await keep(user, task, number, {**review, "waits": RUNS})
    tracker = tracker_of(user, board)
    issue = await tracker.issue(task.data[DATA_KEY]["issue"])
    comments = await tracker.comments(issue.number)
    if left := await machine.remove_review(number, review.get("tree") or ""):
        raise BoardError(left)
    review["tree"] = listed["head"]  # first: a restart after this must still know the worktree
    await keep(user, task, number, review)
    await machine.add_review(number, listed["head"], pull["base"]["ref"])
    path, title = board.review_copy(number), one_line(pull["title"])
    offer = ""
    if not alone:
        known = pull["author_association"] in TRUSTED
        offer = REVIEW_OFFER.format(why="" if known else BY_A_STRANGER)
    chat_id, question, reply = await make_chat(
        user,
        board,
        issue,
        task,
        review_prompt(issue, comments, pull, title, checked),
        offer,
        reading=path,
        title=f"Review: {ref(number)} {title}",
    )
    review |= {"chat": chat_id, "offer": reply if offer else None, "at": now()}
    await keep(user, task, number, review)
    if offer:
        await set_directory(user, board, issue.number, chat_id, path)
        return
    await ask(user, board, issue.number, chat_id, question, reply, path)
    in_background(attend(user, board, chat_id, reply, settings.MAX_RUN_MINUTES))


async def attend(user, board: Board, chat_id: str, reply_id: str, minutes: int) -> None:
    """Follow an agent that reads alone, until the review needs the owner."""
    try:
        reply = await read_alone(user, chat_id, reply_id, minutes)
    except Exception as e:
        log.warning("Banjo: a review of %s stopped: %s", board.repo, e)
        with suppress(Exception):
            await stop_agent(chat_id)
        reply = await current_reply(chat_id)
    if limit := limit_in(reply):
        await pause(user.id, board.model, limit)
    await show_work(user, board.folder_id)
