# Plugin tool calls library (docs/libraries.md), turned on by `sandbox: true` under `tool:`.
# The tool Open-WebUI installs is a stub that the bundler writes from tool.py: each method only
# answers that its call is recorded, so it loads in Open-WebUI's tool sandbox. The function makes
# the calls with the real tool.py, in the server process: plugin_tool_calls() in its `request`
# hook, before each call to the model, and plugin_tool_results() in its outlet. A record of the
# calls made, under the chat's metadata, keeps each call from being made twice.

import asyncio as _asyncio
import hashlib as _hashlib
import inspect as _inspect
import json as _json
import logging as _logging
import re as _re
import sys as _sys
import types as _types

from .plugin_chat_data import ChatNotSaved, plugin_chat_read, plugin_chat_update

__TOOL_CALLS_DATA__ = '{"tool": "", "code": ""}'  # for imports; the bundler drops it
_TOOL_CALLS = _json.loads(__TOOL_CALLS_DATA__)

# How many calls the record of a chat keeps (the calls of the reply being written are kept too).
_TC_KEPT = 100
# A result longer than this is not kept in full once its reply is over (_tc_kept).
_TC_KEPT_CHARS = 2000
_TC_NOT_APPLIED = (
    "Not applied: the reply stopped before this call was made. Ask again if it is still wanted."
)
# The note in the stub's answer. A model reads a queue word such as "pending" as "not done yet":
# it sends the call again, and a repeat makes the change twice. "recorded" says the call is kept.
_TC_RECORDED_NOTE = (
    "The function makes this call before you read the result."
    " Do not make this call again: it is recorded."
    " A read asked before your changes shows the state before them."
)
# The message Open-WebUI adds after tool results that hold images: not the user's. Its start, as
# Open-WebUI writes it.
_TC_IMAGES_NOTE = "Here are the images from the tool results above."
# More clashes on one name than a chat has tools (_tc_names).
_TC_MAX_CLASHES = 8

_tc_log = _logging.getLogger(__name__)


def plugin_tool_recorded_answer() -> dict:
    """What every method of the stub tool answers: the call is recorded, and the function makes it."""
    return {
        "owpp_call": "recorded",
        "tool": _TOOL_CALLS["tool"],
        "note": _TC_RECORDED_NOTE,
    }


def _tc_state() -> _types.ModuleType:
    """The real tool's module and instance, the locks, and the record of calls in chats that
    have no row. Kept in sys.modules so a reload of the function keeps the locks."""
    name = f"_plugin_tool_calls_{_TOOL_CALLS['tool']}"
    state = _sys.modules.get(name)
    if state is None:
        state = _types.ModuleType(name)
        state.code, state.module, state.instance, state.locks, state.memory = None, None, None, {}, {}
        _sys.modules[name] = state
    return state


def _tc_tools():
    """The real tool's Tools instance, made once from its code (a new deploy makes it again).
    Its module is named as Open-WebUI names a tool's, so its libraries know the tool id."""
    state = _tc_state()
    if state.code != _TOOL_CALLS["code"]:
        suffix = _hashlib.sha256(b"owpp tool calls").hexdigest()[:32]
        module = _types.ModuleType(f"tool_{_TOOL_CALLS['tool']}_{suffix}")
        _sys.modules[module.__name__] = module
        exec(compile(_TOOL_CALLS["code"], f"<tool {_TOOL_CALLS['tool']}>", "exec"), module.__dict__)
        state.code, state.module, state.instance = _TOOL_CALLS["code"], module, module.Tools()
    return state.instance


def _tc_methods() -> list[str]:
    tools = _tc_tools()
    return [
        name
        for name, value in _inspect.getmembers(type(tools), callable)
        if not name.startswith("_") and name not in ("Valves", "UserValves")
    ]


def _tc_names() -> dict:
    """Each name Open-WebUI can give the model for one of the tool's methods, with the method.

    When an earlier tool of the chat has the name, Open-WebUI puts the tool id in front, once
    per clash (utils/tools.py): "<tool>_<method>". It shortens a name over 64 characters to its
    first 55, "_" and the first 8 hex of its sha256 (utils/middleware.py)."""
    names = {}
    for method in _tc_methods():
        for clashes in range(_TC_MAX_CLASHES + 1):
            name = f"{_TOOL_CALLS['tool']}_" * clashes + method
            if len(name) > 64:
                name = f"{name[:55]}_{_hashlib.sha256(name.encode()).hexdigest()[:8]}"
            names[name] = method
    return names


def _tc_text(value) -> str:
    """Content and output fields are either a string or a list of {"text": ...} parts."""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in value)
    return ""


def _tc_is_recorded(content) -> bool:
    """Whether a tool result is the stub's answer (Open-WebUI may append context after it).
    A coding agent's MCP call wraps the answer as `[{"type": "text", "text": "<the answer>"}]`.

    Matched on the answer's key and its values, not on the whole dict, so a word added to the
    answer (the note, or one Open-WebUI appends) does not stop every call being made."""
    text = _tc_text(content)
    start = text.find("{")
    if start == -1:
        return False
    try:
        answer = _json.JSONDecoder().raw_decode(text, start)[0]
    except ValueError:
        return False
    if isinstance(answer, dict) and answer.get("type") == "text":
        return _tc_is_recorded(answer.get("text"))
    return (
        isinstance(answer, dict)
        and answer.get("owpp_call") == "recorded"
        and answer.get("tool") == _TOOL_CALLS["tool"]
    )


def _tc_arguments(text) -> dict:
    """A tool call's arguments: JSON text in a request, sometimes already a dict."""
    if isinstance(text, dict):
        return text
    try:
        args = _json.loads(text or "{}")
    except ValueError:
        return {}
    return args if isinstance(args, dict) else {}


def _tc_key() -> str:
    """The key of the record under the chat's metadata (a plain identifier, 64 characters at most)."""
    key = f"owpp_calls_{_TOOL_CALLS['tool']}"
    if len(key) > 64 or not _re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
        key = f"owpp_calls_{_hashlib.sha256(_TOOL_CALLS['tool'].encode()).hexdigest()[:32]}"
    return key


def _tc_calls(messages: list) -> list:
    """The recorded calls in a request's messages, in order: (call id, name, method, arguments,
    current). `current`: the call is in the reply being written, after the last user message."""
    last_user = max(
        (
            i
            for i, m in enumerate(messages)
            if m.get("role") == "user" and not _tc_text(m.get("content")).startswith(_TC_IMAGES_NOTE)
        ),
        default=-1,
    )
    asked = {
        call.get("id"): call.get("function") or {}
        for m in messages
        if m.get("role") == "assistant"
        for call in m.get("tool_calls") or []
    }
    names = None
    calls = []
    for i, m in enumerate(messages):
        if m.get("role") != "tool" or not _tc_is_recorded(m.get("content")):
            continue
        function = asked.get(m.get("tool_call_id")) or {}
        names = names if names is not None else _tc_names()
        method = names.get(function.get("name"))
        if method:
            args = _tc_arguments(function.get("arguments"))
            calls.append((m["tool_call_id"], function["name"], method, args, i > last_user))
    return calls


def _tc_kept(result: str) -> str:
    """A recorded result once its reply is over: a long one gives way to a note, so the record
    does not keep a copy of every large read."""
    if len(result) <= _TC_KEPT_CHARS:
        return result
    return (
        "Result left out: it was made in an earlier reply and was long. "
        "Call the method again to see it now."
    )


async def _tc_result(name: str, result, extras: dict) -> str:
    """The text the model reads for a method's return value, as Open-WebUI makes it for a tool
    (process_tool_result). Files and embeds are not kept: the stub's answer came first."""
    try:
        from open_webui.utils.middleware import process_tool_result

        text, _files, _embeds = await process_tool_result(
            extras.get("__request__"),
            name,
            result,
            "function",
            extras.get("__metadata__"),
            None,
        )
        return text if isinstance(text, str) else _json.dumps(text, default=str)
    except Exception:
        if isinstance(result, str):
            return result
        return _json.dumps(result, ensure_ascii=False, default=str)


async def _tc_run(name: str, method: str, args: dict, extras: dict) -> str:
    """Call the real tool's method as Open-WebUI calls a tool's: its valves and the user's valves
    applied, and the `__name__` arguments it takes."""
    tools = _tc_tools()
    tool_id = _TOOL_CALLS["tool"]
    user = dict(extras.get("__user__") or {})
    try:
        from open_webui.models.tools import Tools as _OwuiTools

        if hasattr(tools, "Valves"):
            tools.valves = tools.Valves(**(await _OwuiTools.get_tool_valves_by_id(tool_id) or {}))
        if hasattr(tools, "UserValves") and user.get("id"):
            stored = await _OwuiTools.get_user_valves_by_id_and_user_id(tool_id, user["id"])
            user["valves"] = tools.UserValves(**(stored or {}))
    except ImportError:  # outside Open-WebUI
        pass
    except Exception:
        _tc_log.warning("tool_calls: could not read the valves of %s", tool_id, exc_info=True)
    fn = getattr(tools, method)
    given = {**extras, "__id__": tool_id, "__user__": user}
    taken = {k: v for k, v in given.items() if k in _inspect.signature(fn).parameters}
    try:
        result = fn(**args, **taken)
        if _inspect.isawaitable(result):
            result = await result
    except Exception as e:
        _tc_log.warning("tool_calls: %s.%s failed", tool_id, method, exc_info=True)
        return f"Error: {type(e).__name__}: {e}"
    return await _tc_result(name, result, extras)


async def _tc_record(chat_id) -> tuple[dict, bool]:
    """The record of calls made in the chat, and whether it is in the chat (else in memory)."""
    if chat_id:
        try:
            stored = await plugin_chat_read(chat_id, _tc_key())
            return (stored if isinstance(stored, dict) else {}), True
        except ChatNotSaved:
            pass
    return _tc_state().memory, False


async def _tc_save(chat_id, made: dict, current: set, in_chat: bool) -> None:
    """Add the calls made to the record. It keeps the last _TC_KEPT, and every call of the
    reply being written; the results of earlier replies are shortened (_tc_kept)."""

    def merge(stored, _is_new: bool) -> dict:
        record = {**(stored if isinstance(stored, dict) else {}), **made}
        old = [i for i in record if i not in current]
        gone = set(old[: max(0, len(record) - _TC_KEPT)])
        return {i: r if i in current else _tc_kept(r) for i, r in record.items() if i not in gone}

    if in_chat:
        try:
            await plugin_chat_update(chat_id, merge, _tc_key())
            return
        except ChatNotSaved:
            pass
    state = _tc_state()
    state.memory = merge(state.memory, False)


async def _tc_make(chat_id, calls: list, extras: dict) -> dict:
    """Make the recorded calls, in order, and return the result the model reads for each, by call
    id. A call already made gets the result recorded then. A call of an earlier reply that was
    never made (the user pressed Stop first) is not made now. The record outlives the reply: the
    browser keeps its copy of a reply with the stub's answers, and sends it again."""
    extras = {**extras, "__chat_id__": chat_id}  # an outlet is not given it
    locks = _tc_state().locks
    lock = locks.get(chat_id)
    if lock is None:
        lock = locks[chat_id] = _asyncio.Lock()
    async with lock:
        record, in_chat = await _tc_record(chat_id)
        results, made = {}, {}
        for call_id, name, method, args, current in calls:
            if call_id in record:
                results[call_id] = record[call_id]
            elif call_id in made:
                results[call_id] = made[call_id]
            elif not current:
                results[call_id] = _TC_NOT_APPLIED
            else:
                results[call_id] = made[call_id] = await _tc_run(name, method, args, extras)
        if made:
            current = {c[0] for c in calls if c[4]}
            await _tc_save(chat_id, made, current, in_chat)
    return results


def _tc_chat_id(body: dict, extras: dict):
    return (
        extras.get("__chat_id__")
        or (extras.get("__metadata__") or {}).get("chat_id")
        or body.get("chat_id")
    )


async def plugin_tool_calls(body: dict, **extras) -> dict:
    """For the function's `request` hook: make the calls the stub tool answered as recorded, and
    give the model their real results. `extras` are the `__name__` arguments the hook got; the
    tool's methods get those they take."""
    messages = body.get("messages") or []
    calls = _tc_calls(messages)
    if not calls:
        return body
    results = await _tc_make(_tc_chat_id(body, extras), calls, extras)
    for m in messages:
        if m.get("role") == "tool" and m.get("tool_call_id") in results:
            m["content"] = results[m["tool_call_id"]]
    return body


def _tc_reply(body: dict):
    """The assistant message an outlet run is for."""
    messages = body.get("messages") or []
    target = body.get("id")
    for m in reversed(messages):
        if target and m.get("id") == target:
            return m
    for m in reversed(messages):
        if m.get("role") == "assistant":
            return m
    return None


async def plugin_tool_results(body: dict, **extras) -> dict:
    """For the function's outlet: put the real result of each call in the finished reply in place
    of the stub's answer, so the chat shows it and later requests send it. A call the reply
    ended before making is made now."""
    reply = _tc_reply(body)
    output = (reply or {}).get("output") or []
    asked = {i.get("call_id"): i for i in output if i.get("type") == "function_call"}
    waiting, names = [], None
    for item in output:
        if item.get("type") != "function_call_output" or not _tc_is_recorded(item.get("output")):
            continue
        call = asked.get(item.get("call_id")) or {}
        names = names if names is not None else _tc_names()
        method = names.get(call.get("name"))
        if method:
            args = _tc_arguments(call.get("arguments"))
            waiting.append((item, (item["call_id"], call["name"], method, args, True)))
    if not waiting:
        return body
    results = await _tc_make(_tc_chat_id(body, extras), [c for _, c in waiting], extras)
    for item, _ in waiting:
        text = results[item["call_id"]]
        old = item.get("output")
        item["output"] = [{"type": "input_text", "text": text}] if isinstance(old, list) else text
    return body


class PluginToolCalls:
    """A Filter that makes its plugin's tool calls: `class Filter(PluginToolCalls)`. A Filter
    that has its own `request` or `outlet` calls plugin_tool_calls() or plugin_tool_results()
    in it instead."""

    async def request(
        self,
        body: dict,
        __user__=None,
        __metadata__=None,
        __request__=None,
        __model__=None,
        __event_emitter__=None,
        __event_call__=None,
        __oauth_token__=None,
        __chat_id__=None,
        __message_id__=None,
    ) -> dict:
        return await plugin_tool_calls(
            body,
            __user__=__user__,
            __metadata__=__metadata__,
            __request__=__request__,
            __model__=__model__,
            __event_emitter__=__event_emitter__,
            __event_call__=__event_call__,
            __oauth_token__=__oauth_token__,
            __chat_id__=__chat_id__,
            __message_id__=__message_id__,
        )

    async def outlet(
        self,
        body: dict,
        __user__=None,
        __metadata__=None,
        __request__=None,
        __model__=None,
        __event_emitter__=None,
        __event_call__=None,
    ) -> dict:
        return await plugin_tool_results(
            body,
            __user__=__user__,
            __metadata__=__metadata__,
            __request__=__request__,
            __model__=__model__,
            __event_emitter__=__event_emitter__,
            __event_call__=__event_call__,
        )


# end plugin tool calls library
