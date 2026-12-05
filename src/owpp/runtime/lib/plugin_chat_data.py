# Plugin chat data library (docs/libraries.md), inserted by `include: [chat_data]`.
# Save and read a JSON value that lives with a chat, under a key of your own, in
# that chat's metadata (so it is deleted with the chat). A temporary chat has no
# database row, so its values are kept in memory until Open-WebUI restarts.

import asyncio as _asyncio
import inspect as _inspect
import json as _json
import random as _random
import re as _re
import sys as _sys
import types as _types
import uuid as _uuid

# meta key that holds each plugin key's revision: {key: revision}. A write sets a new
# random revision; plugin_chat_update writes only if the token is still the one it read.
_REVISIONS = "owpp_rev"
# How many times plugin_chat_update reads, changes and tries to write.
_TRIES = 10
_UNCHECKED = object()  # _db_set: write whatever the saved revision is


class ChatNotSaved(RuntimeError):
    """The chat has no database row (yet). The message is what a model sees."""

    def __init__(self, chat_id: str):
        super().__init__(f"Chat {chat_id} is not saved yet: send a message first, then retry.")


class ChatDataConflict(RuntimeError):
    """Other writes kept changing the value while plugin_chat_update ran. The message
    is what a model sees."""

    def __init__(self, chat_id: str):
        super().__init__(f"Chat {chat_id} kept changing while this change was saved: retry.")


def _chat_state() -> _types.ModuleType:
    """State shared by every plugin's copy of this code (the function's and the
    tool's are separate modules): the temporary chats' values and the locks."""
    state = _sys.modules.get("_plugin_chat_data")
    if state is None:
        state = _types.ModuleType("_plugin_chat_data")
        state.temp, state.locks = {}, {}
        _sys.modules["_plugin_chat_data"] = state
    return state


def _chat_key(key: str) -> str:
    """The key goes into SQL, so it is restricted to a plain identifier. Pick one
    per plugin (its id is a good choice); two plugins must not share one."""
    if not isinstance(key, str) or not _re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", key):
        raise ValueError("a chat data key must be a plain identifier (letters, digits, _)")
    if key == _REVISIONS:
        raise ValueError(f"{_REVISIONS} is the chat data library's own key")
    return key


def plugin_chat_is_temp(chat_id: str) -> bool:
    """Whether the chat is temporary (no database row), as Open-WebUI decides: its ids start
    with `temporary:`, or `local:` in older versions."""
    try:
        from open_webui.utils.chat_id import is_temporary_chat_id
    except ImportError:  # an Open-WebUI from before utils.chat_id
        return str(chat_id).startswith(("temporary:", "local:"))
    return is_temporary_chat_id(str(chat_id))


def _meta_dict(meta) -> dict:
    if isinstance(meta, str):
        meta = _json.loads(meta)
    return meta if isinstance(meta, dict) else {}


async def _db_read(chat_id: str, key: str):
    """The saved value and its revision. Raises ChatNotSaved if the chat has no row."""
    from open_webui.internal.db import get_async_db_context
    from open_webui.models.chats import Chat
    from sqlalchemy import select

    async with get_async_db_context() as session:
        row = (await session.execute(select(Chat.meta).filter_by(id=chat_id))).one_or_none()
    if row is None:
        raise ChatNotSaved(chat_id)
    meta = _meta_dict(row[0])
    return meta.get(key), _meta_dict(meta.get(_REVISIONS)).get(key)


async def _db_set(chat_id: str, key: str, value, expect=_UNCHECKED) -> bool:
    """Save the value with a new revision. With `expect`, only if the saved revision is
    still `expect` (None: no revision yet). Returns whether a row changed."""
    from open_webui.internal.db import get_async_db_context
    from open_webui.models.chats import Chat
    from sqlalchemy import select, text, update

    table = Chat.__tablename__
    params = {"v": _json.dumps(value), "rev": _uuid.uuid4().hex, "id": chat_id}
    if expect is not _UNCHECKED:
        params["old"] = expect
    async with get_async_db_context() as session:
        dialect = session.get_bind().dialect.name
        # Set only our key and its revision, in place, so this never overwrites what
        # Open-WebUI keeps in meta (tags and the like), and leave updated_at alone so a
        # write does not reorder the chat list. The revision check makes the write a
        # compare-and-swap, which holds across processes.
        if dialect == "sqlite":
            sql = (
                f"UPDATE {table} SET meta = json_set(COALESCE(meta, '{{}}'), "
                f"'$.{key}', json(:v), '$.{_REVISIONS}.{key}', :rev) WHERE id = :id"
            )
            if expect is not _UNCHECKED:
                sql += f" AND json_extract(meta, '$.{_REVISIONS}.{key}') IS :old"
            result = await session.execute(text(sql), params)
        elif dialect == "postgresql":
            meta = "COALESCE(CAST(meta AS jsonb), CAST('{}' AS jsonb))"
            sql = (
                f"UPDATE {table} SET meta = CAST({meta} || jsonb_build_object("
                f"'{key}', CAST(:v AS jsonb), "
                f"'{_REVISIONS}', COALESCE({meta} -> '{_REVISIONS}', CAST('{{}}' AS jsonb)) "
                f"|| jsonb_build_object('{key}', CAST(:rev AS text))) AS json) WHERE id = :id"
            )
            if expect is not _UNCHECKED:
                sql += f" AND ({meta} -> '{_REVISIONS}' ->> '{key}') IS NOT DISTINCT FROM CAST(:old AS text)"
            result = await session.execute(text(sql), params)
        else:  # no JSON functions we know: read, then write (not atomic)
            row = (await session.execute(select(Chat.meta).filter_by(id=chat_id))).one_or_none()
            if row is None:
                return False
            meta = _meta_dict(row[0])
            revisions = _meta_dict(meta.get(_REVISIONS))
            if expect is not _UNCHECKED and revisions.get(key) != expect:
                return False
            meta = {**meta, key: value, _REVISIONS: {**revisions, key: params["rev"]}}
            result = await session.execute(update(Chat).filter_by(id=chat_id).values(meta=meta))
        await session.commit()
    return result.rowcount > 0


async def plugin_chat_read(chat_id: str, key: str):
    """The value saved under `key` for the chat, or None. Raises ChatNotSaved if
    the chat has no row."""
    key = _chat_key(key)
    if plugin_chat_is_temp(chat_id):
        return _chat_state().temp.get((key, chat_id))
    return (await _db_read(chat_id, key))[0]


async def plugin_chat_write(chat_id: str, value, key: str) -> None:
    """Save a JSON-serialisable value under `key`. Raises ChatNotSaved if the chat
    has no row."""
    key = _chat_key(key)
    if plugin_chat_is_temp(chat_id):
        _chat_state().temp[(key, chat_id)] = value
        return
    if not await _db_set(chat_id, key, value):
        raise ChatNotSaved(chat_id)


async def plugin_chat_update(chat_id: str, change, key: str, default=None):
    """Read-modify-write that does not lose concurrent changes, also from other
    processes. `change(current, is_new)` gets the saved value, or `default` when
    nothing is saved, and returns the new value, or None to keep things as they
    are. If another write lands first, `change` runs again on the new value, so it
    must have no other effects. Returns the value now in effect. Raises
    ChatDataConflict after _TRIES lost races."""
    key = _chat_key(key)
    temp = plugin_chat_is_temp(chat_id)
    locks = _chat_state().locks
    lock = locks.get((key, chat_id))
    if lock is None:
        lock = locks[(key, chat_id)] = _asyncio.Lock()
    # The lock saves pointless retries within this process; the revision check
    # covers the others.
    async with lock:
        for attempt in range(_TRIES):
            if temp:
                saved, rev = _chat_state().temp.get((key, chat_id)), None
            else:
                saved, rev = await _db_read(chat_id, key)
            current = default if saved is None else saved
            new = change(current, saved is None)
            if _inspect.isawaitable(new):
                new = await new
            if new is None:
                return current
            if temp:
                _chat_state().temp[(key, chat_id)] = new
                return new
            if await _db_set(chat_id, key, new, expect=rev):
                return new
            if attempt < _TRIES - 1:
                await _asyncio.sleep(_random.uniform(0, min(0.1, 0.005 * 2**attempt)))
    raise ChatDataConflict(chat_id)


# end plugin chat data library
