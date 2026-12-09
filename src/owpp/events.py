"""Open-WebUI's lifecycle event names, for checking `@on(...)` in a plugin's code.

The list is not closed: Open-WebUI adds events, and a plugin may handle one this file does not
know. So a name is only refused when it is malformed or looks like a typo of a known one."""

from __future__ import annotations

import ast
import difflib
import re

# Events Open-WebUI renamed (its own table, LEGACY_EVENT_NAMES in open_webui/events.py, as of
# 0.14.0). The old names never fire, so a plugin that names one is refused with the new name.
LEGACY_EVENTS = {
    "config.terminal_servers.updated": "config.machines.updated",
    "auth.signup": "auth.signed_up",
    "auth.login": "auth.logged_in",
    "auth.logout": "auth.logged_out",
    "chat.finished": "chat.response_completed",
    "chat.failed": "chat.response_failed",
    "chat.deleted_all": "chat.all_deleted",
    "channel.message": "channel.message_posted",
    "file.deleted_all": "file.all_deleted",
    "function.enable_started": "function.enabling",
    "function.disable_started": "function.disabling",
    "calendar.alert": "calendar.alert_triggered",
    "feedback.deleted_all": "feedback.all_deleted",
    "notification.test": "notification.test_sent",
    "notification.manual": "notification.sent",
}

_LISTED = (
    "system.startup.completed",
    "function.enabling",
    "function.disabling",
    "function.enabled",
    "function.disabled",
    "function.updated",
    "function.valves_updated",
    "function.deleted",
    "tool.deleted",
    "chat.created",
    "config.banners.updated",
    # Real events whose names are close to a renamed one: not to be taken for its typo.
    "chat.deleted",
    "file.deleted",
    "feedback.deleted",
)
RENAMED_IN = (0, 14, 0)  # the Open-WebUI version that sends the new names
KNOWN_EVENTS = tuple(dict.fromkeys((*_LISTED, *LEGACY_EVENTS.values())))

_SHAPE = re.compile(r"[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+")


def problem_with(name: str) -> str | None:
    """Why `name` cannot be an event name, or None when it is fine or plausibly a newer one."""
    if not _SHAPE.fullmatch(name):
        return (
            f"{name!r} is not an event name (lowercase words joined by dots, like function.updated)"
        )
    if name in KNOWN_EVENTS:
        return None
    if name in LEGACY_EVENTS:
        return (
            f"{name!r} never fires: Open-WebUI renamed it — did you mean {LEGACY_EVENTS[name]!r}?"
        )
    close = difflib.get_close_matches(name, KNOWN_EVENTS, n=1, cutoff=0.85)
    if close:
        return f"{name!r} never fires: did you mean {close[0]!r}?"
    return None


def rename_legacy_events(source: str) -> str:
    """`source` with each string that is exactly an old event name (`LEGACY_EVENTS`) written as
    the new one: in `@on(...)`, in a constant it names, and in a call that sends the event. Only
    whole strings change, so a comment or a longer text that mentions the name is left alone."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return source
    lines = source.split("\n")
    found = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and node.value in LEGACY_EVENTS
        and node.end_lineno == node.lineno
    ]
    # Right to left, so an edit does not move the columns of the ones still to do. A column is a
    # count of UTF-8 bytes.
    for node in sorted(found, key=lambda n: (n.lineno, n.col_offset), reverse=True):
        raw = lines[node.lineno - 1].encode("utf-8")
        literal = raw[node.col_offset : node.end_col_offset].decode("utf-8")
        new = literal.replace(node.value, LEGACY_EVENTS[node.value])
        raw = raw[: node.col_offset] + new.encode("utf-8") + raw[node.end_col_offset :]
        lines[node.lineno - 1] = raw.decode("utf-8")
    return "\n".join(lines)
