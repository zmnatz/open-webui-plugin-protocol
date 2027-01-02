"""The chat_data library: values kept for a chat, in memory for a temporary chat and in its meta
in the database, where several processes can write at the same time."""

from __future__ import annotations

import asyncio
import sys
import types

import pytest
from conftest import library


@pytest.fixture
def lib():
    yield library("plugin_chat_data")
    sys.modules.pop("_plugin_chat_data", None)


def test_a_temporary_chat_keeps_values_in_memory_per_key(lib):
    async def run():
        assert await lib.plugin_chat_read("local:1", "a") is None
        await lib.plugin_chat_write("local:1", {"n": 1}, "a")
        await lib.plugin_chat_write("local:1", {"n": 2}, "b")
        assert await lib.plugin_chat_read("local:1", "a") == {"n": 1}
        assert await lib.plugin_chat_read("local:1", "b") == {"n": 2}
        assert await lib.plugin_chat_read("local:2", "a") is None

    asyncio.run(run())


def test_two_copies_of_the_library_share_one_store(lib):
    other = library("plugin_chat_data", module="tool_demo_" + "0" * 32)  # e.g. the tool's bundle
    asyncio.run(lib.plugin_chat_write("local:1", [1], "k"))
    assert asyncio.run(other.plugin_chat_read("local:1", "k")) == [1]


def test_update_is_serialised_and_none_keeps_the_value(lib):
    async def run():
        def bump(current, is_new):
            return {"n": (current or {"n": 0})["n"] + 1}

        async def slow(current, is_new):
            await asyncio.sleep(0.01)
            return bump(current, is_new)

        await asyncio.gather(*[lib.plugin_chat_update("local:1", slow, "k") for _ in range(5)])
        assert await lib.plugin_chat_read("local:1", "k") == {"n": 5}
        assert await lib.plugin_chat_update("local:1", lambda c, n: None, "k") == {"n": 5}
        assert await lib.plugin_chat_update(
            "local:9", lambda c, n: None, "k", default={"d": 1}
        ) == {"d": 1}
        seen = []
        await lib.plugin_chat_update(
            "local:9", lambda c, n: seen.append((c, n)), "k", default={"d": 1}
        )
        assert seen == [({"d": 1}, True)]

    asyncio.run(run())


def test_keys_must_be_plain_identifiers(lib):
    asyncio.run(lib.plugin_chat_read("local:1", "ok_1"))
    for bad in ("", "a-b", "a'b", "a.b", "1a", None, "x" * 65):
        with pytest.raises(ValueError, match="plain identifier"):
            asyncio.run(lib.plugin_chat_read("local:1", bad))


@pytest.fixture
def database(stand_ins):
    """Put a database in place that answers each statement with the next of `rows`. Returns the
    list of the statements that ran."""

    def make(dialect, rows, rowcount=1):
        executed = []

        class Result:
            def __init__(self, row=None):
                self.row, self.rowcount = row, rowcount

            def one_or_none(self):
                return self.row

        class Session:
            def get_bind(self):
                return types.SimpleNamespace(dialect=types.SimpleNamespace(name=dialect))

            async def execute(self, statement, params=None):
                executed.append((str(statement), params))
                return Result(rows.pop(0) if rows else None)

            async def commit(self):
                executed.append(("commit", None))

        class Ctx:
            async def __aenter__(self):
                return Session()

            async def __aexit__(self, *a):
                return False

        class Select:
            def filter_by(self, **kw):
                return "SELECT"

        chat = types.SimpleNamespace(__tablename__="chat", meta="meta_col")
        stand_ins(
            {
                "open_webui.internal.db": {"get_async_db_context": lambda: Ctx()},
                "open_webui.models.chats": {"Chat": chat},
                "sqlalchemy": {
                    "select": lambda *a: Select(),
                    "text": lambda s: s,
                    "update": lambda *a: Select(),
                },
            }
        )
        return executed

    return make


def test_read_returns_the_key_from_meta_and_raises_when_the_chat_is_missing(lib, database):
    database("sqlite", [({"k": {"v": 1}, "other": 2},), ('{"k": 3}',), None])
    assert asyncio.run(lib.plugin_chat_read("c1", "k")) == {"v": 1}
    assert asyncio.run(lib.plugin_chat_read("c1", "k")) == 3  # meta stored as a string
    with pytest.raises(lib.ChatNotSaved):
        asyncio.run(lib.plugin_chat_read("c1", "k"))


def test_write_sets_only_its_key_per_dialect_and_reports_a_missing_chat(lib, database):
    ran = database("sqlite", [])
    asyncio.run(lib.plugin_chat_write("c1", {"v": 1}, "k"))
    sql, params = ran[0]
    assert "json_set(COALESCE(meta, '{}'), '$.k', json(:v)" in sql
    assert (params["v"], params["id"]) == ('{"v": 1}', "c1")
    assert "updated_at" not in sql
    ran = database("postgresql", [])
    asyncio.run(lib.plugin_chat_write("c1", {"v": 1}, "k"))
    assert "jsonb_build_object('k'" in ran[0][0]
    database("sqlite", [], rowcount=0)
    with pytest.raises(lib.ChatNotSaved):
        asyncio.run(lib.plugin_chat_write("c1", {"v": 1}, "k"))


@pytest.fixture
def on_sqlite(stand_ins, tmp_path):
    """Runs `test()` on a real SQLite database with these `chats` ({id: meta}), in a chat table
    shaped like Open-WebUI's. A write that does not take the library's lock stands for a write
    from another process (another uvicorn worker or replica)."""
    path = tmp_path / "webui.db"

    def run(test, chats):
        from sqlalchemy import JSON, Column, String
        from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
        from sqlalchemy.orm import declarative_base

        Base = declarative_base()

        class Chat(Base):
            __tablename__ = "chat"
            id = Column(String, primary_key=True)
            meta = Column(JSON, server_default="{}")

        async def go():
            engine = create_async_engine(f"sqlite+aiosqlite:///{path}")
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with AsyncSession(engine) as session:
                session.add_all(Chat(id=i, meta=m) for i, m in chats.items())
                await session.commit()

            stand_ins(
                {
                    "open_webui.internal.db": {
                        "get_async_db_context": lambda: AsyncSession(engine)
                    },
                    "open_webui.models.chats": {"Chat": Chat},
                }
            )
            try:
                return await test()
            finally:
                await engine.dispose()

        return asyncio.run(go())

    return run


def test_an_update_retries_when_another_process_writes_during_its_change(lib, on_sqlite):
    other_wrote = []

    async def add(current, is_new):
        if not other_wrote:  # another process saves while this change runs
            other_wrote.append(True)
            await lib.plugin_chat_write("c1", {"items": [*current["items"], "theirs"]}, "k")
        return {"items": [*current["items"], "mine"]}

    async def test():
        await lib.plugin_chat_write("c1", {"items": []}, "k")
        result = await lib.plugin_chat_update("c1", add, "k")
        return result, await lib.plugin_chat_read("c1", "k")

    result, saved = on_sqlite(test, {"c1": {"tags": ["x"]}})
    assert result == {"items": ["theirs", "mine"]}
    assert saved == {"items": ["theirs", "mine"]}


def test_an_update_that_loses_every_race_raises_after_ten_tries(lib, on_sqlite):
    runs = []

    async def always_beaten(current, is_new):
        runs.append(current)
        await lib.plugin_chat_write("c1", len(runs), "k")  # another process, each time
        return "mine"

    async def test():
        with pytest.raises(lib.ChatDataConflict):
            await lib.plugin_chat_update("c1", always_beaten, "k")
        return await lib.plugin_chat_read("c1", "k")

    assert on_sqlite(test, {"c1": {}}) == 10
    assert len(runs) == 10


def test_the_revision_leaves_the_value_and_open_webuis_meta_as_they_were(lib, on_sqlite):
    async def test():
        await lib.plugin_chat_update("c1", lambda c, n: {"n": 1}, "k")
        with pytest.raises(ValueError):  # the revisions' own key
            await lib.plugin_chat_write("c1", 1, "owpp_rev")
        return await lib.plugin_chat_read("c1", "k"), await lib.plugin_chat_read("c1", "tags")

    assert on_sqlite(test, {"c1": {"tags": ["x"]}}) == ({"n": 1}, ["x"])
