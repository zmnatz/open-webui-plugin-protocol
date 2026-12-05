"""Shared by Excalidraw's tests: a user, and `Talk` (owpp.testing), a chat in which the model
calls the tool as Open-WebUI runs it. The tests get Talk through the `talk` and `talk_in`
fixtures."""

import pytest

from owpp.testing import Talk


@pytest.fixture
def ada(owui):
    return owui.add_user("Ada")


@pytest.fixture
def talk_in(owui, plugin):
    """Talk in a chat: `talk_in(chat_id, user=None)`."""

    def make(chat_id: str | None, user=None) -> Talk:
        return Talk(owui, plugin, "excalidraw", chat_id, user=user)

    return make


@pytest.fixture
def talk(owui, talk_in, ada):
    """A saved chat of Ada's, with the model about to answer her first message."""
    return talk_in(owui.add_chat(ada), user=ada)
