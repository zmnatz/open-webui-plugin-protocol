"""Artifacts: a plugin's artifacts/<id>/ folders, bundled into the function, and installed,
updated and removed by its runtime on the real Open-WebUI (the test harness)."""

from __future__ import annotations

import ast
import base64
import logging
import re
import textwrap
from pathlib import Path

import pytest
from conftest import embedded

from owpp.bundle import bundle_function
from owpp.errors import OwppError
from owpp.importer import import_code
from owpp.lib import plugin_artifact_id
from owpp.manifest import read_manifest
from owpp.sources import Sources
from owpp.testing import Harness

PAGE = "<!doctype html><html><head><title>Updates</title></head><body>Hi</body></html>\n"
WIDGET = "<!doctype html><p>2 updates</p>\n"
# The function pushes state into its artifact when a chat runs it.
FUNCTION = """
from pydantic import BaseModel

from owpp.lib import plugin_artifact_id, plugin_artifact_state


class Filter:
    class Valves(BaseModel):
        NOTE: str = ""

    def __init__(self):
        self.valves = self.Valves()

    async def inlet(self, body: dict, **kwargs) -> dict:
        await plugin_artifact_state("updates", {"count": 2, "id": plugin_artifact_id("updates")})
        return body
"""


TOOLS = "artifacts:\n  updates: {tools: [builtin.search_tasks]}\n"


def plugin(root: Path, manifest: str = "", files: dict | None = None) -> Path:
    folder = root / "demo"
    (folder / "artifacts" / "updates").mkdir(parents=True)
    (folder / "plugin.yaml").write_text("function:\n  title: Demo\n" + manifest)
    (folder / "function.py").write_text(textwrap.dedent(FUNCTION))
    tree = {"artifacts/updates/index.html": PAGE, "artifacts/updates/widget.html": WIDGET}
    for path, content in {**tree, **(files or {})}.items():
        target = folder / path
        target.parent.mkdir(parents=True, exist_ok=True)
        if content is None:
            target.unlink(missing_ok=True)
        elif isinstance(content, bytes):
            target.write_bytes(content)
        else:
            target.write_text(content)
    return folder


ID = plugin_artifact_id("updates", "demo")


def files_of(artifact) -> dict[str, str]:
    return {f["path"]: f["hash"] for f in artifact.data["files"]}


# ---- bundling ---------------------------------------------------------------------


class TestBundle:
    def test_each_artifacts_folder_is_embedded_with_its_files(self, tmp_path):
        """artifacts/<id>/ is embedded whole. Its title is the <title> of its index.html."""
        (art,) = embedded(bundle_function(plugin(tmp_path)))["artifacts"]
        assert (art["id"], art["title"], art["access"]) == ("updates", "Updates", "private")
        assert [f["path"] for f in art["files"]] == ["index.html", "widget.html"]

    def test_plugin_yaml_sets_the_title_and_the_access(self, tmp_path):
        manifest = "artifacts:\n  updates: {title: Function updates, access: public}\n"
        (art,) = embedded(bundle_function(plugin(tmp_path, manifest)))["artifacts"]
        assert (art["title"], art["access"]) == ("Function updates", "public")

    def test_plugin_yaml_names_the_tools_that_the_page_may_call(self, tmp_path):
        """The guide at the top of the bundle names them too, for the person who reviews it."""
        code = bundle_function(plugin(tmp_path, TOOLS))
        (art,) = embedded(code)["artifacts"]
        assert art["tools"] == ["builtin.search_tasks"]
        guide = " ".join(code.partition("THE PARTS")[2].replace("#", " ").split())
        assert "Its page may call builtin.search_tasks, as the person who opens it." in guide
        (without,) = embedded(bundle_function(plugin(tmp_path / "without")))["artifacts"]
        assert "tools" not in without

    def test_a_file_that_is_not_text_is_embedded_as_base64(self, tmp_path):
        icon = bytes(range(256))
        folder = plugin(tmp_path, files={"artifacts/updates/icon.bin": icon})
        (art,) = embedded(bundle_function(folder))["artifacts"]
        (file,) = [f for f in art["files"] if f["path"] == "icon.bin"]
        assert file["encoding"] == "base64" and base64.b64decode(file["content"]) == icon

    @pytest.mark.parametrize(
        "manifest, files, error",
        [
            ("", {"artifacts/updates/index.html": None}, "needs a UTF-8 index.html"),
            ("artifacts:\n  other: {}\n", {}, "artifacts.other has no folder"),
            ("artifacts:\n  updates: {icon: x}\n", {}, "unknown key icon"),
            ("artifacts:\n  updates: {access: everyone}\n", {}, "access must be public"),
            ("artifacts: [updates]\n", {}, "must be a map of artifact ids"),
            ("artifacts:\n  updates: {tools: search_tasks}\n", {}, "tools must be a list"),
            (
                "artifacts:\n  updates: {tools: [search_tasks]}\n",
                {},
                "such as builtin.search_tasks",
            ),
            ("artifacts:\n  updates: {tools: [mail.send]}\n", {}, "such as builtin.search_tasks"),
            ("", {"artifacts/Bad Name/index.html": PAGE}, "may only use a-z"),
        ],
    )
    def test_a_wrong_artifact_is_refused(self, tmp_path, manifest, files, error):
        with pytest.raises(OwppError, match=error):
            bundle_function(plugin(tmp_path, manifest, files))

    def test_a_plugin_of_only_artifacts_gets_a_parent_with_a_valve_to_remove_them(self, tmp_path):
        folder = plugin(tmp_path)
        (folder / "function.py").unlink()
        code = bundle_function(folder)
        ast.parse(code)
        assert "INSTALL_ARTIFACTS: bool" in code and "INSTALL_TOOLS: bool" not in code


def test_owpp_import_brings_artifacts_back(tmp_path):
    """A bundled artifact comes back as artifacts/<id>/ and its plugin.yaml entry."""
    manifest = (
        "artifacts:\n  updates:\n    title: Function updates\n    access: public\n"
        "    tools: [builtin.search_tasks]\n"
    )
    folder = plugin(tmp_path / "src", manifest)
    content = bundle_function(folder)
    imported = import_code(tmp_path / "plugins", content, "demo", "test")
    assert (imported.folder / "artifacts/updates/index.html").read_text() == PAGE
    assert (imported.folder / "artifacts/updates/widget.html").read_text() == WIDGET
    assert read_manifest(imported.folder)["artifacts"] == {
        "updates": {
            "access": "public",
            "title": "Function updates",
            "tools": ["builtin.search_tasks"],
        }
    }
    with Sources() as sources:
        assert bundle_function(sources.resolve(imported.folder)) == content


# ---- on Open-WebUI ------------------------------------------------------------------


def test_the_function_installs_its_artifact_for_admins_only(tmp_path):
    """Its id is plugin_artifact_id's, its owner the admin who deployed the
    function. Each admin has a read grant, with no valve set, and nobody has another grant."""
    with Harness() as owui:
        owui.load(plugin(tmp_path))
        art = owui.artifacts[ID]
        assert art.title == "Updates" and art.user_id == owui.admin.id
        assert sorted(files_of(art)) == ["index.html", "widget.html"]
        (grant,) = art.access_grants
        assert (grant.principal_id, grant.permission) == (owui.admin.id, "read")
        assert art.data["tools"] == []
        assert art.meta["owpp"]["parent_function_id"] == "demo"


def test_a_public_artifact_can_be_read_by_every_user(tmp_path):
    with Harness() as owui:
        owui.load(plugin(tmp_path, "artifacts:\n  updates: {access: public}\n"))
        (grant,) = owui.artifacts[ID].access_grants
        assert (grant.principal_type, grant.principal_id, grant.permission) == ("user", "*", "read")


def test_the_function_pushes_its_data_into_the_state_the_page_reads(tmp_path):
    """plugin_artifact_state() saves values in the artifact's state, for its page to read with
    openwebui.get or openwebui.watch. It returns the whole state."""
    with Harness() as owui:
        owui.load(plugin(tmp_path)).inlet({"messages": []})
        assert owui.artifacts[ID].state == {"count": 2, "id": ID}
        changes = [e for e, data in owui.emitted if e == "events"]
        assert changes, "open pages are sent the change"


def test_a_changed_file_is_a_new_version_and_the_state_stays(tmp_path):
    """A redeploy with other files updates the artifact as a new version with owpp's commit
    message. A file the plugin no longer has goes. What the page saved stays."""
    with Harness() as owui:
        owui.load(plugin(tmp_path)).inlet({"messages": []})
        before = owui.artifacts[ID]
        folder = plugin(
            tmp_path / "v2",
            files={
                "artifacts/updates/index.html": PAGE.replace("Hi", "Hello"),
                "artifacts/updates/widget.html": None,
            },
        )
        owui.update("demo", folder)
        after = owui.artifacts[ID]
        assert after.version_id != before.version_id
        assert sorted(files_of(after)) == ["index.html"]
        assert after.state == before.state
        from open_webui.models.artifact_history import ArtifactHistories  # noqa: PLC0415

        latest = owui.run(ArtifactHistories.get_history_by_id(ID, after.version_id))
        assert latest.commit_message == "owpp: installed by the function demo"


def test_an_unchanged_artifact_is_left_as_it_is(tmp_path):
    with Harness() as owui:
        owui.load(plugin(tmp_path))
        before = owui.artifacts[ID]
        owui.set_valves("demo", NOTE="sync")
        assert owui.artifacts[ID].version_id == before.version_id


def test_an_artifact_changed_in_open_webui_is_replaced_with_a_warning(tmp_path, caplog):
    """An edit made in Open-WebUI stays in the artifact's history. The next sync puts the
    plugin's files back and logs a warning."""
    with Harness() as owui:
        owui.load(plugin(tmp_path))
        from open_webui.models.artifacts import Artifacts  # noqa: PLC0415

        art = owui.artifacts[ID]
        edited = {**art.data, "files": [{**f, "hash": "0" * 64} for f in art.data["files"]]}
        owui.run(Artifacts.update_artifact_by_id(ID, art.version_id, owui.admin.id, data=edited))
        with caplog.at_level(logging.WARNING):
            owui.set_valves("demo", NOTE="sync")
        assert files_of(owui.artifacts[ID]) == files_of(art)
        assert "artifact 'updates' was changed in Open-WebUI" in caplog.text


def call(owui, user, tool: str, **arguments):
    with owui.client(user) as client:
        form = {"name": tool, "arguments": arguments}
        return client.post(f"/api/v1/artifacts/{ID}/call", json=form)


def test_the_page_calls_its_tools_as_the_person_who_opens_it(tmp_path):
    """Open-WebUI runs a tool that plugin.yaml names as the viewer, and refuses each other one."""
    with Harness() as owui:
        from open_webui.models.config import Config  # noqa: PLC0415

        owui.load(plugin(tmp_path, "artifacts:\n  updates: {tools: [builtin.search_notes]}\n"))
        owui.run(Config.upsert({"notes.enable": True}))
        owui.add_note(owui.admin, "Owls", "hoot")
        answer = call(owui, owui.admin, "builtin.search_notes", query="Owls")
        assert answer.status_code == 200 and "Owls" in str(answer.json()["result"])
        other = owui.add_user("Ada", role="admin")
        answer = call(owui, other, "builtin.search_notes", query="Owls")
        assert answer.status_code == 200 and "Owls" not in str(answer.json()["result"])
        assert call(owui, owui.admin, "builtin.search_chats").status_code == 403


def test_other_tools_are_a_new_version(tmp_path, caplog):
    """A redeploy with other tools, or with none, changes what the page may call. It is no edit by
    hand, so there is no warning. An unchanged artifact stays as it is."""

    def tools():
        return [f"{t['namespace']}.{t['name']}" for t in owui.artifacts[ID].data["tools"]]

    with Harness() as owui, caplog.at_level(logging.WARNING):
        owui.load(plugin(tmp_path))
        owui.update("demo", plugin(tmp_path / "v2", TOOLS))
        assert tools() == ["builtin.search_tasks"]
        version = owui.artifacts[ID].version_id
        owui.set_valves("demo", NOTE="sync")
        assert owui.artifacts[ID].version_id == version
        owui.update("demo", plugin(tmp_path / "v3"))
        assert tools() == []
        assert "was changed in Open-WebUI" not in caplog.text


def test_tools_added_in_open_webui_go_with_a_warning(tmp_path, caplog):
    with Harness() as owui:
        owui.load(plugin(tmp_path))
        from open_webui.models.artifacts import Artifacts  # noqa: PLC0415

        art = owui.artifacts[ID]
        tool = {"namespace": "builtin", "name": "view_chat", "read_only": False}
        edited = {
            **art.data,
            "tools": [{**tool, "source": {"type": "builtin", "name": "view_chat"}}],
        }
        owui.run(Artifacts.update_artifact_by_id(ID, art.version_id, owui.admin.id, data=edited))
        with caplog.at_level(logging.WARNING):
            owui.set_valves("demo", NOTE="sync")
        assert owui.artifacts[ID].data["tools"] == []
        assert "artifact 'updates' was changed in Open-WebUI" in caplog.text


def test_disabling_the_function_removes_its_artifact_and_enabling_brings_it_back(tmp_path):
    with Harness() as owui:
        owui.load(plugin(tmp_path))
        owui.disable("demo")
        assert ID not in owui.artifacts
        owui.enable("demo")
        assert ID in owui.artifacts


def test_install_artifacts_off_removes_only_the_artifacts(tmp_path):
    folder = plugin(tmp_path)
    (folder / "function.py").unlink()  # the generated parent, which has the valve
    with Harness() as owui:
        owui.load(folder)
        owui.set_valves("demo", INSTALL_ARTIFACTS=False)
        assert ID not in owui.artifacts
        owui.set_valves("demo", INSTALL_ARTIFACTS=True)
        assert ID in owui.artifacts


def test_an_artifact_the_plugin_no_longer_has_is_removed(tmp_path):
    with Harness() as owui:
        owui.load(plugin(tmp_path, files={"artifacts/old/index.html": PAGE}))
        assert {ID, plugin_artifact_id("old", "demo")} <= set(owui.artifacts)
        owui.update("demo", plugin(tmp_path / "v2"))
        assert ID in owui.artifacts and plugin_artifact_id("old", "demo") not in owui.artifacts


def test_another_functions_artifacts_are_left_alone(tmp_path):
    with Harness() as owui:
        owui.load(plugin(tmp_path))
        other = plugin(tmp_path / "other")
        owui.load(other, id="demo_two").inlet({"messages": []})
        owui.disable("demo_two")
        assert (
            ID in owui.artifacts and plugin_artifact_id("updates", "demo_two") not in owui.artifacts
        )


def test_each_admin_may_read_the_artifact_and_none_gets_write(tmp_path):
    """Each admin gets a read grant on an artifact that is not public, with `SHARE_WITH_ADMINS`
    off or on, and no write grant. A user who is not an admin gets none."""
    with Harness() as owui:
        other = owui.add_user("Ada", role="admin")
        owui.add_user("Bob")
        owui.load(plugin(tmp_path))
        for shared in (False, True):
            owui.set_valves("demo", SHARE_WITH_ADMINS=shared)
            grants = {(g.principal_id, g.permission) for g in owui.artifacts[ID].access_grants}
            assert grants == {(owui.admin.id, "read"), (other.id, "read")}


# Open-WebUI's frontend asks the server only for an id of this form, and shows "Not found" for
# any other (the artifacts client in its build).
UI_ID = re.compile(r"^[a-f0-9-]{36}$", re.IGNORECASE)


def test_open_webuis_ui_can_open_the_artifact(tmp_path):
    with Harness() as owui:
        owui.load(plugin(tmp_path))
        (artifact_id,) = owui.artifacts
        assert UI_ID.match(artifact_id)


def test_an_artifact_with_an_old_id_is_replaced(tmp_path):
    """owpp 0.12.4 and before installed `owpp-<function id>-<artifact id>`, which the UI
    cannot open. The next sync deletes it and installs the artifact under its UUID."""
    with Harness() as owui:
        from open_webui.models.artifacts import Artifacts

        owui.load(plugin(tmp_path))
        old = "owpp-demo-updates"
        owui.run(
            Artifacts.insert_new_artifact(old, owui.admin.id, "Old", {"files": [], "tools": []})
        )
        v2 = {"artifacts/updates/index.html": "<p>v2</p>"}
        owui.update("demo", plugin(tmp_path / "v2", files=v2))
        assert set(owui.artifacts) == {ID}
