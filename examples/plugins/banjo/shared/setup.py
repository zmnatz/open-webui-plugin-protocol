# Making a board, in a new folder or in one that the user has.

from __future__ import annotations

import time
from typing import Any

from shared.boards import (
    COLUMNS,
    Board,
    BoardError,
    JiraProject,
    boards_of,
    load_boards,
    save_boards,
)
from shared.machine import Machine
from shared.owner import owner_of, owner_request
from shared.sync import in_checkout, sync_board
from shared.tracker import check_stages, tracker_of


async def own_folder(user, wanted: str) -> Any:
    """The user's folder with this id, link or name."""
    from open_webui.models.folders import Folders

    folders = await Folders.get_folders_by_user_id(user.id)
    id = wanted.strip().rstrip("/").split("/")[-1]
    found = [f for f in folders if f.id == id] or [
        f for f in folders if f.name.lower() == wanted.strip().lower()
    ]
    if not found:
        names = ", ".join(sorted(f.name for f in folders)[:30]) or "none"
        raise BoardError(f"You have no folder {wanted}. Your folders: {names}.")
    if len(found) > 1:
        ids = ", ".join(f.id for f in found)
        raise BoardError(f"Several of your folders have the name {wanted}. Use an id: {ids}.")
    return found[0]


async def refuse_same_query(user, project: JiraProject, folder_id: str) -> None:
    """Two boards with the same issues would work them twice. Queries that only overlap are for the user
    to see: nothing can compare them."""

    def same(other: JiraProject) -> bool:
        return (other.site, other.key, other.jql.lower()) == (
            project.site,
            project.key,
            project.jql.lower(),
        )

    for other in await boards_of(user):
        if other.folder_id != folder_id and other.jira and same(other.jira):
            raise BoardError(
                f"Your board of {other.repo} has the same query in {project.key} already. Two boards "
                "would work the same issues."
            )


async def adopt_folder(user, folder: Any, board: Board) -> None:
    """Give a folder the board's columns. All that is in it stays: tasks and chats go to the column
    that is closest to the one they are in. Its chats start in the checkout from now on: see
    `in_checkout` for what stays."""
    from open_webui.internal.db import get_async_db_context
    from open_webui.models.chats import Chat, Chats
    from open_webui.models.folders import Folders, FolderUpdateForm
    from open_webui.models.tasks import Tasks, matching_status, status_glyph, task_statuses
    from sqlalchemy import select

    old, data = task_statuses(folder.meta), folder.data or {}
    form = {"meta": {"statuses": COLUMNS}}
    if changed := in_checkout(board, data):
        form["data"] = changed
    if not await Folders.update_folder_by_id_and_user_id(
        folder.id, user.id, FolderUpdateForm(**form)
    ):
        raise BoardError("Open-WebUI did not change the folder.")
    await Tasks.remap_statuses(folder.id, old, COLUMNS)
    async with get_async_db_context() as db:
        chats = (
            await db.execute(select(Chat.id, Chat.meta).where(Chat.folder_id == folder.id))
        ).all()
    ids = [column["id"] for column in COLUMNS]
    for chat_id, meta in chats:
        status = (meta or {}).get("folder_status")
        if status and status not in ids:
            closest = matching_status(COLUMNS, status_glyph(old, status))
            await Chats.update_chat_folder_status_by_id(chat_id, folder.id, None, closest)


async def create_board(user, board: Board, folder_name: str = "", check=None) -> Board:
    """Make the board, in a new folder or in one that the user has. `check` is the caller's own
    last check: when it raises, nothing was made or changed."""
    from open_webui.models.config import Config
    from open_webui.models.folders import FolderForm, Folders
    from open_webui.routers.folders import check_folders_permission

    if not await Config.get("tasks.enable"):  # off by default: the board would be there, unseen
        raise BoardError("Tasks are off in Open-WebUI. An admin turns them on in the settings.")
    if await owner_of(user.id) is None:
        raise BoardError("You need the permission to use automations: a board works on its own.")
    boards = await load_boards(user.id)
    for other in boards:
        if other.page.lower() == board.page.lower() and await Folders.get_folder_by_id_and_user_id(
            other.folder_id, user.id
        ):
            raise BoardError(f"You already have a board for {board.repo}.")
    await check_folders_permission(await owner_request(user), user)
    folder = await own_folder(user, folder_name) if folder_name.strip() else None
    if folder and (taken := next((b.repo for b in boards if b.folder_id == folder.id), None)):
        raise BoardError(f"The folder {folder.name} is the board of {taken} already.")
    await Machine(user, board).check()
    if board.jira:
        await refuse_same_query(user, board.jira, "")
        await check_stages(user, board.machine_id, board.jira)
    # Read first, so that a repository it cannot read leaves no folder behind, or a changed one.
    await tracker_of(user, board).open_issues()
    if check:
        await check()
    if folder:
        await adopt_folder(user, folder, board)
    else:
        folder = await Folders.insert_new_folder(
            user.id,
            FolderForm(
                name=board.repo,
                data={"machine_id": board.machine_id, "working_directory": board.directory},
                meta={"statuses": COLUMNS},
            ),
        )
        if folder is None:
            raise BoardError("Open-WebUI did not create the folder.")
    board = board.model_copy(update={"folder_id": folder.id, "comments_since": time.time_ns()})
    await save_boards(
        user.id,
        lambda boards: [*(b for b in boards if b.page.lower() != board.page.lower()), board],
    )
    await sync_board(user, board)
    return board
