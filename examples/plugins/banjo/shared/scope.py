# Which issues belong on a board, and when a review asks for the owner's action.

from __future__ import annotations

import re
from typing import Any

from owpp.lib import PLUGIN_ID, plugin_stored_valves

from shared.boards import Board, Issue, Ticket, WorkSettings
from shared.forge import Forge, Pull, Remark
from shared.forges import forge_of


def mentions(me: str, text: str) -> bool:
    """Whether `text` names the owner with @login. A login has no case on any site."""
    if not me:
        return False
    return bool(
        re.search(rf"(?<![A-Za-z0-9_.-])@{re.escape(me)}(?![A-Za-z0-9_-])", text, re.IGNORECASE)
    )


def calls_on(me: str, remarks: list[Remark]) -> bool:
    """Whether somebody addressed the owner in a comment: @login, or a reply to one of their comments."""
    own = {remark.id for remark in remarks if remark.mine}
    return any(
        mentions(me, remark.body) or (remark.reply_to is not None and remark.reply_to in own)
        for remark in remarks
        if not remark.mine
    )


async def pulls_any(user, board: Board) -> bool:
    """Whether the board pulls every open issue, not only the issues in the owner's scope."""
    return (
        not board.only_mine or (await plugin_stored_valves(WorkSettings, PLUGIN_ID)).WORK_ANY_ISSUE
    )


async def in_scope(
    user, board: Board, issues: list[Issue], forge: Forge | None = None
) -> set[Ticket]:
    """The issues to pull for this board: created by the owner, assigned to the owner, or named by a
    pull request on which the owner is a requested reviewer. Another tracker chooses its own issues."""
    if board.tracker or not issues:
        return {issue.number for issue in issues}
    forge = forge or forge_of(user, board)
    me = await forge.me()
    known = {issue.number: True for issue in issues}
    found = {issue.number for issue in issues if issue.mine or (issue.author or "").lower() == me}
    for pull in await forge.open_pulls():
        if pull.asked and (number := ticket_of(board, await forge.pull(pull.number), known)):
            found.add(number)
    return found


def ticket_of(board: Board, pull: Pull, tasks: dict[Ticket, Any]) -> Ticket | None:
    """The issue that the pull request is for, if it has a task. The branch of a board says it, or the
    words that close an issue on its site. For another tracker, its key or the line that a board writes."""
    branch, body = pull.branch, pull.body
    for number in tasks:
        if branch == board.branch(number):
            return number
    repo = re.escape(board.repo)
    if board.tracker:
        text = f"{branch}\n{pull.title}\n{body}"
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
    words, page = r"close[sd]?|fix(?:e[sd])?|resolve[sd]?", "issues"
    if board.forge == "gitlab":
        words += r"|(?:clos|fix|resolv|implement)ing|implement(?:s|ed)?"
        page = "-/(?:issues|work_items)"
    closes = rf"\b(?:{words}):?\s+(?:(?:{repo})?#|{re.escape(board.page)}/{page}/)(\d+)\b"
    named = (int(number) for number in re.findall(closes, body, re.IGNORECASE))
    return next((number for number in named if number in tasks), None)
