"""The files library: a file on the container's disk, read at run time by a sync or a job."""

from __future__ import annotations

import asyncio
import types

import pytest
from conftest import write_tree

from owpp.bundle import bundle_function
from owpp.lib import PluginScheduledSync, plugin_load_file


def load(path, *default):
    return asyncio.run(plugin_load_file(path, *default))


@pytest.mark.parametrize(
    ("name", "text", "expected"),
    [
        ("a.json", '{"servers": ["x"]}', {"servers": ["x"]}),
        ("a.json", '\ufeff{"bom": true}', {"bom": True}),
        ("a.yaml", "servers: [x]\n", {"servers": ["x"]}),
        ("a.YML", "- 1\n- 2\n", [1, 2]),
        ("a.txt", "héllo: [\n", "héllo: [\n"),
        ("token", "abc\n", "abc\n"),
    ],
)
def test_the_extension_chooses_how_a_file_is_read(tmp_path, name, text, expected):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    assert load(path) == expected
    assert load(str(path)) == expected


def test_each_call_reads_the_file_again(tmp_path):
    path = tmp_path / "a.json"
    path.write_text("1")
    assert load(path) == 1
    path.write_text("2")
    assert load(path) == 2


def test_a_missing_file_raises_unless_there_is_a_default(tmp_path):
    with pytest.raises(FileNotFoundError):
        load(tmp_path / "no.json")
    assert load(tmp_path / "no.json", None) is None
    assert load(tmp_path / "no.json", {}) == {}


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("a.json", b""),
        ("a.json", b'{"half": '),
        ("a.yaml", b""),
        ("a.yaml", b"# only a comment\n"),
        ("a.yaml", b"a: [1\n"),
        ("a.txt", b"\xff\xfe\x00"),
    ],
)
def test_a_file_that_is_not_valid_raises_even_with_a_default(tmp_path, name, data):
    """A sync must not take a file that is half written for one that lists nothing."""
    (tmp_path / name).write_bytes(data)
    with pytest.raises(ValueError, match=name):
        load(tmp_path / name, {})


def test_a_folder_raises_even_with_a_default(tmp_path):
    """Docker makes a folder at a mount whose source file does not exist."""
    (tmp_path / "a.json").mkdir()
    with pytest.raises(OSError):
        load(tmp_path / "a.json", {})


def test_an_error_does_not_quote_the_file(tmp_path):
    (tmp_path / "a.yaml").write_text("ok: 1\nkey: hunter2: oops\n")
    with pytest.raises(ValueError, match="line 2") as error:
        load(tmp_path / "a.yaml")
    assert "hunter2" not in str(error.value)


def test_a_bundled_function_reads_a_file(tmp_path):
    folder = write_tree(
        tmp_path / "demo",
        {
            "plugin.yaml": 'protocol: "0.10"\nfunction: {title: Demo}\ninclude: [files]\n',
            "function.py": "from owpp.lib import plugin_load_file\n\n\n"
            "class Event:\n"
            "    async def event(self, path):\n"
            "        return await plugin_load_file(path)\n",
        },
    )
    code = bundle_function(folder)
    assert "from owpp" not in code
    module = types.ModuleType("function_demo")
    exec(compile(code, "demo.py", "exec"), module.__dict__)
    (tmp_path / "servers.json").write_text('{"a": 1}')
    assert asyncio.run(module.Event().event(tmp_path / "servers.json")) == {"a": 1}


def test_a_sync_whose_first_run_fails_still_repeats(tmp_path, monkeypatch):
    """The file is not there at startup, so the first sync raises (and the events library logs
    it). The repeating job starts all the same, and a later run reads the file."""
    from owpp.runtime.lib import plugin_jobs

    jobs = []
    monkeypatch.setattr(
        plugin_jobs, "plugin_every", lambda name, seconds, job, **_: jobs.append(job)
    )
    path, seen = tmp_path / "servers.yaml", []

    class Event(PluginScheduledSync):
        def __init__(self):
            self.valves = self.Valves()

        async def sync(self):
            seen.append(await plugin_load_file(path))

    async def run():
        with pytest.raises(FileNotFoundError):
            await Event()._sync_on_lifecycle()
        path.write_text("servers: [x]\n")
        await jobs[0]()

    asyncio.run(run())
    assert seen == [{"servers": ["x"]}]


def test_a_sync_that_is_cancelled_starts_no_repeating_job(monkeypatch):
    """Open-WebUI shutting down cancels a running sync: nothing may start after that."""
    from owpp.runtime.lib import plugin_jobs

    jobs = []
    monkeypatch.setattr(plugin_jobs, "plugin_every", lambda *args, **_: jobs.append(args))

    class Event(PluginScheduledSync):
        def __init__(self):
            self.valves = self.Valves()

        async def sync(self):
            await asyncio.sleep(60)

    async def run():
        task = asyncio.create_task(Event()._sync_on_lifecycle())
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(run())
    assert jobs == []
