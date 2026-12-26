"""A plugin's use of Open-WebUI's code (owpp.open_webui_code): what `owpp check` finds missing
against an index, and what `owpp migrate` renames."""

from __future__ import annotations

import ast

import pytest

from owpp.open_webui_code import (
    Missing,
    builtin_tool_names,
    local_token_notes,
    missing,
    rename_open_webui,
    stale_strings,
)
from owpp.open_webui_index import Index

# A small Open-WebUI: unit tests never depend on what the pin defines.
INDEX = Index(
    {
        "open_webui": {"names": ["main"]},
        "open_webui.config": {"names": ["WEBUI_NAME", "SYSTEM_MODEL", "BROWSER_SESSION_MAX_AGE"]},
        "open_webui.utils.auth": {"names": ["revoke_session", "get_token_user"]},
        "open_webui.socket.main": {"names": ["refresh_access"]},
        "open_webui.env": {"names": ["ENABLE_JITER"]},
        "open_webui.runs": {"names": ["stop_run"]},
        "open_webui.routers": {"names": []},
        "open_webui.routers.tasks": {"names": ["get_tasks"]},
        "open_webui.routers.system_model": {"names": ["generate_title"]},
        "open_webui.models": {"names": []},
        "open_webui.models.notes": {"names": ["Notes"]},
        "open_webui.models.folders": {"names": ["FolderNameIdResponse"]},
        "open_webui.models.chats": {
            "names": ["ChatModel", "ChatTable", "Chats"],
            "objects": {
                "Chats": ["get_chat_by_id", "get_chat_todos_by_id"],
                "ChatTable": ["get_chat_by_id", "get_chat_todos_by_id"],
            },
        },
    },
    "0.14.3",
)


def found(code: str) -> list[str]:
    return [str(m) for m in missing(code, INDEX)]


class TestMissing:
    def test_code_that_uses_only_what_is_there_has_nothing_missing(self):
        code = (
            "import open_webui.config\n"
            "from open_webui.models.chats import Chats, ChatModel\n"
            "x = open_webui.config.WEBUI_NAME\n"
            "async def f():\n    return await Chats.get_chat_by_id('1'), ChatModel.anything\n"
        )
        assert found(code) == []

    def test_a_module_that_is_not_there(self):
        assert missing("import open_webui.nope.deep\n", INDEX) == [Missing("open_webui.nope")]
        assert missing("from open_webui.nope import x\n", INDEX) == [Missing("open_webui.nope")]

    def test_a_name_that_is_not_there_says_where_it_is_now(self):
        (line,) = found("from open_webui.routers.tasks import generate_title\n")
        assert line == (
            "`open_webui.routers.tasks.generate_title` is not in Open-WebUI 0.14.3: it is "
            "`open_webui.routers.system_model.generate_title` now: run `owpp migrate`"
        )

    def test_a_name_never_there_has_no_hint(self):
        assert found("from open_webui.config import NOPE\n") == [
            "`open_webui.config.NOPE` is not in Open-WebUI 0.14.3"
        ]

    def test_a_renamed_module_reports_each_name_with_its_keywords(self):
        assert found("from open_webui.tasks import stop_task\n") == [
            "`open_webui.tasks.stop_task` is not in Open-WebUI 0.14.3: it is "
            "`open_webui.runs.stop_run` now (task_id= -> run_id=): run `owpp migrate`"
        ]

    def test_a_name_with_no_one_to_one_replacement_says_what_to_do_by_hand(self):
        (line,) = found("from open_webui.tasks import append_response_stream\n")
        assert "by hand: it takes a list of `events`" in line

    def test_an_attribute_of_a_module_import(self):
        assert found("import open_webui.config\nx = open_webui.config.TASK_MODEL\n") == [
            "`open_webui.config.TASK_MODEL` is not in Open-WebUI 0.14.3: it is "
            "`open_webui.config.SYSTEM_MODEL` now: run `owpp migrate`"
        ]
        assert found("import open_webui.config as c\nx = c.TASK_MODEL\n") == found(
            "import open_webui.config\nx = open_webui.config.TASK_MODEL\n"
        )

    def test_a_method_of_a_table(self):
        code = "from open_webui.models.chats import Chats\nChats.get_chat_tasks_by_id('1')\n"
        assert found(code) == [
            "`Chats.get_chat_tasks_by_id` (`open_webui.models.chats`) is not in Open-WebUI "
            "0.14.3: it is `Chats.get_chat_todos_by_id` now: run `owpp migrate`"
        ]

    def test_a_name_open_webui_0_14_1_renamed(self):
        assert found("from open_webui.env import ENABLE_ORJSON\n") == [
            "`open_webui.env.ENABLE_ORJSON` is not in Open-WebUI 0.14.3: it is "
            "`open_webui.env.ENABLE_JITER` now: run `owpp migrate`"
        ]

    def test_a_name_open_webui_0_14_1_replaced_says_what_to_do_by_hand(self):
        (pin,) = found("from open_webui.models.notes import PinnedNote\n")
        assert "use `open_webui.models.pins.ResourcePin`, by hand" in pin
        (folder,) = found("from open_webui.models.folders import SharedFolderResponse\n")
        assert "by hand" in folder and "`write_access`" in folder

    def test_a_name_open_webui_0_14_2_renamed(self):
        assert found("from open_webui.config import JWT_EXPIRES_IN\n") == [
            "`open_webui.config.JWT_EXPIRES_IN` is not in Open-WebUI 0.14.3: it is "
            "`open_webui.config.BROWSER_SESSION_MAX_AGE` now: run `owpp migrate`"
        ]

    def test_a_session_name_open_webui_0_14_2_replaced_says_what_to_do_by_hand(self):
        (token,) = found("from open_webui.utils.auth import invalidate_token\n")
        assert "use `open_webui.utils.auth.revoke_session`, by hand: it takes a session id" in token
        (chat,) = found("from open_webui.socket.main import refresh_chat_access\n")
        assert "use `open_webui.socket.main.refresh_access`, by hand" in chat

    def test_an_import_with_a_fallback_is_left_alone(self):
        code = (
            "try:\n    from open_webui.tasks import stop_task\n"
            "except ImportError:\n    from open_webui.runs import stop_run as stop_task\n"
            "stop_task()\n"
        )
        assert found(code) == []

    def test_an_import_that_is_the_fallback_is_left_alone(self):
        code = (
            "try:\n    from open_webui.runs import stop_run\n"
            "except ImportError:\n    from open_webui.tasks import stop_task as stop_run\n"
            "stop_run()\n"
        )
        assert found(code) == []

    def test_an_import_after_a_failure_that_no_import_caused_is_reported(self):
        code = "try:\n    work()\nexcept Exception:\n    from open_webui.tasks import stop_task\n"
        assert found(code) != []

    def test_an_attribute_read_in_a_try_that_catches_its_error_is_left_alone(self):
        code = (
            "from open_webui.models.chats import Chats\n"
            "try:\n    Chats.gone()\nexcept AttributeError:\n    pass\n"
        )
        assert found(code) == []

    def test_a_function_in_a_try_runs_outside_it(self):
        code = (
            "from open_webui.models.chats import Chats\n"
            "try:\n    def f():\n        return Chats.gone()\nexcept AttributeError:\n    pass\n"
        )
        assert len(found(code)) == 1

    def test_a_name_bound_twice_is_left_alone(self):
        code = "from open_webui.models.chats import Chats\ndef f(Chats):\n    return Chats.gone()\n"
        assert found(code) == []

    def test_an_attribute_set_on_a_table_is_not_a_read(self):
        assert found("from open_webui.models.chats import Chats\nChats.extra = 1\n") == []

    def test_each_problem_once(self):
        code = "from open_webui.models.chats import Chats\nChats.gone()\nChats.gone()\n"
        assert len(found(code)) == 1


class TestStrings:
    def test_an_old_setting_key(self):
        assert stale_strings("Config.get('task.model.default')\n") == [
            "setting key 'task.model.default' is not in Open-WebUI 0.14.3: it is "
            "'system_model.default' now: run `owpp migrate`"
        ]

    def test_a_longer_text_that_mentions_a_key_is_not_a_key(self):
        assert stale_strings("x = 'reads task.model.default'\n") == []

    def test_the_old_system_model_path_in_an_f_string(self):
        (line,) = stale_strings("url = f'{base}/api/v1/tasks/title/completions'\n")
        assert "moved to `/api/v1/system_model/`" in line

    def test_a_project_task_path_is_fine(self):
        assert stale_strings("url = '/api/v1/tasks/abc123'\n") == []

    def test_the_old_runs_path_is_by_hand(self):
        (line,) = stale_strings("url = base + '/api/tasks/chat/' + chat_id\n")
        assert "by hand" in line and "/api/v1/runs" in line

    def test_a_removed_path_says_what_to_do_by_hand(self):
        (line,) = stale_strings("url = base + '/api/v1/folders/shared'\n")
        assert line.startswith("`/api/v1/folders/shared` is not in Open-WebUI 0.14.3: by hand, ")
        assert "`/api/v1/folders/`" in line and "`write_access`" in line
        (line,) = stale_strings("url = f'{base}/api/v1/utils/code/format'\n")
        assert line.startswith("`/api/v1/utils/code/format` is not in Open-WebUI 0.14.3")

    def test_a_folder_path_that_is_still_there_is_fine(self):
        assert stale_strings("url = '/api/v1/folders/sharedabc'\n") == []
        assert stale_strings("url = '/api/v1/folders/'\n") == []

    def test_a_built_in_tool_open_webui_0_14_1_merged(self):
        assert builtin_tool_names("x = 'create_tool'\n") == [
            "'create_tool' is not a built-in tool in Open-WebUI 0.14.3: it is 'manage_tool' "
            "now, with other arguments"
        ]
        assert "'manage_note'" in builtin_tool_names("x = 'view_note'\n")[0]

    def test_a_renamed_built_in_tool_name_is_a_note_unless_the_plugin_defines_it(self):
        assert builtin_tool_names("tools = ['calculate_timestamp']\n") == [
            "'calculate_timestamp' is not a built-in tool in Open-WebUI 0.14.3: it is "
            "'get_current_timestamp' now"
        ]
        assert "other arguments" in builtin_tool_names("x = 'add_memory'\n")[0]
        own = "class Tools:\n    async def add_memory(self):\n        return 'add_memory'\n"
        assert builtin_tool_names(own) == []


def renamed(code: str) -> str:
    new, _ = rename_open_webui(code)
    ast.parse(new)
    assert rename_open_webui(new)[0] == new, "a second run changes nothing"
    return new


class TestRename:
    def test_a_name_and_its_uses_and_its_keywords(self):
        code = (
            "from open_webui.tasks import stop_task\n"
            "async def f():\n    await stop_task(None, task_id='x')\n    return stop_task\n"
        )
        assert renamed(code) == (
            "from open_webui.runs import stop_run\n"
            "async def f():\n    await stop_run(None, run_id='x')\n    return stop_run\n"
        )

    def test_an_alias_stays(self):
        assert renamed("from open_webui.tasks import stop_task as halt\nhalt(task_id=1)\n") == (
            "from open_webui.runs import stop_run as halt\nhalt(run_id=1)\n"
        )

    def test_a_name_bound_elsewhere_is_kept_as_an_alias(self):
        code = "def g(stop_task):\n    pass\nfrom open_webui.tasks import stop_task\nstop_task()\n"
        assert "from open_webui.runs import stop_run as stop_task\nstop_task()" in renamed(code)

    def test_names_that_moved_apart_get_one_import_each(self):
        code = "def f():\n    from open_webui.routers.tasks import get_tasks, generate_title\n"
        assert renamed(code) == (
            "def f():\n"
            "    from open_webui.routers.tasks import get_tasks\n"
            "    from open_webui.routers.system_model import generate_title\n"
        )

    def test_an_import_after_a_colon_is_split_with_a_semicolon(self):
        code = "try: from open_webui.routers.tasks import get_tasks, generate_title\nexcept: pass\n"
        assert "get_tasks; from open_webui.routers.system_model import" in renamed(code)

    def test_a_module_import_and_its_attributes(self):
        assert renamed("import open_webui.tasks as t\nt.stop_task(task_id=1)\n") == (
            "import open_webui.runs as t\nt.stop_run(run_id=1)\n"
        )
        assert renamed("import open_webui.tasks\nopen_webui.tasks.stop_task()\n") == (
            "import open_webui.runs\nopen_webui.runs.stop_run()\n"
        )

    def test_a_setting_name_read_as_an_attribute(self):
        code = "import open_webui.config\nx = open_webui.config.RAG_TEMPLATE\n"
        assert renamed(code).endswith("x = open_webui.config.RETRIEVAL_PROMPT_TEMPLATE\n")

    def test_a_method_and_its_keywords(self):
        code = (
            "from open_webui.models.chats import Chats\n"
            "Chats.update_chat_tasks_by_id('1', tasks=[])\n"
        )
        assert renamed(code).endswith("Chats.update_chat_todos_by_id('1', todos=[])\n")

    def test_setting_keys_and_paths_in_strings(self):
        code = "a = 'task.title.enable'\nb = f\"{u}/api/v1/tasks/config\"\nc = 'say task.title.enable'\n"
        assert renamed(code) == (
            "a = 'system_model.title.enable'\nb = f\"{u}/api/v1/system_model/config\"\n"
            "c = 'say task.title.enable'\n"
        )

    def test_an_open_webui_0_14_1_setting_and_its_uses(self):
        code = "from open_webui.env import ENABLE_ORJSON\nif ENABLE_ORJSON:\n    pass\n"
        assert renamed(code) == (
            "from open_webui.env import ENABLE_JITER\nif ENABLE_JITER:\n    pass\n"
        )

    def test_comments_are_left_alone(self):
        code = "# from open_webui.tasks import stop_task\nx = 1\n"
        assert renamed(code) == code

    def test_what_has_no_one_to_one_replacement_is_a_note_and_stays(self):
        code = (
            "from open_webui.tasks import append_response_stream\n"
            "from open_webui.models.chats import Chats\n"
            "Chats.count_chats_by_folder_id_and_user_id('f', 'u')\n"
        )
        new, notes = rename_open_webui(code)
        assert new == code
        assert notes[0].startswith("line 1: `open_webui.tasks.append_response_stream`: use ")
        assert notes[1].startswith("line 3: `Chats.count_chats_by_folder_id_and_user_id`: use ")

    def test_a_name_that_moved_to_another_module_through_a_module_import_is_a_note(self):
        new, notes = rename_open_webui("import open_webui.routers.tasks as r\nr.generate_title()\n")
        assert "r.generate_title()" in new
        assert notes == [
            "line 2: `open_webui.routers.tasks.generate_title`: it is "
            "`open_webui.routers.system_model.generate_title` now: by hand, import it from "
            "`open_webui.routers.system_model`"
        ]

    def test_code_that_does_not_parse_is_left_alone(self):
        assert rename_open_webui("def f(:\n") == ("def f(:\n", [])


class TestLocalToken:
    def test_a_script_that_sends_the_local_storage_token_as_a_bearer(self):
        script = "fetch(u, {headers: {Authorization: 'Bearer ' + localStorage.getItem('token')}})"
        (line,) = local_token_notes(f"JS = {script!r}\n")
        assert "`localStorage.token` is empty in Open-WebUI 0.14.3" in line
        assert "credentials: 'same-origin'" in line

    @pytest.mark.parametrize(
        "read",
        ["localStorage.token", "localStorage['token']", 'localStorage.getItem("token")'],
    )
    def test_each_way_to_read_the_token(self, read):
        script = f"h = 'Bearer ' + {read};"
        assert len(local_token_notes(f"JS = {script!r}\n")) == 1

    @pytest.mark.parametrize(
        "script",
        [
            "var t = localStorage.getItem('token') || ''; h = 'Bearer ' + t;",
            "try { t = parent.localStorage.getItem('token'); } catch (e) {} h = `Bearer ${t}`;",
        ],
    )
    def test_a_bearer_built_from_a_variable_that_holds_the_token(self, script):
        assert len(local_token_notes(f"JS = {script!r}\n")) == 1

    def test_a_bearer_sent_only_when_there_is_a_token_falls_back_to_the_cookie(self):
        script = (
            "var t = null; try { t = parent.localStorage.getItem('token'); } catch (e) {}\n"
            "fetch(u, {headers: t ? { 'Authorization': 'Bearer ' + t } : {}});"
        )
        assert local_token_notes(f"JS = {script!r}\n") == []

    def test_a_script_that_reads_the_token_but_sends_no_bearer_is_fine(self):
        assert (
            local_token_notes("JS = \"var t = localStorage.getItem('token'); if (t) go();\"\n")
            == []
        )

    def test_a_bearer_with_no_local_storage_token_is_fine(self):
        script = "fetch(u, {headers: {Authorization: 'Bearer ' + key}})"
        assert local_token_notes(f"JS = {script!r}\n") == []
