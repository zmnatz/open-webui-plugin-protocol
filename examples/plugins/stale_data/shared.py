# What one user owns and has not touched for a while: for the page (function.py) and the tool
# (tool.py). Every query filters by the user's id, so neither can show another user's data.

from __future__ import annotations

import time
from datetime import datetime
from typing import Any

DAY = 86400
KINDS = ("chats", "notes", "files", "canvases", "artifacts")
UNTITLED = "Untitled"


def _seconds(epoch: Any) -> float:
    """Epoch seconds: notes, canvases and artifacts keep their times in nanoseconds."""
    value = float(epoch or 0)
    return value / 1e9 if value > 1e12 else value


def _item(row: Any, title: str, url: str, changed: Any, flags: list[str], **more: Any) -> dict:
    when = _seconds(changed)
    return {
        "id": row.id,
        "title": title or UNTITLED,
        "url": url,
        "last_changed": datetime.fromtimestamp(when).strftime("%Y-%m-%d"),
        "age_days": int((time.time() - when) // DAY),
        "flags": flags,
        **more,
    }


async def _pins(db: Any, user_id: str) -> set[tuple[str, str]]:
    from open_webui.models.pins import ResourcePin
    from sqlalchemy import select

    query = select(ResourcePin.resource_type, ResourcePin.resource_id)
    return {(t, i) for t, i in (await db.execute(query.filter_by(user_id=user_id))).all()}


async def _chats(db: Any, user_id: str, before: int) -> list[dict]:
    from open_webui.models.chats import Chat
    from sqlalchemy import select

    query = (
        select(Chat.id, Chat.title, Chat.updated_at, Chat.pinned, Chat.archived)
        .where(Chat.user_id == user_id, Chat.updated_at < before)
        .where(Chat.meta["internal"].as_boolean().is_not(True))
        .order_by(Chat.updated_at)
    )
    return [
        _item(
            row,
            row.title,
            f"/c/{row.id}",
            row.updated_at,
            [name for name in ("pinned", "archived") if getattr(row, name)],
        )
        for row in (await db.execute(query)).all()
    ]


async def _library(db: Any, user_id: str, before: int, kind: str, pins: set) -> list[dict]:
    """Notes, canvases or artifacts. An artifact that a plugin installed is the plugin's: it
    would come back."""
    from open_webui.models.artifacts import Artifact
    from open_webui.models.canvases import Canvas
    from open_webui.models.notes import Note
    from sqlalchemy import select

    model, one = {
        "notes": (Note, "note"),
        "canvases": (Canvas, "canvas"),
        "artifacts": (Artifact, "artifact"),
    }[kind]
    query = (
        select(model.id, model.title, model.updated_at, model.meta)
        .where(model.user_id == user_id, model.updated_at < before * 10**9)
        .order_by(model.updated_at)
    )
    return [
        _item(
            row,
            row.title,
            f"/{kind}/{row.id}",
            row.updated_at,
            ["pinned"] if (one, row.id) in pins else [],
        )
        for row in (await db.execute(query)).all()
        if not (isinstance(row.meta, dict) and row.meta.get("owpp"))
    ]


async def _files(db: Any, user_id: str, before: int) -> list[dict]:
    """Files, with the user's chats that use each one. A file in a knowledge base is in use
    however old it is, so it is left out."""
    from open_webui.models.chats import Chat, ChatFile
    from open_webui.models.files import File
    from open_webui.models.knowledge import KnowledgeFile
    from sqlalchemy import select

    in_knowledge = select(KnowledgeFile.id).where(KnowledgeFile.file_id == File.id).exists()
    query = (
        select(File.id, File.filename, File.created_at, File.meta)
        .where(File.user_id == user_id, File.created_at < before, ~in_knowledge)
        .order_by(File.created_at)
    )
    rows = (await db.execute(query)).all()
    uses = (
        select(ChatFile.file_id, Chat.id, Chat.title)
        .join(Chat, Chat.id == ChatFile.chat_id)
        .where(Chat.user_id == user_id)
        .distinct()
    )
    chats: dict[str, list[dict]] = {}
    for file_id, chat_id, title in (await db.execute(uses)).all() if rows else []:
        chats.setdefault(file_id, []).append({"title": title or UNTITLED, "url": f"/c/{chat_id}"})
    return [
        _item(
            row,
            row.filename,
            f"/api/v1/files/{row.id}/content",
            row.created_at,
            [],
            size=int((row.meta or {}).get("size") or 0),
            chats=chats.get(row.id, []),
        )
        for row in rows
    ]


async def stale_data(user_id: str, days: int, kinds: tuple[str, ...] = KINDS) -> dict[str, list]:
    """{kind: items}, the oldest first: what `user_id` owns and last changed over `days` ago."""
    from open_webui.internal.db import get_async_db_context

    before = int(time.time()) - max(int(days), 1) * DAY
    found: dict[str, list] = {}
    async with get_async_db_context() as db:
        pins = await _pins(db, user_id)
        for kind in kinds:
            if kind == "chats":
                found[kind] = await _chats(db, user_id, before)
            elif kind == "files":
                found[kind] = await _files(db, user_id, before)
            else:
                found[kind] = await _library(db, user_id, before, kind, pins)
    return found


def size_text(size: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"
