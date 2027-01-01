# The board calls its owner: a comment on the task with the question or the reason, and an entry for it in
# their inbox. Nothing of it goes to the issue, because `sync_comments` sends only what the owner wrote.

from __future__ import annotations

import logging
import time
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from shared.agent import in_its_place
from shared.boards import DATA_KEY
from shared.cards import note

log = logging.getLogger(__name__)

NO_REASON = "It needs a person."
# The account that the calls come from. Nobody can own an address that ends in `.invalid`.
BANJO_ID = str(uuid5(NAMESPACE_URL, "banjo/account"))
BANJO_EMAIL = "banjo@banjo.invalid"
ITS_TURN = "The agent waits for you in its chat."
LEADS = {
    "question": "",
    "approval": "The agent needs your approval: ",
    "failure": "This needs you: ",
}


async def call_owner(user, task: Any, need: dict) -> None:
    """One comment and one entry for each wait, however often this is called. A problem with them stops
    nothing: the next sync tries again."""
    if need["kind"] not in LEADS or need["what"] == NO_REASON:
        return
    id, kept = call_id(task, need), task.data[DATA_KEY]
    before = kept.get("needs") or need
    # A deleted chat makes a failure of a question that the owner was called for.
    same = before["kind"] != need["kind"] and before["what"] == need["what"]
    # A talk about a failed check or a review does not make another problem of it.
    problem = [need["commit"], need["what"]] if need.get("commit") else None
    same = same or (problem and kept.get("called_for") == problem)
    if kept.get("called") == id:
        return
    try:
        if same and kept.get("called"):
            await note(user, task.id, called=id)
        elif await write_comment(task, id, call_text(need)):
            await add_to_inbox(user, task, id)
            await note(user, task.id, called=id, called_for=problem)
    except Exception:
        log.warning("Banjo: the owner was not called for the task %s", task.id, exc_info=True)


def call_id(task: Any, need: dict) -> str:
    """The same for the same wait. The reason of a failure can change during it. In a talk, each reply
    of the agent begins another wait, and only the first one of a chat is a call."""
    wait = [need["kind"], need["since"], need.get("commit")]
    if need["kind"] != "failure":
        wait = [need["link"]] if need["what"] == ITS_TURN else [*wait, need["what"]]
    return str(uuid5(NAMESPACE_URL, f"{task.id}/call/{wait}"))


def call_text(need: dict) -> str:
    what = in_its_place(need["what"][:4000])
    public = "A reply here is also published on the issue"
    if need["kind"] == "question":
        last = (
            f"Answer with a comment here, or [in the chat]({need['link']}). {public}, so give a private "
            "answer only in the chat."
        )
    elif need["link"].startswith("/c/"):
        last = (
            f"[Answer in the chat]({need['link']}). {public}, so give a private answer only there."
        )
    elif need["link"].startswith("https://"):
        last = f"[Open the pull request]({need['link']}). The chat is gone. {public}."
    else:
        last = f"It has no chat. {public}."
    return f"{LEADS[need['kind']]}{what}\n\n---\n\n{last}"


async def write_comment(task: Any, id: str, text: str) -> bool:
    """Whether the comment is there now. Banjo is its author: one of the owner would go to the issue."""
    from open_webui.internal.db import get_async_db_context
    from open_webui.models.comments import Comment
    from open_webui.models.config import Config
    from open_webui.routers.comments import changed

    if not await Config.get("comments.enable"):
        return False
    async with get_async_db_context() as db:
        if await db.get(Comment, id):
            return True
    await make_account()
    async with get_async_db_context() as db:
        at = time.time_ns()
        db.add(
            Comment(
                id=id,
                user_id=BANJO_ID,
                resource_type="task",
                resource_id=task.id,
                content=text,
                created_at=at,
                updated_at=at,
            )
        )
        await db.commit()
    await changed("task", task.id)
    return True


async def make_account() -> None:
    """Open-WebUI takes the name on a comment and on an entry only from an account. This one is archived
    and has no password: nobody can sign in with it, and it is not among the active users."""
    from open_webui.internal.db import get_async_db_context
    from open_webui.models.users import User
    from sqlalchemy.exc import IntegrityError

    async with get_async_db_context() as db:
        if await db.get(User, BANJO_ID):
            return
        now = int(time.time())
        db.add(
            User(
                id=BANJO_ID,
                email=BANJO_EMAIL,
                name="Banjo",
                role="pending",
                profile_image_url="/user.png",
                archived_at=now,
                last_active_at=now,
                created_at=now,
                updated_at=now,
            )
        )
        try:
            await db.commit()
        except IntegrityError:  # another worker made it at the same moment
            await db.rollback()


async def add_to_inbox(user, task: Any, id: str) -> None:
    """Open-WebUI adds nothing when its notifications are off, or when it has the entry already."""
    from open_webui.internal.db import get_async_db_context
    from open_webui.models.comments import Comment
    from open_webui.models.notifications import emit_changes, insert_notifications

    async with get_async_db_context() as db:
        comment = await db.get(Comment, id)
        if comment is None or comment.deleted_at:  # the owner has seen it
            return
        told = await insert_notifications(
            recipients={user.id: "comment.created"},
            event_key=f"comment:{id}:created",
            resource_type="task",
            resource_id=task.id,
            object_type="comment",
            object_id=id,
            actor_id=comment.user_id,
            db=db,
        )
        await db.commit()
    await emit_changes(told)
