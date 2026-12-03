"""Shared by Excalidraw's tests: a user, and `Talk`, a chat in which the model calls the tool as
Open-WebUI runs it. The tests get Talk through the `talk` and `talk_in` fixtures: owpp test
imports test files with --import-mode=importlib, where they cannot import this module."""

import copy
import json
import uuid

import pytest

RECT = {"type": "rectangle", "id": "a", "x": 0, "y": 0, "width": 160, "height": 80}
# What the tool answers for every call: the function makes the call (tool.py, shared.py).
PENDING = {"excalidraw_call": "pending"}
DENIED = "Tool call denied by the user."


class Talk:
    """A chat as Open-WebUI runs it with the Excalidraw tool. The model asks for calls, the tool
    answers each (in the tool sandbox, or not), and the function's `request` hook runs before
    each call to the model.

    `messages` is the saved chat: the tool's own answers, until the outlet saves the real
    results. A reply's rounds share one list of messages, made from the saved chat when the user
    sends a message, as Open-WebUI's tool loop does: what the hook changed in a round is still
    changed in the next."""

    def __init__(self, owui, plugin, chat_id: str | None, user=None):
        self.owui, self.plugin, self.chat_id, self.user = owui, plugin, chat_id, user
        self.tool = owui.tool("excalidraw")
        self.messages: list[dict] = [{"role": "user", "content": "draw"}]
        self.read: list[str] = []  # what the model read for each tool result, last round
        self.call_ids: list[str] = []  # each call's id, in the order asked
        self._prefix = uuid.uuid4().hex[:8]  # ids differ between two Talks in one chat
        self._request = copy.deepcopy(self.messages)  # the reply's messages, in Open-WebUI

    def say(self, text: str = "and now?") -> list[str]:
        """The user sends another message: the reply before it is over. The request hook runs
        before the model's first call."""
        self.messages.append({"role": "user", "content": text})
        self._request = copy.deepcopy(self.messages)
        return self.next_round()

    def ask(
        self, *calls: tuple[str, dict], denied: tuple[int, ...] = (), stop: bool = False
    ) -> list[str]:
        """The model asks for `calls` ((method, arguments) pairs) in one round. The tool answers
        each, except the ones at the indexes in `denied`, which the user refuses. Then the next
        round starts, unless the user presses Stop (`stop`). Returns what the model reads for
        these calls in that round."""
        asked, answers = [], []
        for i, (method, args) in enumerate(calls):
            call_id = f"call_{self._prefix}_{len(self.call_ids) + 1}"
            self.call_ids.append(call_id)
            asked.append(
                {
                    "id": call_id,
                    "type": "function",
                    "function": {"name": method, "arguments": json.dumps(args)},
                }
            )
            if i in denied:
                content = DENIED
            else:
                answer = self.tool.call(method, chat_id=self.chat_id, user=self.user, **args)
                content = json.dumps(answer, separators=(",", ":"))  # as Open-WebUI writes it
            answers.append({"role": "tool", "tool_call_id": call_id, "content": content})
        turn = [{"role": "assistant", "content": None, "tool_calls": asked}, *answers]
        self.messages += turn
        self._request += copy.deepcopy(turn)
        return [] if stop else self.next_round()[-len(calls) :]

    def call(self, method: str, **args) -> str:
        """The model asks for one call; what it reads in the next round."""
        (result,) = self.ask((method, args))
        return result

    def append(self, *messages: dict) -> None:
        """Messages another tool added to the reply, saved and in the request alike."""
        self.messages += messages
        self._request += copy.deepcopy(list(messages))

    def next_round(self) -> list[str]:
        """The request hook runs before the model's next call. Returns what the model reads for
        every tool result in the chat."""
        body = self.plugin.call("request", {"messages": self._request}, chat_id=self.chat_id)
        self.read = [m["content"] for m in body["messages"] if m["role"] == "tool"]
        return self.read

    def finish(self) -> dict:
        """The reply ends: the outlet gets it as Open-WebUI saved it (the tool's answers in its
        `output`), and what the outlet saves becomes the chat's tool results. Returns the
        outlet's body."""
        start = max(i for i, m in enumerate(self.messages) if m["role"] == "user") + 1
        output = []
        for m in self.messages[start:]:
            for asked in m.get("tool_calls") or []:
                output.append(
                    {
                        "type": "function_call",
                        "call_id": asked["id"],
                        "name": asked["function"]["name"],
                        "arguments": asked["function"]["arguments"],
                    }
                )
            if m["role"] == "tool":
                text = [{"type": "input_text", "text": m["content"]}]
                output.append(
                    {"type": "function_call_output", "call_id": m["tool_call_id"], "output": text}
                )
        reply = {"id": "m1", "role": "assistant", "content": "Done.", "output": output}
        body = self.plugin.outlet(
            {"id": "m1", "chat_id": self.chat_id, "messages": [*self.messages[:start], reply]},
            chat_id=self.chat_id,
        )
        saved = {
            item["call_id"]: "".join(p["text"] for p in item["output"])
            for item in body["messages"][-1]["output"]
            if item["type"] == "function_call_output"
        }
        for m in self.messages:
            if m["role"] == "tool" and m["tool_call_id"] in saved:
                m["content"] = saved[m["tool_call_id"]]
        return body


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
