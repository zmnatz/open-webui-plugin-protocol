# A larger feature is built on a branch of its own. The label `part-of:<branch>` on an issue says that it
# is part of it: its work starts from that branch, and its pull request goes into it. The task has a tag
# with the same name, so both places say it in the same words.

from __future__ import annotations

import logging

from shared.boards import NEW_IN, PART_OF, Board, BoardError, Issue, is_branch, ref
from shared.github import one_line
from shared.machine import Machine
from shared.tracker import tracker_of

log = logging.getLogger(__name__)

LONGEST = 50  # characters of a label's name on GitHub


async def open_features(user, board: Board) -> dict[str, str]:
    """The features that have a label and still have their branch, each with what its label says."""
    labels = await tracker_of(user, board).labels()
    found = {
        name[len(PART_OF) :].strip(): one_line(about)
        for name, about in labels.items()
        if name.lower().startswith(PART_OF)
    }
    found = {branch: about for branch, about in found.items() if is_branch(branch)}
    there = await Machine(user, board).branches(list(found)) if found else []
    return {branch: found[branch] for branch in there}


async def label_for(user, board: Board, branch: str, make: bool = True) -> str:
    """The label of the feature on this branch. With `make`, the repository has it afterwards. Refuses a
    branch that is not on GitHub: no work could start from it."""
    branch = branch.strip()
    if board.tracker:
        raise BoardError(
            f"Set the label {PART_OF}{branch} in the tracker itself: the board cannot."
        )
    label = f"{PART_OF}{branch}"
    if not is_branch(branch) or len(label) > LONGEST:
        most = LONGEST - len(PART_OF)
        raise BoardError(
            f"{branch[:80]!r} is not the name of a branch with at most {most} characters."
        )
    if branch == board.base:
        raise BoardError(
            f"{branch} is the base branch of the board. An issue needs no label for it."
        )
    machine = Machine(user, board)
    if not await machine.has_branch(branch):
        raise BoardError(
            f"There is no branch {branch} on GitHub. To start the feature, make it in the checkout: "
            f"`git fetch origin` and `git push origin origin/{board.base}:refs/heads/{branch}`."
        )
    names = {name.lower(): name for name in await tracker_of(user, board).labels()}
    if label.lower() not in names and make:
        form = {
            "name": label,
            "color": "bfd4f2",
            "description": f"Part of a feature: starts from {branch}, and merges into it"[:100],
        }
        await machine.write("POST", f"repos/{board.repo}/labels", form)
    return names.get(label.lower(), label)


async def inherit(user, board: Board, issues: list[Issue]) -> list[Issue]:
    """A sub-issue is part of the feature that its open parent is part of. It gets the label itself, so
    that everybody sees it. One with a feature of its own keeps that, and so does work under way."""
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
        if new and len(features := from_above(issue)) == 1:
            try:
                label = f"{PART_OF}{features[0]}"
                issue = await tracker.mark(issue.number, label)
            except BoardError as e:  # the next sync tries again
                log.warning("Banjo: no label of its parent on %s: %s", ref(issue.number), e)
        marked.append(issue)
    return marked
