# Bringing issues and tasks together: the issue wins, and comments go both ways.

from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from owpp.lib import PLUGIN_ID, plugin_app, plugin_stored_valves

from shared.agent import stopped
from shared.boards import (
    COLUMNS,
    DATA_KEY,
    FINISHED,
    LOW_STAKES,
    NEW_IN,
    Board,
    BoardError,
    Issue,
    Ticket,
    WorkSettings,
    by_age,
    change_board,
    claimed,
    features_in,
    ref,
)
from shared.cards import board_tasks, new_cards, note, show_issue
from shared.features import inherit, label_for
from shared.scope import in_scope
from shared.tracker import tracker_of

log = logging.getLogger(__name__)


async def sync_board(user, board: Board) -> dict[Ticket, tuple[Issue, Any]]:
    """Bring every task up to date. Returns the open issues with their tasks."""
    tracker = tracker_of(user, board)
    shown = {}
    async with claimed(f"sync:{board.folder_id}"):  # two at once would make a task twice
        await update_folder(user, board)
        await make_label(user, board)
        before = await board_tasks(board.folder_id)
        issues = await tracker.open_issues()
        there = {issue.number for issue in issues}
        still = [n for n, t in before.items() if t.status not in FINISHED and n not in there]
        issues = [*issues, *await tracker.missed(still)]
        # One that has a task stays until it is finished, also when it is not the owner's any more.
        wanted = await in_scope(board, tracker, issues) | before.keys()
        issues = await inherit(user, board, issues, wanted)
        issues = [issue for issue in issues if issue.number in wanted]
        for task in await new_cards(board.folder_id):
            try:
                issues = await make_issue(user, board, task, issues)
            except Exception as e:  # the next sync tries again
                log.warning("Banjo: no issue for a task of %s: %s", board.repo, e)
                await note(user, task.id, error=f"The issue was not made: {e}")
        tasks = await board_tasks(board.folder_id)
        for issue in issues:
            task = tasks.pop(issue.number, None)
            seen = before.get(issue.number)
            # An agent's run can move an issue while this reads and shows the others.
            while (now := await show_issue(user, board, issue, task, seen=seen)) is None:
                seen = (await board_tasks(board.folder_id)).get(issue.number)
                issue = await tracker.issue(issue.number)
            shown[issue.number] = issue, now
        # No longer open: ask what became of the ones that were.
        for number, task in tasks.items():
            if task.status in ("done", "wontfix"):
                continue
            try:
                issue = await tracker.issue(number)
                if board.jira:  # the query of the board leaves out one that is open
                    issue.outside = issue.own_column not in FINISHED
                await show_issue(user, board, issue, task)
            except BoardError as e:  # it was deleted or transferred: the others go on
                log.warning("Banjo: %s %s: %s", board.repo, ref(number), e)
                why = f"The issue cannot be read: {e}"
                await note(user, task.id, **await stopped(task.data[DATA_KEY].get("chat"), why))
    return shown


async def assign_new() -> bool:
    """Whether a new issue is assigned to the board's owner, when nobody chose an assignee."""
    return (await plugin_stored_valves(WorkSettings, PLUGIN_ID)).ASSIGN_NEW_ISSUES


async def make_issue(user, board: Board, task: Any, issues: list[Issue]) -> list[Issue]:
    """The issue of a task that the owner added. Returns the open issues with it."""
    from open_webui.models.tags import Tags
    from open_webui.models.tasks import Tasks

    tracker = tracker_of(user, board)
    made, body = None, task.description or ""
    mine = task.assignee_id == user.id if task.assignee_id else await assign_new()
    if task.data[DATA_KEY]["new"] == "tried":  # maybe it did arrive, and only the answer got lost
        known = await board_tasks(board.folder_id)
        same = [i for i in issues if i.title == task.title.strip() and i.number not in known]
        # Anybody can have an issue with this title. One that is not assigned shows by its text.
        if mine:
            same = [i for i in same if i.mine]
        else:
            same = [i for i in same if i.body.split() == body.split()]
        made = next(iter(same), None)
    if made is None:
        tags = [tag.name for tag in await Tags.get_tags_by_resource("task", task.id)]
        labels = tuple([await label_for(user, board, x) for x in features_in(tags)])
        await note(user, task.id, new="tried")
        column = task.status if task.status in NEW_IN else NEW_IN[0]
        made = await tracker.create(task.title.strip(), body, column, mine, labels)
    outside = made.outside  # a move does not look at the query
    # The column that the task had then: a move in the meantime shows as a move by hand.
    await note(user, task.id, issue=made.number, column=task.status, new=None, error=None)
    now = await Tasks.get_task_by_id(task.id)
    if now and now.status != task.status:  # its event came before the task had an issue
        made = await tracker.move(made, now.status)
    if now and now.assignee_id != task.assignee_id:
        made = await tracker.assign(made.number, now.assignee_id == user.id)
    made = made.model_copy(update={"outside": outside})
    return [*(i for i in issues if i.number != made.number), made]


async def make_ticket(
    user,
    board: Board,
    title: str,
    body: str,
    column: str,
    blocked_by: list[Ticket],
    labels: tuple[str, ...] = (),
) -> Issue:
    """A new issue and its task, from a chat. One that waits for others comes to its column last: no
    agent can start on it before the board knows what it waits for."""
    tracker = tracker_of(user, board)
    async with claimed(f"sync:{board.folder_id}"):  # a sync would make the task, too
        others = [await tracker.issue(number) for number in dict.fromkeys(blocked_by)]
        others = [other for other in others if other.column not in ("done", "wontfix")]
        made = await tracker.create(
            title, body, NEW_IN[0] if others else column, await assign_new(), labels
        )
        outside = made.outside
        try:
            for other in others:
                await tracker.block(made.number, other.number)
            if others:
                made = await tracker.issue(made.number)  # now it says what it waits for
            if made.own_column != column:
                made = await tracker.move(made, column)
            if lost := [label for label in labels if label not in made.labels]:
                raise BoardError(f"It did not get the labels {', '.join(lost)}.")
        except BoardError as e:
            await show_issue(user, board, made)
            raise BoardError(
                f"{ref(made.number)} is made, and is in {made.column}. Do not make it again. {e}"
            ) from e
        made = made.model_copy(update={"outside": outside})
        await show_issue(user, board, made)
    return made


def in_checkout(board: Board, data: dict) -> dict:
    """What to change in the settings of the board's folder, so that its chats start in the checkout.
    Another machine stays, and so does a directory that says more than one above the checkout."""
    machine = data.get("machine_id") or data.get("terminal_id")
    directory = (data.get("working_directory") or "").rstrip("/")
    if machine not in (None, "", board.machine_id):
        return {}
    if directory and not f"{board.directory}/".startswith(f"{directory}/"):
        return {}
    wanted = {"machine_id": board.machine_id, "working_directory": board.directory}
    return {} if machine and directory == board.directory else wanted


async def update_folder(user, board: Board) -> None:
    """Repair the folder of a board. From an older version, it can put a new task in ready-for-agent,
    where an agent starts, have no column for blocked issues, or start its chats in the machine's default
    folder."""
    from open_webui.models.folders import Folders, FolderUpdateForm

    folder = await Folders.get_folder_by_id(board.folder_id)
    if not folder:
        return
    form = {}
    statuses = (folder.meta or {}).get("statuses") or []
    old = {**COLUMNS[0], "glyph": "backlog"}
    new = [COLUMNS[0] if status == old else status for status in statuses]
    ids = [status.get("id") for status in new]
    if new and "blocked" not in ids:
        place = ids.index("ready-for-agent") if "ready-for-agent" in ids else len(ids)
        new.insert(place, next(column for column in COLUMNS if column["id"] == "blocked"))
    if new != statuses:
        form["meta"] = {"statuses": new}
    if data := in_checkout(board, folder.data or {}):
        form["data"] = data
    if form:
        await Folders.update_folder_by_id_and_user_id(folder.id, user.id, FolderUpdateForm(**form))


async def make_label(user, board: Board) -> None:
    """Make the label `low-stakes` once, so that a person can choose it. A person who deletes it
    keeps it deleted."""
    wanted = (await plugin_stored_valves(WorkSettings, PLUGIN_ID)).MERGE_LOW_STAKES
    if board.labelled or board.tracker or not wanted:
        return
    try:
        tracker = tracker_of(user, board)
        if LOW_STAKES not in {name.lower() for name in await tracker.labels()}:
            about = "Banjo merges its pull request when CI passes"
            await tracker.make_label(LOW_STAKES, "c2e0c6", about)
    except BoardError as e:  # the next sync tries again
        log.warning("Banjo: no label %s in %s: %s", LOW_STAKES, board.repo, e)
        return
    board.labelled = True
    await change_board(user.id, board.folder_id, labelled=True)


async def sync_comments(user, board: Board, number: Ticket, task: Any, updated: str = "") -> dict:
    """New comments go both ways between an issue and its task. To the issue go only the owner's own
    comments: it would show anybody else's as the owner's, and agents trust those. With `updated`,
    the issue is read only when it changed since the last time.

    A comment's `meta` has the id that it has on the issue, or None while it is on its way."""
    from open_webui.internal.db import get_async_db_context
    from open_webui.models.comments import Comment
    from open_webui.models.config import Config
    from open_webui.models.tasks import Tasks
    from open_webui.routers.comments import changed
    from sqlalchemy import select

    if not await Config.get("comments.enable"):
        return {}
    if not board.comments_since:
        board.comments_since = time.time_ns()
        await change_board(user.id, board.folder_id, comments_since=board.comments_since)

    async def change(id: str, **values: Any) -> None:
        async with get_async_db_context() as db:
            comment = await db.get(Comment, id)
            if comment is not None and not comment.deleted_at:
                for name, value in values.items():
                    setattr(comment, name, value)
                await db.commit()

    state = plugin_app().state
    if not hasattr(state, "banjo_seen"):
        state.banjo_seen = {}  # by task: when its issue last changed. Lost with the process.
    result = {"from_issue": 0, "to_issue": 0}
    async with claimed(f"comments:{task.id}"):
        task = await Tasks.get_task_by_id(task.id) or task
        async with get_async_db_context() as db:
            here = select(Comment).where(
                Comment.resource_type == "task", Comment.resource_id == task.id
            )
            mine = (await db.scalars(here.order_by(Comment.created_at))).all()
        waiting = [
            c
            for c in mine
            if c.user_id == user.id
            and not c.deleted_at
            and c.created_at >= board.comments_since
            and (c.meta or {}).get(DATA_KEY, {}).get("id") is None
        ]
        if updated and state.banjo_seen.get(task.id) == updated and not waiting:
            return result
        tracker = tracker_of(user, board)
        theirs = await tracker.comments(number)

        # The ids of comments sent from here are with the task as well: a deleted comment has no
        # meta, and must not come back.
        sent = set((task.data[DATA_KEY] or {}).get("sent") or [])
        known = {(c.meta or {}).get(DATA_KEY, {}).get("id"): c for c in mine} | dict.fromkeys(sent)
        ids = {c.id for c in mine}

        async def arrived(comment: Any, id: Ticket) -> None:
            await change(comment.id, meta={**(comment.meta or {}), DATA_KEY: {"id": id}})
            known[id] = comment
            sent.add(id)

        # On its way when something went wrong: maybe it did arrive.
        for comment in [c for c in waiting if DATA_KEY in (c.meta or {})]:
            for other in theirs:
                same = other.body.split() == comment.content.split()
                if same and other.id not in known and other.mine:
                    await arrived(comment, other.id)
                    waiting.remove(comment)
                    break

        for place, other in enumerate(theirs):  # which keeps the order within a second
            body = other.body.strip()
            text = body if other.mine else f"{other.author}:\n\n{body}"
            old = known.get(other.id)
            if other.id in known:
                # An edit on the issue. What was written here stays as it is here.
                if old is not None and other.id not in sent and old.content != text and body:
                    await change(old.id, content=text, updated_at=time.time_ns())
                    result["from_issue"] += 1
                continue
            id = str(uuid5(NAMESPACE_URL, f"{board.repo}#{task.id}/{other.id}"))
            if id in ids or not body:  # the user deleted it here
                continue
            async with get_async_db_context() as db:
                db.add(
                    Comment(
                        id=id,
                        # The people of the tracker are nobody here: such a comment has no author.
                        user_id=user.id if other.mine else None,
                        resource_type="task",
                        resource_id=task.id,
                        content=text,
                        meta={DATA_KEY: {"id": other.id}},
                        created_at=(at := nanoseconds(other.created) + place),
                        updated_at=at,
                    )
                )
                await db.commit()
            result["from_issue"] += 1

        try:
            for comment in waiting:
                await change(comment.id, meta={**(comment.meta or {}), DATA_KEY: {"id": None}})
                id = await tracker.say(number, comment.content)
                result["to_issue"] += 1
                if id:
                    await arrived(comment, id)
        finally:
            if sent != set((task.data[DATA_KEY] or {}).get("sent") or []):
                await note(user, task.id, sent=sorted(sent, key=by_age))
            if any(result.values()):
                await changed("task", task.id)
        if updated:
            state.banjo_seen[task.id] = updated
    return result


def nanoseconds(when: str) -> int:
    try:
        return int(datetime.fromisoformat(when).timestamp()) * 10**9
    except ValueError:
        return time.time_ns()
