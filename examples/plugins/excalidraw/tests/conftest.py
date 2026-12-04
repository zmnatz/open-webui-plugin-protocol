"""Shared by Excalidraw's tests: a user, and `Talk`, a chat in which the model calls the tool as
Open-WebUI runs it. The tests get Talk through the `talk` and `talk_in` fixtures: owpp test
imports test files with --import-mode=importlib, where they cannot import this module."""

import copy
import json
import uuid

import pytest

DENIED = "Tool call denied by the user."


class Talk:
    """A chat as Open-WebUI runs it with the Excalidraw tool. The model asks for calls, the tool
    answers each (in the tool sandbox, or not), and the function's `request` hook runs before
    each call to the model.

    The reply is kept as Open-WebUI keeps it, as `output` items. Open-WebUI's own code makes the
    text the model reads from a tool's answer (`process_tool_result`), and the messages from the
    items (`convert_output_to_messages`). `messages` is the saved chat.

    Each round of a reply sends the messages before the reply as its first round's hook left
    them, then the reply's items made into messages again, as Open-WebUI's tool loop does. So
    the hook sees the tool's own answers to this reply in every round."""

    def __init__(self, owui, plugin, chat_id: str | None, user=None):
        self.owui, self.plugin, self.chat_id, self.user = owui, plugin, chat_id, user
        self.tool = owui.tool("excalidraw")
        self.messages: list[dict] = [{"role": "user", "content": "draw"}]
        self.output: list[dict] = []  # the reply's items, as Open-WebUI saves them
        self.read: list[str] = []  # what the model read for each tool result, last round
        self.call_ids: list[str] = []  # each call's id, in the order asked
        # The name the model calls a method by, where Open-WebUI renamed it (a name clash).
        self.names: dict[str, str] = {}
        self._prefix = uuid.uuid4().hex[:8]  # ids differ between two Talks in one chat
        self._start = len(self.messages)  # where the reply starts in `messages`
        self._before = copy.deepcopy(self.messages)  # the messages before the reply, in Open-WebUI

    def say(self, text: str = "and now?") -> list[str]:
        """The user sends another message: the reply before it is over. The request hook runs
        before the model's first call."""
        self.messages.append({"role": "user", "content": text})
        self.output, self._start = [], len(self.messages)
        self._before = copy.deepcopy(self.messages)
        return self.next_round()

    def ask(
        self, *calls: tuple[str, dict], denied: tuple[int, ...] = (), stop: bool = False
    ) -> list[str]:
        """The model asks for `calls` ((method, arguments) pairs) in one round. The tool answers
        each, except the ones at the indexes in `denied`, which the user refuses. Then the next
        round starts, unless `stop`: the user pressed Stop, or the test adds more to the round
        first. Returns what the model reads for these calls in that round."""
        from open_webui.utils.middleware import process_tool_result

        asked, answers = [], []
        for i, (method, args) in enumerate(calls):
            name = self.names.get(method, method)
            call_id = f"call_{self._prefix}_{len(self.call_ids) + 1}"
            self.call_ids.append(call_id)
            asked.append(_call(call_id, name, args, "rejected" if i in denied else "completed"))
            if i in denied:
                text = DENIED
            else:
                answer = self.tool.call(method, chat_id=self.chat_id, user=self.user, **args)
                text, _files, _embeds = self.owui.run(
                    process_tool_result(None, name, answer, "function")
                )
            answers.append(_result(call_id, text))
        self._add(*asked, *answers)
        return [] if stop else self.next_round()[-len(calls) :]

    def call(self, method: str, **args) -> str:
        """The model asks for one call; what it reads in the next round."""
        (result,) = self.ask((method, args))
        return result

    def other_tool(self, name: str, text: str, image: str | None = None) -> None:
        """Another tool's call in the reply, which answered `text`, and `image` (a data URL)."""
        result = _result(name, text)
        if image:
            result["output"].append({"type": "input_image", "image_url": image})
        self._add(_call(name, name, {}, "completed"), result)

    def next_round(self) -> list[str]:
        """The request hook runs before the model's next call. Returns what the model reads for
        every tool result in the chat."""
        first = not self.output
        messages = [*self._before, *self._as_messages(self.output)]
        body = self.plugin.call("request", {"messages": messages}, chat_id=self.chat_id)
        if first:  # the tool loop starts from what the hook made of the chat
            self._before = body["messages"]
        self.read = [m["content"] for m in body["messages"] if m["role"] == "tool"]
        return self.read

    def finish(self, kept: bool = False) -> dict:
        """The reply ends: the outlet gets it as Open-WebUI saved it (the tool's answers in its
        `output`), and what the outlet saves becomes the chat's reply. Returns the outlet's
        body.

        With `kept`, the chat keeps the tool's answers: the browser takes the outlet's reply only
        when its text changed. A temporary chat sends the browser's copy with the next message,
        and a saved chat writes it back when the browser saves its whole history."""
        reply = {"id": "m1", "role": "assistant", "content": "Done.", "output": self.output}
        body = self.plugin.outlet(
            {
                "id": "m1",
                "chat_id": self.chat_id,
                "messages": [*self.messages[: self._start], copy.deepcopy(reply)],
            },
            chat_id=self.chat_id,
        )
        if not kept:
            self.output = body["messages"][-1]["output"]
            self.messages[self._start :] = self._as_messages(self.output)
        return body

    def _add(self, *items: dict) -> None:
        """Items of the reply: Open-WebUI saves them as they come, so Stop keeps them."""
        self.output += items
        self.messages[self._start :] = self._as_messages(self.output)

    @staticmethod
    def _as_messages(output: list[dict]) -> list[dict]:
        """The reply's items as the messages Open-WebUI sends the model."""
        from open_webui.utils.misc import convert_output_to_messages

        return convert_output_to_messages(output, raw=True, flatten_tool_images=True)


def _call(call_id: str, name: str, args: dict, status: str) -> dict:
    return {
        "type": "function_call",
        "call_id": call_id,
        "name": name,
        "arguments": json.dumps(args),
        "status": status,
    }


def _result(call_id: str, text: str) -> dict:
    return {
        "type": "function_call_output",
        "call_id": call_id,
        "output": [{"type": "input_text", "text": text}],
    }


@pytest.fixture
def ada(owui):
    return owui.add_user("Ada")


@pytest.fixture
def talk_in(owui, plugin):
    """Talk in a chat: `talk_in(chat_id, user=None)`."""

    def make(chat_id: str | None, user=None) -> Talk:
        return Talk(owui, plugin, chat_id, user=user)

    return make


@pytest.fixture
def talk(owui, talk_in, ada):
    """A saved chat of Ada's, with the model about to answer her first message."""
    return talk_in(owui.add_chat(ada), user=ada)
