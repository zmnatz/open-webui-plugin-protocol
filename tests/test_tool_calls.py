"""The tool_calls library: a `sandbox: true` tool installs a stub that only answers that each call
is recorded, and the function makes the calls with the real tool.py (docs/libraries.md#tool-calls).
On the real Open-WebUI, through owpp.testing's `Talk`, which runs a chat as Open-WebUI's tool
loop does."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import pytest
from conftest import write_tree

from owpp.stubtool import recorded_answer
from owpp.testing import Harness, Talk

RECORDED = recorded_answer("tally")
NOT_APPLIED = "Not applied: the reply stopped before this call was made."
DENIED = "Tool call denied by the user."

TOOL = '''from pydantic import BaseModel, Field

from owpp.lib import plugin_chat_update

ADDED = []  # what add() added where there is no chat


class Tools:
    class Valves(BaseModel):
        UNIT: str = Field(default="item", description="What is counted.")

    class UserValves(BaseModel):
        NICK: str = Field(default="", description="What to call the user.")

    def __init__(self):
        self.valves = self.Valves()

    async def add(self, n: int, __chat_id__: str | None = None) -> str:
        """Add n to the chat's tally."""
        if __chat_id__ is None:
            ADDED.append(n)
            return f"Added {n} ({len(ADDED)} {self.valves.UNIT}s)"
        tally = await plugin_chat_update(
            __chat_id__, lambda old, _new: [*old, n], "tally", default=[]
        )
        return f"Added {n} ({len(tally)} {self.valves.UNIT}s)"

    async def long(self, size: int) -> str:
        """A result of `size` characters."""
        return "x" * size

    async def whoami(self, __user__: dict, __chat_id__: str | None = None) -> dict:
        """Who calls, in which chat."""
        return {"name": __user__["name"], "nick": __user__["valves"].NICK, "chat": __chat_id__}

    async def fail(self) -> str:
        """Always fails."""
        raise ValueError("no tally today")
'''


def tally_plugin(root: Path) -> Path:
    write_tree(
        root,
        {
            "tally/plugin.yaml": 'protocol: "0.10"\nfunction: {title: Tally, global: true}\n'
            "tool: {id: tally, title: Tally, access: public, sandbox: true, include: [chat_data]}\n",
            "tally/function.py": "from owpp.lib import PluginToolCalls\n\n\n"
            "class Filter(PluginToolCalls):\n    pass\n",
            "tally/tool.py": TOOL,
        },
    )
    return root / "tally"


@pytest.fixture
def owui():
    with Harness() as harness:
        yield harness


@pytest.fixture
def plugin(owui, tmp_path):
    return owui.load(tally_plugin(tmp_path))


@pytest.fixture
def ada(owui):
    return owui.add_user("Ada")


@pytest.fixture
def talk(owui, plugin, ada):
    return Talk(owui, plugin, "tally", owui.add_chat(ada), user=ada)


def tally(owui, chat_id: str) -> list | None:
    return owui.chat(chat_id).meta.get("tally")


def record(owui, chat_id: str) -> dict:
    return owui.chat(chat_id).meta.get("owpp_calls_tally") or {}


# ---- the stub and the real tool -----------------------------------------------------------


def test_the_stub_only_answers_and_the_function_makes_the_call(owui, talk):
    """The installed tool answers that the call is recorded and changes nothing. The function's
    `request` hook makes the call before the model's next call, and the model reads the result."""
    assert owui.tool("tally").call("add", n=1, chat_id=talk.chat_id) == RECORDED
    assert tally(owui, talk.chat_id) is None
    assert talk.call("add", n=1) == "Added 1 (1 items)"
    assert tally(owui, talk.chat_id) == [1]


def test_the_model_is_offered_the_methods_of_tool_py(owui, plugin):
    """The stub keeps each method's name, parameters and docstring, without the `__name__` ones
    Open-WebUI fills in."""
    specs = {s["name"]: s for s in owui.tool("tally").specs}
    assert set(specs) == {"add", "long", "whoami", "fail"}
    assert specs["add"]["description"].strip() == "Add n to the chat's tally."
    assert set(specs["add"]["parameters"]["properties"]) == {"n"}


def test_a_method_gets_the_valves_the_user_and_the_chat(owui, plugin, talk, ada):
    """The real method runs as Open-WebUI runs a tool's: the tool's valves, the user with their
    valves for the tool, and the `__name__` arguments it takes."""
    from open_webui.models.tools import Tools

    owui.run(Tools.update_tool_valves_by_id("tally", {"UNIT": "owl"}))
    owui.run(Tools.update_user_valves_by_id_and_user_id("tally", ada.id, {"NICK": "A"}))
    assert talk.call("add", n=5) == "Added 5 (1 owls)"
    assert json.loads(talk.call("whoami")) == {"name": "Ada", "nick": "A", "chat": talk.chat_id}


def test_a_method_that_raises_gives_the_model_the_error(talk):
    """The error is that call's result; the other calls of the round are still made."""
    failed, added = talk.ask(("fail", {}), ("add", {"n": 1}))
    assert failed == "Error: ValueError: no tally today"
    assert added == "Added 1 (1 items)"


# ---- each call made once -------------------------------------------------------------------


def test_a_call_is_made_once_though_every_round_sees_it(owui, talk):
    """Open-WebUI sends every tool result of the reply again in each round. Each call is made
    once, and the model reads the same result each time."""
    first = talk.call("add", n=1)
    talk.call("add", n=2)
    assert talk.read[0] == first
    assert tally(owui, talk.chat_id) == [1, 2]


def test_calls_of_one_round_are_made_in_the_order_asked(owui, talk):
    assert talk.ask(("add", {"n": 1}), ("add", {"n": 2})) == [
        "Added 1 (1 items)",
        "Added 2 (2 items)",
    ]
    assert tally(owui, talk.chat_id) == [1, 2]


def test_a_call_the_user_denied_is_not_made(owui, talk):
    """With tool approval on, a denied call has no answer from the stub: nothing is made."""
    assert talk.ask(("add", {"n": 1}), denied=(0,)) == [DENIED]
    assert tally(owui, talk.chat_id) is None


def test_a_call_the_reply_stopped_before_is_never_made_later(owui, talk):
    """Stop after the stub answered, before the model's next call: the call was never made. It is
    not made later either (what it would change may have changed since): the model reads that it
    was not applied."""
    talk.ask(("add", {"n": 1}), stop=True)
    (result,) = talk.say()
    assert result.startswith(NOT_APPLIED)
    assert tally(owui, talk.chat_id) is None


def test_a_call_made_before_the_reply_stopped_is_not_made_twice(owui, talk):
    """The saved reply still holds the stub's answers. The next message reads the real results,
    and makes nothing again."""
    first, second = talk.call("add", n=1), talk.call("add", n=2)
    assert talk.say() == [first, second]
    assert tally(owui, talk.chat_id) == [1, 2]


def test_a_reply_the_browser_kept_with_the_stubs_answers_reads_the_real_results(owui, talk):
    """The outlet saves the real results, but the browser keeps its copy with the stub's answers
    and sends it again. The record gives the real results. Ending the reply writes nothing."""
    first = talk.call("add", n=1)
    before = owui.chat(talk.chat_id).meta
    talk.finish(kept=True)
    assert owui.chat(talk.chat_id).meta == before
    assert talk.say() == [first]
    assert tally(owui, talk.chat_id) == [1]


def test_a_call_the_reply_ended_before_is_made_by_the_outlet(owui, talk):
    """When the reply ends before the model's next call, the outlet makes the call and saves its
    result in the reply."""
    talk.ask(("add", {"n": 1}), stop=True)
    body = talk.finish()
    (result,) = [i["output"][0]["text"] for i in body["messages"][-1]["output"] if "output" in i]
    assert result == "Added 1 (1 items)"
    assert tally(owui, talk.chat_id) == [1]


def test_the_outlet_makes_a_call_that_came_over_mcp(owui, plugin, talk):
    """A coding agent's call through Open-WebUI's MCP server saves the stub's answer inside a
    list of text parts. No model call of Open-WebUI follows, so the outlet makes the call."""
    wrapped = json.dumps([{"type": "text", "text": json.dumps(RECORDED)}])
    reply = {
        "id": "reply",
        "role": "assistant",
        "output": [
            {"type": "function_call", "call_id": "c1", "name": "add", "arguments": '{"n": 1}'},
            {
                "type": "function_call_output",
                "call_id": "c1",
                "output": [{"type": "input_text", "text": wrapped}],
            },
        ],
    }
    body = plugin.outlet({"id": "reply", "messages": [reply]}, chat_id=talk.chat_id)
    result = body["messages"][-1]["output"][1]["output"][0]["text"]
    assert tally(owui, talk.chat_id) == [1]
    assert result == "Added 1 (1 items)"


@pytest.mark.parametrize(
    "chat_id",
    [None, "temporary:sid:0b9f3f2e-1c5d-4f5e-9a39-2a8f1c7d3e10", "no-such-chat"],
    ids=["no chat", "temporary", "not saved"],
)
def test_without_a_saved_chat_a_call_is_still_made_once(owui, plugin, chat_id):
    """A chat with no row keeps the record in memory."""
    talk = Talk(owui, plugin, "tally", chat_id)
    first = talk.call("whoami")
    talk.call("long", size=1)
    assert talk.read[0] == first


# ---- which results are the stub's --------------------------------------------------------------


def test_the_library_and_the_stub_agree_on_the_answer(plugin):
    """The bundler writes the stub and the library reads its answer. Both make it the same way, so
    the note cannot drift from the answer that the library looks for."""
    assert plugin.module.plugin_tool_recorded_answer() == recorded_answer("tally")


def test_the_answer_is_matched_on_its_key_and_values_not_its_whole_shape(plugin):
    """The hook finds its calls by the answer's key and values, not by the whole dict. So a word
    added to the answer (the note, or one Open-WebUI appends) cannot stop every call being made:
    that would fail silently, with no call made and no error."""
    is_recorded = plugin.module._tc_is_recorded
    assert is_recorded(json.dumps(RECORDED))
    assert is_recorded(json.dumps({**RECORDED, "added_later": 1}))
    assert not is_recorded(json.dumps({**RECORDED, "tool": "another"}))
    assert not is_recorded(json.dumps({"owpp_call": "failed", "tool": "tally"}))
    assert not is_recorded("a model's own text, not an answer")
    wrapped = [{"type": "text", "text": json.dumps(RECORDED)}]
    assert is_recorded(json.dumps(wrapped))
    assert not is_recorded(json.dumps([{"type": "text", "text": "not an answer"}]))


def test_another_tools_result_that_looks_like_the_answer_is_left_alone(owui, talk):
    text = json.dumps(RECORDED, separators=(",", ":"))
    talk.other_tool("fetch", text)
    assert talk.next_round() == [text]


def test_a_method_open_webui_renamed_is_made_and_saved(owui, talk):
    """On a name clash, Open-WebUI puts the tool id in front of the method's name, once per clash,
    and shortens a name over 64 characters with a hash. The call is made under either name.
    Another tool's method whose name only ends the same is left alone."""
    long = "tally_" * 10 + "add"
    talk.names = {
        "add": "tally_add",
        "long": "my_long",
        "whoami": f"{long[:55]}_{hashlib.sha256(long.encode()).hexdigest()[:8]}",
    }
    added, other, _ = talk.ask(("add", {"n": 1}), ("long", {"size": 1}), ("whoami", {}))
    assert added == "Added 1 (1 items)"
    assert json.loads(other) == RECORDED
    talk.say()
    talk.ask(("add", {"n": 2}), stop=True)
    (saved,) = [i for i in talk.finish()["messages"][-1]["output"] if i.get("output")]
    assert saved["output"][0]["text"] == "Added 2 (2 items)"


def test_the_images_of_a_tool_result_do_not_end_the_reply(owui, talk):
    """Open-WebUI sends tool images to the model in a message as the user. That message is not
    the user's: a call asked for before it is still made."""
    talk.ask(("add", {"n": 1}), stop=True)
    talk.other_tool("camera", "A photo.", image="data:image/png;base64,AAAA")
    assert talk.next_round() == ["Added 1 (1 items)", "A photo."]


def test_a_request_with_no_recorded_call_does_not_read_the_chat(owui, plugin, talk, monkeypatch):
    """The function is global, so its hook runs before every call to the model. Without a recorded
    call it reads and writes nothing."""
    talk.call("add", n=1)
    talk.finish()
    touched = []

    async def spy(*args, **kwargs):
        touched.append(args)

    monkeypatch.setattr(plugin.module, "plugin_chat_read", spy)
    monkeypatch.setattr(plugin.module, "plugin_chat_update", spy)
    body = {"messages": [*talk.messages, {"role": "user", "content": "hi"}]}
    assert plugin.call("request", copy.deepcopy(body), chat_id=talk.chat_id) == body
    assert touched == []


# ---- the record -------------------------------------------------------------------------------


def test_a_long_result_of_an_earlier_reply_is_not_kept_in_full(owui, talk):
    """The record holds each result. Once its reply is over, the next call shortens a long one,
    so the chat does not keep a copy of every large read. The reply that wrote it keeps it."""
    full = talk.call("long", size=5000)
    talk.say()
    talk.call("add", n=1)
    assert talk.read[0] == full
    kept = record(owui, talk.chat_id)[talk.call_ids[0]]
    assert kept.startswith("Result left out")
    assert talk.say()[0] == kept


def test_the_record_keeps_the_last_100_calls(owui, talk):
    """Past 100 calls the oldest goes; a call of the reply being written always stays."""
    for i in range(101):
        talk.call("add", n=i)
        talk.say()
    calls = record(owui, talk.chat_id)
    assert len(calls) == 100
    assert talk.call_ids[0] not in calls and talk.call_ids[100] in calls
