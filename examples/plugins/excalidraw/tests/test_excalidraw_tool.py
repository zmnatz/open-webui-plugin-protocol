"""The Excalidraw tool and the plugin runtime that installs it, on the test harness. With
Open-WebUI's tool sandbox off, the installed tool is the real tool.py. With it on, the tool is a
stub of tool.py that only answers that each call is recorded, and the function makes the calls
(test_excalidraw_calls.py).

Run with `owpp test excalidraw`. The `owui` and `plugin` fixtures come with owpp
(docs/testing.md): `plugin` is this folder, bundled as the deploy would and loaded.
"""

import json

import pytest

from owpp.stubtool import recorded_answer
from owpp.testing import grants

RECT = {"type": "rectangle", "id": "a", "x": 0, "y": 0, "width": 160, "height": 80}
# What the installed tool (the stub of tool.py) answers for every call.
RECORDED = recorded_answer("excalidraw")


@pytest.fixture
def tool(owui, plugin, sandbox):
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


@pytest.mark.parametrize("sandbox", [True], indirect=True, ids=["sandbox on"])
def test_every_method_only_answers_that_the_call_is_recorded(owui, tool, ada):
    """With the tool sandbox on, each method of the installed stub answers the same and changes
    nothing. The stub loads in Open-WebUI's tool sandbox, which cannot reach the chat, so the
    function makes the call before the model reads the result.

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
        assert tool.call(method, chat_id=chat, user=ada, **args) == RECORDED, method
    assert "excalidraw" not in owui.chat(chat).meta


def test_the_tool_follows_the_sandbox_setting_at_the_next_sync(owui, plugin, ada):
    """An admin turns the tool sandbox on and the next sync installs the stub; off, and it
    installs the real tool again.

    By hand: turn Tool Sandbox on in Admin Settings > Features, then send a chat message: the
    tool still works, and Workspace > Tools shows the stub's code. Turn it off and send another
    message: the tool shows the full code again.
    """
    chat = owui.add_chat(ada)
    real = owui.tools["excalidraw"].content
    owui.config["tools.sandbox.enable"] = True
    owui.run(plugin.module._plugin_sync("excalidraw"))
    assert owui.tools["excalidraw"].content != real
    assert owui.tool("excalidraw").call("read_excalidraw", chat_id=chat, user=ada) == RECORDED
    owui.config["tools.sandbox.enable"] = False
    owui.run(plugin.module._plugin_sync("excalidraw"))
    assert owui.tools["excalidraw"].content == real
    assert json.loads(owui.tool("excalidraw").call("read_excalidraw", chat_id=chat, user=ada))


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
