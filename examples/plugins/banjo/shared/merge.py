# The label `low-stakes`: the board merges the pull request of such an issue when CI passed. The board
# does it, and never the agent, after it checked the facts.

from __future__ import annotations

import logging
from typing import Any

from owpp.lib import PLUGIN_ID, plugin_claim, plugin_stored_valves, plugin_unclaim

from shared.boards import (
    DATA_KEY,
    LOW_STAKES,
    Board,
    BoardError,
    NotFinished,
    WorkSettings,
    now,
    ref,
)
from shared.cards import note
from shared.cleanup import is_answering
from shared.github import Pulls
from shared.machine import Machine
from shared.tracker import tracker_of

log = logging.getLogger(__name__)

SETTLE = 300  # seconds after a new commit: not all of its checks show at once
NO_CI_AFTER = 900  # with no check by then, there is no CI
CI_FILES = (".github/workflows/", ".github/actions/")

NO_CI = (
    f"No check of CI passed or failed on this pull request, so the board ignores `{LOW_STAKES}`: "
    "a person merges it. If the repository has no CI, set up CI that tests each pull request. "
    "Then the board can merge the next ones."
)


async def merge_low_stakes(user, board: Board, task: Any, pull: dict) -> bool:
    """Merge the open pull request of a low-stakes issue, if all is well. Returns whether it is
    merged now. When a person is needed, the issue says why, once for each commit, and only once
    that there is no CI."""
    kept = task.data[DATA_KEY]
    if task.status != "in-review" or not kept.get("low_stakes"):
        return False
    if not (await plugin_stored_valves(WorkSettings, PLUGIN_ID)).MERGE_LOW_STAKES:
        return False
    claim = f"merge:{task.id}"
    if not await plugin_claim(claim, 300):  # on another worker: twice would comment twice
        return False
    try:
        return await try_merge(user, board, task, pull)
    except BoardError as e:  # `gh` may not read the checks, or the worktree is gone
        await note(user, task.id, not_merged=f"Not merged: {e}", ci_wait=None)
        return False
    finally:
        await plugin_unclaim(claim)


async def try_merge(user, board: Board, task: Any, pull: dict) -> bool:
    kept, number = task.data[DATA_KEY], pull["number"]
    board = board.within(kept.get("features"))
    sha = (pull.get("head") or {}).get("sha") or ""
    if not sha or pull.get("draft") or (pull.get("base") or {}).get("ref") != board.target:
        if kept.get("ci_wait"):  # it waits for a person, and not for CI
            await note(user, task.id, ci_wait=None)
        return False
    seen = kept.get("head")
    if not seen or seen[0] != sha:
        await note(user, task.id, head=[sha, now()], ci_wait=True, not_merged=None)
        return False
    age = now() - seen[1]
    if await is_answering(kept.get("chat")):  # it can be about to add commits
        return False

    async def wait(why: str, soon: bool = False) -> bool:
        """With `soon`, the schedule looks again at its next turn, also with a webhook."""
        await note(user, task.id, not_merged=why, ci_wait=soon or None)
        return False

    async def tell(why: str, once_for: str = sha) -> bool:
        """Leave it to a person."""
        told = (await note(user, task.id, not_merged=why, ci_wait=None)).data[DATA_KEY]
        if told.get("merge_told") != once_for:
            await tracker_of(user, board).comment(kept["issue"], why)
            await note(user, task.id, merge_told=once_for)
        return False

    try:
        local = await Machine(user, board).finished_work(kept["issue"])
    except NotFinished as e:
        return await wait(f"Not merged: {e}")
    if local != sha:
        return await wait("Not merged: the branch and the issue's worktree differ.")
    if age < SETTLE:
        return False
    pulls = Pulls(user, board)
    verdict, failed = await pulls.ci(sha)
    if verdict == "running":
        return await wait("CI still runs.", soon=True)
    if verdict == "none":
        if age < NO_CI_AFTER:
            return await wait("No check ran yet.", soon=True)
        return await tell(NO_CI, once_for="no CI")
    stays = f"The board did not merge this `{LOW_STAKES}` pull request"
    if verdict == "failed":
        return await tell(f"{stays}. CI failed: {', '.join(failed)[:500]}.")
    if any(file.startswith(CI_FILES) for file in await pulls.files(number)):
        return await tell(f"{stays}: it changes the CI itself. A person merges it.")
    if await pulls.changes_requested(number):
        return await tell(f"{stays}: a review asked for changes.")
    # Again, right before the merge: a person can have taken the label away, or moved the issue.
    issue = await tracker_of(user, board).issue(kept["issue"])
    if not issue.low_stakes or issue.column != "in-review":
        return False
    try:
        await pulls.merge(number, sha)
    except BoardError as e:
        if not (await pulls.read(number)).get("merged"):  # the answer can be what got lost
            return await tell(f"{stays}. GitHub refused: {str(e)[-500:]}")
    await note(user, task.id, not_merged=None, ci_wait=None)
    try:
        text = f"Merged: the issue is `{LOW_STAKES}`, and CI passed on {sha[:12]}."
        await tracker_of(user, board).comment(kept["issue"], text)
    except BoardError as e:  # it is merged all the same
        log.warning("Banjo: no comment on %s %s: %s", board.repo, ref(kept["issue"]), e)
    return True
