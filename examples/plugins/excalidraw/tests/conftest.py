"""Shared by Excalidraw's tests: a user, `sandbox`, and `Talk` (owpp.testing), a chat in which the
model calls the tool as Open-WebUI runs it. The tests get Talk through the `talk` and `talk_in`
fixtures, and so run with Open-WebUI's tool sandbox off and on."""

from pathlib import Path

import pytest

from owpp.testing import Talk

HERE = Path(__file__).resolve().parent


@pytest.fixture
def ada(owui):
    return owui.add_user("Ada")


@pytest.fixture(params=[False, True], ids=["sandbox off", "sandbox on"])
def sandbox(request, owui, plugin) -> bool:
    """Open-WebUI's tool sandbox (`ENABLE_TOOL_SANDBOX`), and the function's next sync, which
    installs the tool that fits it: the real tool while it is off, the stub while it is on. A test
    picks one with `@pytest.mark.parametrize("sandbox", [True], indirect=True)`."""
    owui.config["tools.sandbox.enable"] = request.param
    owui.run(plugin.module._plugin_sync("excalidraw"))
    return request.param


@pytest.fixture
def talk_in(owui, plugin, sandbox):
    """Talk in a chat: `talk_in(chat_id, user=None)`."""

    def make(chat_id: str | None, user=None) -> Talk:
        return Talk(owui, plugin, "excalidraw", chat_id, user=user)

    return make


@pytest.fixture
def talk(owui, talk_in, ada):
    """A saved chat of Ada's, with the model about to answer her first message."""
    return talk_in(owui.add_chat(ada), user=ada)


def pytest_collection_modifyitems(items):
    """This is a legacy example: its tests stay as an example of how to test such a plugin, and a
    run skips them. Delete this hook to run them. The hook sees every test of the run, so it
    marks only the tests in this folder."""
    skip = pytest.mark.skip(reason="legacy example: its tests are not run")
    for item in items:
        if HERE in item.path.parents:
            item.add_marker(skip)
