# Which open issues belong on a board: those that concern its owner. Others can work in the repository too.

from __future__ import annotations

import logging
import re
from typing import Any

from shared.boards import Board, BoardError, Issue, Ticket
from shared.forge import Pull
from shared.tracker import ForgeIssues, JiraIssues, OwnTracker

log = logging.getLogger(__name__)


async def in_scope(
    board: Board, tracker: ForgeIssues | JiraIssues | OwnTracker, issues: list[Issue]
) -> set[Ticket]:
    """The issues that the owner created or has assigned to them. On the repository's own site, also
    those of a pull request that they are asked to review. The command of another tracker chooses its
    issues itself: it does not say who created one."""
    if isinstance(tracker, OwnTracker):
        return {issue.number for issue in issues}
    me = (await tracker.me()).lower()
    found = {issue.number for issue in issues if issue.mine or issue.author.lower() == me}
    if isinstance(tracker, JiraIssues):
        return found
    others = {issue.number: issue for issue in issues if issue.number not in found}
    if not others:
        return found
    for pull in await tracker.forge.open_pulls():
        if not pull.asked:
            continue
        try:
            number = ticket_of(board, await tracker.forge.pull(pull.number), others)
        except BoardError as e:  # the next sync tries again
            log.warning("Banjo: pull request #%s of %s: %s", pull.number, board.repo, e)
            continue
        if number is not None:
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
    if board.elsewhere:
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
