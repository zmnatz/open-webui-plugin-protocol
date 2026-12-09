"""The Excalidraw tool and the plugin runtime that installs it, on the test harness. The tool
only answers that each call is waiting; the function makes the calls (test_excalidraw_calls.py).

Run with `owpp test excalidraw`. The `owui` and `plugin` fixtures come with owpp
(docs/testing.md): `plugin` is this folder, bundled as the deploy would and loaded.
"""

import pytest

from owpp.testing import grants, plugin_source

RECT = {"type": "rectangle", "id": "a", "x": 0, "y": 0, "width": 160, "height": 80}
# What the tool answers for every call: the function makes the call (tool.py).
PENDING = {"excalidraw_call": "pending"}


def test_the_tool_and_the_function_write_the_same_pending_answer():
    """tool.py cannot import shared.py (the tool sandbox), so each file writes the answer."""
    source = plugin_source(__file__)
    assert source.tool.PENDING == source.shared.PENDING == PENDING


@pytest.fixture
def tool(owui, plugin):
    return owui.tool("excalidraw")


def deployed_earlier(owui, function_id: str) -> None:
    """The function as an earlier version left it: other code, so the next deploy updates it."""
    from open_webui.models.functions import Functions

    row = owui.functions[function_id]
    owui.run(
        Functions.update_function_by_id(function_id, {"content": row.content + "\n# earlier\n"})
    )


def share(owui, tool_id: str, access_grants: list[dict]) -> None:
    """An admin changes who the tool is shared with (Workspace > Tools > Access)."""
    res = owui.client(owui.admin).post(
        f"/api/v1/tools/id/{tool_id}/access/update", json={"access_grants": access_grants}
    )
    assert res.status_code == 200, res.text


# ---- installed by its function ---------------------------------------------------------


def test_loading_the_function_installs_the_tool_for_everyone(owui, plugin):
    """Loading the function installs an Excalidraw tool, marked as the function's own and readable
    by everyone.

    By hand: after installing the function, Workspace > Tools lists Excalidraw, and a user who
    is not an admin can turn it on in a chat.
    """
    tool = owui.tools["excalidraw"]
    assert tool.name == "Excalidraw"
    assert tool.meta.manifest["parent_function_id"] == "excalidraw"
    assert grants(tool) == [{"principal_type": "user", "principal_id": "*", "permission": "read"}]


def test_a_tool_an_earlier_runtime_shared_with_anyone_is_shared_with_every_user(owui, plugin):
    """Runtimes before this one granted a public tool to Open-WebUI's no-auth `anyone`
    audience, which it ignores for tools, so only admins could use it. The next sync swaps
    exactly that grant for every signed-in user, and keeps grants an admin added.

    By hand: on an instance deployed with an earlier owpp, sign in as a user who is not an
    admin; Excalidraw is missing from the tools. Deploy this version. The user
    now sees it, and any group an admin shared it with still has it.
    """
    from open_webui.models.access_grants import AccessGrants

    group = {"principal_type": "group", "principal_id": "designers", "permission": "write"}
    anyone = {"principal_type": "anyone", "principal_id": "*", "permission": "read"}
    owui.run(AccessGrants.set_access_grants("tool", "excalidraw", [anyone, group]))
    deployed_earlier(owui, "excalidraw")
    owui.update("excalidraw")  # the deploy of this version
    assert grants(owui.tools["excalidraw"]) == [
        group,
        {"principal_type": "user", "principal_id": "*", "permission": "read"},
    ]


def test_grants_an_admin_set_are_left_alone(owui, plugin):
    """Once the tool is installed, its sharing is the admin's: a later sync changes nothing.

    By hand: share the Excalidraw tool with one group only, then deploy again. It is still
    shared with just that group.
    """
    only = [{"principal_type": "group", "principal_id": "designers", "permission": "read"}]
    share(owui, "excalidraw", only)
    deployed_earlier(owui, "excalidraw")
    owui.update("excalidraw")  # a new version: the runtime syncs, and leaves the sharing
    assert grants(owui.tools["excalidraw"]) == only


def test_the_tool_goes_with_the_function_and_comes_back_with_it(owui, plugin):
    """Disabling the function removes the tool, enabling puts it back, and deleting the function
    removes it.

    By hand: under Admin Panel > Functions switch Excalidraw off: it is gone from Workspace >
    Tools. Switch it on: it is back. Delete the function: it is gone.
    """
    owui.disable("excalidraw")
    assert "excalidraw" not in owui.tools
    owui.enable("excalidraw")
    assert "excalidraw" in owui.tools
    owui.delete("excalidraw")
    assert "excalidraw" not in owui.tools


def test_a_hand_made_tool_with_the_same_id_is_left_alone(owui, plugin_dir):
    """A tool with the id excalidraw that someone made by hand is neither overwritten when the
    function loads nor removed when it is disabled.

    By hand: with the function deleted, create a tool with the id excalidraw under Workspace >
    Tools, then install the function. Your tool's code is unchanged. Disable the function: your
    tool is still there.
    """
    form = {"id": "excalidraw", "name": "Mine", "content": "class Tools: pass\n", "meta": {}}
    res = owui.client(owui.admin).post("/api/v1/tools/create", json=form)
    assert res.status_code == 200, res.text
    owui.load(plugin_dir)
    assert owui.tools["excalidraw"].content == "class Tools: pass\n"
    owui.disable("excalidraw")
    assert "excalidraw" in owui.tools  # not this plugin's, so not removed either


def test_every_method_only_answers_that_the_call_is_waiting(owui, tool, ada):
    """Each method answers the same and changes nothing. The tool may run in Open-WebUI's tool
    sandbox, which cannot reach the chat, so the function makes the call before the model reads
    the result.

    By hand: with ENABLE_TOOL_SANDBOX=true, deploy the plugin: Workspace > Tools lists
    Excalidraw, and a chat with it can draw.
    """
    chat = owui.add_chat(ada)
    calls = {
        "show_excalidraw": {"elements": [RECT]},
        "read_excalidraw": {},
        "upsert_excalidraw_elements": {"elements": [RECT]},
        "replace_excalidraw_elements": {"elements": [RECT]},
        "delete_excalidraw_elements": {"ids": ["a"]},
    }
    for method, args in calls.items():
        assert tool.call(method, chat_id=chat, user=ada, **args) == PENDING, method
    assert "excalidraw" not in owui.chat(chat).meta


def test_every_method_the_model_sees_explains_the_element_format(tool):
    """The model is offered the five drawing methods. Those that take elements explain the skeleton
    format.

    By hand: open the tool under Workspace > Tools and read the docstrings of these five
    methods. What the model is actually sent is only visible in this test.
    """
    specs = {s["name"]: s for s in tool.specs}
    assert set(specs) == {
        "show_excalidraw",
        "read_excalidraw",
        "upsert_excalidraw_elements",
        "replace_excalidraw_elements",
        "delete_excalidraw_elements",
    }
    for name in ("show_excalidraw", "upsert_excalidraw_elements", "replace_excalidraw_elements"):
        assert "skeleton format" in specs[name]["description"], name
