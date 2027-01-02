"""The runtime in each bundle (src/owpp/runtime/plugin_runtime.py), with Open-WebUI stubbed out:
what it installs, updates and removes with its function."""

import asyncio
import hashlib
import json
import pathlib
import sys
import types

import pytest

from owpp.embedding import embed_runtime

RUNTIME = (
    pathlib.Path(__file__).resolve().parent.parent
    / "src"
    / "owpp"
    / "runtime"
    / "plugin_runtime.py"
)
DATA = {
    "tools": [
        {
            "id": "demo_tool",
            "name": "Demo",
            "access": "public",
            "self": False,
            "content": "class Tools: pass\n",
            "valves": {"level": "strict"},
        },
        {
            "id": "self_tool",
            "name": "Self",
            "access": "private",
            "self": True,
            "content": None,
            "valves": {},
        },
    ],
    "skills": [
        {
            "id": "visualize",
            "name": "visualize",
            "description": "d",
            "access": "public",
            "files": [
                {"path": "references/a.md", "content": "ref\n"},
                {"path": "SKILL.md", "content": "# Body\n"},
            ],
        },
    ],
}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)

    def model_dump(self):
        return dict(self.__dict__)


class Fake:
    """In-memory stand-ins for the Open-WebUI modules the runtime imports."""

    def __init__(self, stand_ins, rewrite="replace_imports"):
        self.function = Obj(
            id="demo", user_id="u1", is_active=True, content="# the function file\n"
        )
        self.tools, self.skills, self.sinks = {}, {}, []
        self.commits = []  # the commit_message of each tool update, as Open-WebUI's history keeps it
        self.function_valves, self.tool_valves = {}, {}
        self.tool_module = types.SimpleNamespace()
        self.sandbox = None  # the engine of Open-WebUI's tool sandbox, None while it is off
        fake = self

        class Functions:
            @staticmethod
            async def get_function_by_id(i):
                return fake.function if fake.function and fake.function.id == i else None

            @staticmethod
            async def get_function_valves_by_id(i):
                return fake.function_valves

        class ToolMeta(Obj):
            pass

        class ToolForm(Obj):
            pass

        class Tools:
            @staticmethod
            async def get_tool_by_id(i):
                return fake.tools.get(i)

            @staticmethod
            async def insert_new_tool(user_id, form, specs, module=None):
                fake.tools[form.id] = Obj(
                    id=form.id, content=form.content, meta=form.meta, grants=form.access_grants
                )

            @staticmethod
            async def update_tool_by_id(i, updated, user_id=None, module=None):
                t = fake.tools[i]
                t.content = updated.get("content", t.content)
                t.meta = Obj(**updated["meta"])
                fake.commits.append(updated.get("commit_message"))

            @staticmethod
            async def get_tool_valves_by_id(i):
                return fake.tool_valves.get(i)

            @staticmethod
            async def update_tool_valves_by_id(i, valves):
                fake.tool_valves[i] = dict(valves)

            @staticmethod
            async def delete_tool_by_id(i):
                fake.tools.pop(i, None)

        class SkillMeta(Obj):
            pass

        class SkillForm(Obj):
            pass

        class Skills:
            @staticmethod
            async def get_skill_by_id(i):
                return fake.skills.get(i)

            @staticmethod
            async def insert_new_skill(user_id, form):
                fake.skills[form.id] = Obj(
                    **form.__dict__, data={"files": [dict(f) for f in form.files]}, version_id="v1"
                )

            @staticmethod
            async def update_skill_by_id(i, updated, user_id=None):
                assert updated["expected_version_id"] == fake.skills[i].version_id
                skill = fake.skills[i]
                skill.name, skill.description = updated["name"], updated["description"]
                skill.data = {"files": updated["files"]}
                skill.version_id += "+"
                skill.meta = Obj(**updated["meta"])

            @staticmethod
            async def delete_skill_by_id(i):
                return fake.skills.pop(i, None) is not None

        async def get_tool_sandbox_engine():
            return fake.sandbox

        async def load_tool_module_by_id(i, content=None):
            return fake.tool_module, {"description": "from header"}, None

        stand_ins(
            {
                "open_webui.models.functions": {"Functions": Functions},
                "open_webui.models.tools": {
                    "Tools": Tools,
                    "ToolForm": ToolForm,
                    "ToolMeta": ToolMeta,
                },
                "open_webui.models.skills": {
                    "Skills": Skills,
                    "SkillForm": SkillForm,
                    "SkillMeta": SkillMeta,
                },
                "open_webui.utils.plugin": {
                    "load_tool_module_by_id": load_tool_module_by_id,
                    "get_tool_sandbox_engine": get_tool_sandbox_engine,
                    rewrite: lambda c: c,
                },
                "open_webui.utils.tools": {"get_tool_specs": lambda m: []},
                "open_webui.events": {"EVENT_SINKS": self.sinks},
            }
        )
        self.rt = load_runtime()

    def sync(self):
        asyncio.run(self.rt._plugin_sync("demo"))

    def with_stub(self):
        """A runtime whose tool has a stub beside its real code (`sandbox: auto`)."""
        tool = {**DATA["tools"][0], "content": "# the real tool\n", "stub": "# the stub\n"}
        self.rt = load_runtime(data={"tools": [tool], "skills": []})


def load_runtime(module_name="function_demo_0123456789abcdef0123456789abcdef", data=None):
    source = embed_runtime("", data or DATA)
    module = types.ModuleType(module_name)
    sys.modules[module.__name__] = module
    exec(compile(source, str(RUNTIME), "exec"), module.__dict__)
    return module


@pytest.fixture(autouse=True)
def _forget_runtimes():
    """The runtime keeps its state in sys.modules, so that it survives a reload."""
    yield
    ours = ("_plugin_runtime_", "function_demo_", "tool_demo_tool_")
    for name in [name for name in sys.modules if name.startswith(ours)]:
        del sys.modules[name]


@pytest.fixture
def fake(stand_ins):
    return Fake(stand_ins)


def test_enabled_function_installs_tools_and_skills(fake):
    fake.sync()
    tools, skills = fake.tools, fake.skills
    assert set(tools) == {"demo_tool", "self_tool"}
    assert tools["demo_tool"].content == "class Tools: pass\n"
    assert tools["self_tool"].content == "# the function file\n"  # from: function
    assert tools["demo_tool"].meta.manifest["parent_function_id"] == "demo"
    assert len(tools["demo_tool"].grants) == 1  # public
    assert tools["self_tool"].grants == []  # private
    assert skills["visualize"].meta.tags == ["plugin:demo"]
    # every file of the skill folder, sorted by path, SKILL.md included
    assert [f["path"] for f in skills["visualize"].data["files"]] == ["SKILL.md", "references/a.md"]


def test_a_sync_works_where_open_webui_renamed_replace_imports_to_upgrade_source(stand_ins):
    """Open-WebUI dev renamed `utils.plugin.replace_imports` to `upgrade_source`: the sync
    still installs the tools and skills."""
    fake = Fake(stand_ins, rewrite="upgrade_source")
    fake.sync()
    assert set(fake.tools) == {"demo_tool", "self_tool"}
    assert set(fake.skills) == {"visualize"}


def test_extra_grants_name_groups_and_list_the_admins_without_removing_any(fake, stand_ins):
    grants = []

    class AccessGrants:
        @staticmethod
        async def grant_access(kind, rid, ptype, pid, perm):
            if (kind, rid, ptype, pid, perm) not in grants:
                grants.append((kind, rid, ptype, pid, perm))

    class Groups:
        @staticmethod
        async def get_group_by_name(name):
            return Obj(id="g-" + name) if name == "ops" else None

    class Users:
        @staticmethod
        async def get_users(filter=None):
            return {"users": [Obj(id="a1", role="admin"), Obj(id="m1", role="user")]}

    stand_ins(
        {
            "open_webui.models.access_grants": {"AccessGrants": AccessGrants},
            "open_webui.models.groups": {"Groups": Groups},
            "open_webui.models.users": {"Users": Users},
        }
    )
    fake.function_valves = {"ACCESS_GROUPS": "ops, nope", "SHARE_WITH_ADMINS": True}
    fake.sync()
    fake.sync()  # idempotent
    assert ("tool", "demo_tool", "group", "g-ops", "read") in grants
    assert ("tool", "demo_tool", "user", "a1", "read") not in grants  # public already
    assert ("tool", "self_tool", "user", "a1", "read") in grants  # private: admin listed
    assert ("tool", "self_tool", "user", "m1", "read") not in grants
    assert not [g for g in grants if g[3] == "g-nope"]


def test_a_second_sync_changes_nothing_and_an_update_is_applied(fake):
    fake.sync()
    before = dict(fake.tools)
    fake.sync()
    assert fake.tools == before
    fake.function.content = "# edited function file\n"
    fake.sync()
    assert fake.tools["self_tool"].content == "# edited function file\n"


def test_disabling_or_deleting_the_function_removes_what_it_installed(fake):
    fake.sync()
    fake.function.is_active = False
    fake.sync()
    assert (fake.tools, fake.skills) == ({}, {})
    fake.function.is_active = True
    fake.sync()
    assert len(fake.tools) == 2
    fake.function = None
    fake.sync()
    assert (fake.tools, fake.skills) == ({}, {})


def test_things_that_are_not_this_plugins_are_left_alone(fake):
    fake.tools["demo_tool"] = Obj(id="demo_tool", content="hand made", meta=Obj(manifest={}))
    fake.skills["visualize"] = Obj(
        id="visualize", name="x", description="", data={"files": []}, meta=Obj(tags=[])
    )
    fake.sync()
    assert fake.tools["demo_tool"].content == "hand made"
    assert fake.skills["visualize"].data == {"files": []}
    fake.function.is_active = False
    fake.sync()
    assert "demo_tool" in fake.tools
    assert "visualize" in fake.skills


def test_a_changed_skill_file_is_updated_and_an_unchanged_one_is_not(fake):
    fake.sync()
    assert fake.skills["visualize"].version_id == "v1"
    fake.sync()
    assert fake.skills["visualize"].version_id == "v1"
    fake.rt._PLUGIN["skills"][0]["files"][0]["content"] = "ref changed\n"
    fake.sync()
    skill = fake.skills["visualize"]
    assert skill.version_id == "v1+"
    assert skill.data["files"][1]["content"] == "ref changed\n"


def test_event_sink_syncs_only_for_its_own_function_and_events(fake):
    async def run():
        sink = fake.rt._PluginSink()
        sink.function_id = "demo"
        await sink.handle_event(None, {"event": "function.enabled", "subject": {"id": "other"}})
        assert fake.tools == {}
        await sink.handle_event(None, {"event": "chat.created", "subject": {"id": "demo"}})
        assert fake.tools == {}
        await sink.handle_event(None, {"event": "function.enabled", "subject": {"id": "demo"}})
        assert len(fake.tools) == 2

    asyncio.run(run())


def test_saving_the_valves_resyncs_but_a_users_own_valves_do_not(fake):
    async def run():
        sink = fake.rt._PluginSink()
        sink.function_id = "demo"
        user_scope = {
            "event": "function.valves_updated",
            "subject": {"id": "demo"},
            "data": {"scope": "user"},
        }
        await sink.handle_event(None, user_scope)
        assert fake.tools == {}
        admin = {"event": "function.valves_updated", "subject": {"id": "demo"}, "data": {}}
        await sink.handle_event(None, admin)
        assert len(fake.tools) == 2

    asyncio.run(run())


def test_starting_inside_a_loop_registers_one_sink_and_syncs(fake):
    async def run():
        fake.rt._plugin_start()
        fake.rt._plugin_start()
        await asyncio.sleep(0.05)

    asyncio.run(run())
    assert len(fake.sinks) == 1
    assert len(fake.tools) == 2


def test_install_toggles_remove_only_their_half(fake):
    fake.sync()
    fake.function_valves = {"INSTALL_SKILLS": False}
    fake.sync()
    assert set(fake.tools) == {"demo_tool", "self_tool"}
    assert fake.skills == {}
    fake.function_valves = {"INSTALL_TOOLS": False, "INSTALL_SKILLS": True}
    fake.sync()
    assert fake.tools == {}
    assert set(fake.skills) == {"visualize"}
    fake.function_valves = {}
    fake.sync()
    assert (len(fake.tools), len(fake.skills)) == (2, 1)


def test_declared_tool_valves_are_applied_and_other_valves_kept(fake):
    fake.tool_valves["demo_tool"] = {"chime": True}
    fake.sync()
    assert fake.tool_valves["demo_tool"] == {"chime": True, "level": "strict"}
    assert "self_tool" not in fake.tool_valves


def test_tool_valves_json_overrides_the_manifest_and_bad_json_is_ignored(fake):
    fake.function_valves = {"TOOL_VALVES": json.dumps({"demo_tool": {"level": "loose", "x": 1}})}
    fake.sync()
    assert fake.tool_valves["demo_tool"] == {"level": "loose", "x": 1}
    fake.tool_valves.clear()
    fake.function_valves = {"TOOL_VALVES": "{not json"}
    fake.sync()
    assert fake.tool_valves["demo_tool"] == {"level": "strict"}


def test_valves_the_tool_would_reject_are_not_applied(fake):
    class Valves:
        def __init__(self, **kw):
            if kw.get("level") == "strict":
                raise ValueError("bad level")

    fake.tool_module = types.SimpleNamespace(Valves=Valves)
    fake.sync()
    assert "demo_tool" not in fake.tool_valves
    assert "demo_tool" in fake.tools  # still installed


def test_a_tool_that_loads_after_its_function_was_disabled_removes_the_plugin(fake):
    fake.sync()
    fake.function.is_active = False  # disabled while Open-WebUI was down
    ids = {"tools": [{"id": "demo_tool"}, {"id": "self_tool"}], "skills": [{"id": "visualize"}]}
    tool_rt = load_runtime("tool_demo_tool_0123456789abcdef0123456789abcdef", ids)
    asyncio.run(tool_rt._plugin_check_parent())
    assert (fake.tools, fake.skills) == ({}, {})


def test_a_tool_whose_function_is_enabled_stays(fake):
    fake.sync()
    ids = {"tools": [{"id": "demo_tool"}], "skills": []}
    tool_rt = load_runtime("tool_demo_tool_0123456789abcdef0123456789abcdef", ids)
    asyncio.run(tool_rt._plugin_check_parent())
    assert "demo_tool" in fake.tools


def test_an_installed_tool_records_the_hash_of_what_owpp_wrote(fake):
    """The manifest of each tool that the function installs has the SHA-256 of its code, so
    a later sync, and `owpp deploy`, can tell an edit made in Open-WebUI."""
    fake.sync()
    manifest = fake.tools["demo_tool"].meta.manifest
    assert manifest["owpp_content_sha256"] == sha256(b"class Tools: pass\n")


def test_a_tool_changed_in_open_webui_is_replaced_with_a_warning(fake, caplog):
    """An edit made in Open-WebUI (by hand, or by the assistant with `manage_tool`) keeps the
    tool's meta. The next sync replaces it with the plugin's code, logs a warning that names
    the tool and its history, and gives the update a commit message."""
    fake.sync()
    tool = fake.tools["demo_tool"]
    tool.content = "class Tools: pass  # edited in a chat\n"
    fake.sync()
    assert tool.content == "class Tools: pass\n"
    assert "'demo_tool' was changed in Open-WebUI" in caplog.text
    assert "history" in caplog.text
    assert fake.commits[-1] == "owpp: installed by the function demo"


def test_a_tool_changed_by_owpp_itself_gives_no_warning(fake, caplog):
    """A new version of the plugin's tool is not an edit: no warning."""
    fake.sync()
    fake.rt = load_runtime(
        data={**DATA, "tools": [{**DATA["tools"][0], "content": "class Tools: x = 2\n"}]}
    )
    fake.sync()
    assert not caplog.records
    assert fake.tools["demo_tool"].content == "class Tools: x = 2\n"


def test_a_tool_from_an_older_owpp_gets_its_hash_without_a_new_version(fake):
    """A tool that an older owpp installed has no hash. The sync records it, and keeps the
    code."""
    fake.sync()
    tool = fake.tools["demo_tool"]
    del tool.meta.manifest["owpp_content_sha256"]
    fake.sync()
    assert tool.content == "class Tools: pass\n"
    assert tool.meta.manifest["owpp_content_sha256"] == sha256(b"class Tools: pass\n")


def test_the_tool_follows_the_setting_at_the_next_sync(fake):
    """An admin turns the sandbox on, then off again: each sync installs the form that fits."""
    fake.with_stub()
    fake.sync()
    assert fake.tools["demo_tool"].content == "# the real tool\n"
    fake.sandbox = "monty"
    fake.sync()
    assert fake.tools["demo_tool"].content == "# the stub\n"
    fake.sandbox = None
    fake.sync()
    assert fake.tools["demo_tool"].content == "# the real tool\n"


def test_a_tool_without_a_stub_ignores_the_setting(fake):
    """`sandbox: true` has the stub as its content, so the setting changes nothing for it."""
    fake.sandbox = "monty"
    fake.sync()
    assert fake.tools["demo_tool"].content == "class Tools: pass\n"


def test_an_open_webui_without_the_tool_sandbox_gets_the_real_tool(fake):
    fake.with_stub()
    del sys.modules["open_webui.utils.plugin"].get_tool_sandbox_engine
    fake.sync()
    assert fake.tools["demo_tool"].content == "# the real tool\n"
