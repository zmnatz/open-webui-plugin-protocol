# A larger feature is built on a branch of its own. The label `part-of:<branch>` on an issue says that it
# is part of it: its work starts from that branch, and its pull request goes into it. The task has a tag
# with the same name, so both places say it in the same words.

from __future__ import annotations

import logging

from shared.boards import (
    FEATURE_LABEL,
    NEW_IN,
    Board,
    BoardError,
    Issue,
    Ticket,
    features_in,
    is_branch,
    ref,
)
from shared.forge import one_line
from shared.machine import Machine
from shared.tracker import tracker_of

log = logging.getLogger(__name__)

LONGEST = 50  # characters of a label's name: GitHub takes no more, and the other sites do


async def open_features(user, board: Board) -> dict[str, str]:
    """The features that have a label and still have their branch, each with what its label says. They only
    help an agent, so a problem with them stops nothing."""
    try:
        labels = await tracker_of(user, board).labels()
        found = {
            branch: one_line(about)
            for name, about in labels.items()
            for branch in features_in([name])
            if is_branch(branch)
        }
        there = await Machine(user, board).branches(list(found)) if found else []
    except BoardError as e:
        log.warning("Banjo: the features of %s are not known: %s", board.repo, e)
        return {}
    return {branch: found[branch] for branch in there}


async def label_for(user, board: Board, branch: str, make: bool = True) -> str:
    """The label of the feature on this branch. With `make`, the repository has it afterwards. Refuses a
    branch that is not on the remote: no work could start from it."""
    branch = branch.strip()
    if board.tracker:
        raise BoardError(
            f"Set the label {FEATURE_LABEL}{branch} in the tracker itself: the board cannot."
        )
    label = f"{FEATURE_LABEL}{branch}"
    if not is_branch(branch) or len(label) > LONGEST:
        most = LONGEST - len(FEATURE_LABEL)
        raise BoardError(
            f"{branch[:80]!r} is not the name of a branch with at most {most} characters."
        )
    if branch == board.base:
        raise BoardError(
            f"{branch} is the base branch of the board. An issue needs no label for it."
        )
    tracker = tracker_of(user, board)
    if not await Machine(user, board).has_branch(branch):
        raise BoardError(
            f"There is no branch {branch} on {board.site.title}. To start the feature, make it in the checkout: "
            f"`git fetch origin` and `git push origin origin/{board.base}:refs/heads/{branch}`."
        )
    names = {name.lower(): name for name in await tracker.labels()}
    if label.lower() not in names and make:
        about = f"Part of a feature: starts from {branch}, and merges into it"[:100]
        await tracker.make_label(label, "bfd4f2", about)
    return names.get(label.lower(), label)


async def inherit(user, board: Board, issues: list[Issue], wanted: set[Ticket]) -> list[Issue]:
    """A sub-issue is part of the feature that its open parent is part of. It gets the label itself, so
    that everybody sees it. One with a feature of its own keeps that, and so does work under way. Only
    the `wanted` ones get it: the others are not the board's, but can be a parent."""
    known = {issue.number: issue for issue in issues}
    tracker = tracker_of(user, board)

    def from_above(issue: Issue) -> list[str]:
        seen = set()
        above = issue
        while above and not above.features and above.number not in seen:
            seen.add(above.number)
            above = known.get(above.parent)
        return above.features if above else []

    marked = []
    for issue in issues:
        new = not issue.features and issue.parent and issue.own_column in NEW_IN
        if new and issue.number in wanted and len(features := from_above(issue)) == 1:
            try:
                label = f"{FEATURE_LABEL}{features[0]}"
                issue = await tracker.mark(issue.number, label)
            except BoardError as e:  # the next sync tries again
                log.warning("Banjo: no label of its parent on %s: %s", ref(issue.number), e)
        marked.append(issue)
    return marked
