"""The index of what the pinned Open-WebUI defines (owpp.open_webui_index), and the rename tables
(owpp.open_webui_renames) checked against it."""

from __future__ import annotations

import pytest
from conftest import write_tree

from owpp.open_webui_index import Index, build_index, index_text, shipped
from owpp.open_webui_renames import CONFIG_KEYS, METHODS, MODULES, NAMES

PACKAGE = {
    "open_webui/__init__.py": "",
    "open_webui/models/__init__.py": "",
    "open_webui/models/chats.py": (
        "from pydantic import BaseModel\n"
        "class ChatModel(BaseModel):\n    id: str\n"
        "class ChatTable:\n"
        "    limit = 3\n"
        "    def __init__(self):\n        self.cache = {}\n"
        "    async def get_chat_by_id(self, id):\n        return None\n"
        "    def _private(self):\n        pass\n"
        "Chats = ChatTable()\n"
        "def _helper():\n    pass\n"
    ),
    "open_webui/models/lazy.py": "def __getattr__(name):\n    return name\n",
    "open_webui/utils/__init__.py": "",
    "open_webui/utils/misc.py": (
        "try:\n    import orjson as json\nexcept ImportError:\n    import json\n"
        "if True:\n    FLAG = 1\nelse:\n    OTHER = 2\n"
        "from open_webui.models.chats import Chats as AllChats\n"
        "from .shared import *\n"
    ),
    "open_webui/utils/shared.py": "PUBLIC = 1\n_HIDDEN = 2\n",
    "open_webui/utils/everything.py": "from somewhere_else import *\n",
    "open_webui/migrations/versions/abc.py": "revision = 'abc'\n",
}


@pytest.fixture
def index(tmp_path) -> Index:
    write_tree(tmp_path, PACKAGE)
    return Index(build_index(tmp_path / "open_webui")["modules"], "9.9.9")


class TestBuildIndex:
    def test_each_module_and_package_is_there_but_not_the_migrations(self, index):
        assert index.has_module("open_webui.models.chats")
        assert index.has_module("open_webui.models")
        assert not any(".migrations" in name for name in index.modules)

    def test_names_from_every_branch_are_there(self, index):
        for name in ("json", "FLAG", "OTHER", "AllChats"):
            assert index.has_name("open_webui.utils.misc", name), name
        assert not index.has_name("open_webui.utils.misc", "nope")

    def test_a_submodule_is_a_name_of_its_package(self, index):
        assert index.has_name("open_webui.models", "chats")

    def test_private_names_are_left_out_and_never_missing(self, index):
        assert "_helper" not in index.modules["open_webui.models.chats"]["names"]
        assert index.has_name("open_webui.models.chats", "_anything")

    def test_a_star_import_of_an_open_webui_module_brings_its_public_names(self, index):
        assert index.has_name("open_webui.utils.misc", "PUBLIC")
        assert "_HIDDEN" not in index.modules["open_webui.utils.misc"]["names"]

    def test_a_module_getattr_or_a_star_import_from_elsewhere_has_any_name(self, index):
        assert index.has_name("open_webui.models.lazy", "whatever")
        assert index.has_name("open_webui.utils.everything", "whatever")

    def test_a_table_and_its_instance_know_their_attributes(self, index):
        attributes = index.attributes("open_webui.models.chats", "Chats")
        assert attributes == index.attributes("open_webui.models.chats", "ChatTable")
        assert {"get_chat_by_id", "limit", "cache"} <= set(attributes)
        assert "_private" not in attributes

    def test_a_class_with_a_base_may_have_any_attribute(self, index):
        assert index.attributes("open_webui.models.chats", "ChatModel") is None

    def test_a_name_imported_from_another_module_has_its_attributes(self, index):
        assert index.attributes("open_webui.utils.misc", "AllChats") == index.attributes(
            "open_webui.models.chats", "Chats"
        )

    def test_the_file_holds_one_module_on_each_line_and_reads_back(self, tmp_path):
        write_tree(tmp_path, PACKAGE)
        built = build_index(tmp_path / "open_webui")
        text = index_text(built, "9.9.9")
        assert text.count("\n") == len(built["modules"]) + 2  # the opening and closing lines
        import json

        assert json.loads(text) == {"version": "9.9.9", **built}


class TestTheShippedIndex:
    """The index that ships matches the pinned Open-WebUI, and the rename tables match it."""

    def test_it_is_the_index_of_the_pinned_wheel(self):
        """When the pin moves, `python tools/sync_open_webui.py <version>` writes it again."""
        from owpp.testing import pin
        from owpp.testing.wheel import open_webui_dir

        built = build_index(open_webui_dir() / "open_webui")
        assert shipped().version == pin.VERSION
        assert shipped().modules == built["modules"], "run python tools/sync_open_webui.py"

    def test_every_new_name_is_there(self):
        for (module, old), rename in NAMES.items():
            assert shipped().has_module(rename.module), rename
            assert shipped().has_name(rename.module, rename.name), (module, old, rename)
        for module, new in MODULES.items():
            assert shipped().has_module(new) and not shipped().has_module(module)

    def test_every_old_name_is_gone(self):
        for module, old in NAMES:
            if shipped().has_module(module):
                assert not shipped().has_name(module, old), (module, old)

    def test_every_renamed_method_is_gone_and_its_new_one_is_there(self):
        for (module, owner, old), rename in METHODS.items():
            known = shipped().attributes(module, owner)
            assert known is not None and old not in known, (owner, old)
            if "." not in rename.name:
                assert rename.name in known, (owner, rename.name)

    def test_every_new_setting_key_is_one_open_webui_has(self, open_webui_source):
        defaults = (open_webui_source / "config.py").read_text()
        for old, new in CONFIG_KEYS.items():
            assert f"'{new}'" in defaults, (old, new)
            assert f"'{old}'" not in defaults, old


@pytest.fixture
def open_webui_source():
    from owpp.testing.wheel import open_webui_dir

    return open_webui_dir() / "open_webui"
