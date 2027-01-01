# The usage limit of a coding agent's account, such as Claude's 5-hour window. Until the window opens
# again, every request fails. So the board's owner has a pause for that agent, which all of their boards
# obey. It is kept next to the boards.

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from owpp.lib import PLUGIN_ID

from shared.boards import BoardError, change_stored, now

LOOK_AGAIN = 3600  # seconds, when the agent does not say when the window opens
LONGEST_PAUSE = 8 * 86400  # seconds: a weekly window, and a day more
LATE = 900  # seconds that a time can be over already, and still mean today
SLACK = 60  # seconds after the time that the agent says: clocks differ

# What Claude Code and Codex say. Not a short "too many requests", which goes away by itself.
SAYS = re.compile(
    r"(?:you['’]ve (?:hit|reached) your\b[^.\n]*\blimit\b"
    r"|you['’]re out of (?:extra )?usage\b"
    r"|claude (?:ai |code )?usage limit reached\b"
    r"|(?:5-hour|session|weekly|usage) limit reached\b)",
    re.IGNORECASE,
)
CLOCK = re.compile(
    r"\bresets?(?: at| on)? (?:(?P<month>[a-z]{3})[a-z]* (?P<day>\d{1,2})(?:,| at)* )?"
    r"(?P<hour>\d{1,2})(?::(?P<minute>\d\d))? ?(?P<half>[ap])m \((?P<zone>[\w/+-]+)\)",
    re.IGNORECASE,
)
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
UNITS = {"d": 86400, "h": 3600, "m": 60}


class UsageLimit(BoardError):
    """The agent's account has no usage left. Nothing is wrong with the work."""


def limit_in(reply: dict) -> str:
    """What the agent said about its usage limit, if that is how the reply ended, or "". Agents also
    write about limits, so in a reply without an error it must be the last line, and start it."""
    error = reply.get("error")
    told = str(error.get("content") or "") if isinstance(error, dict) else str(error or "")
    for line in told.splitlines():
        if found := SAYS.search(line):
            return line[found.start() :].strip()[:300]
    lines = str(reply.get("content") or "").strip().splitlines()
    last = lines[-1].strip() if lines else ""
    return last if len(last) <= 300 and SAYS.match(last) else ""


def opens_at(text: str, at: int) -> int:
    """When the window opens again, in the words of an agent at the moment `at`."""
    if stamp := re.search(r"\|(\d{10})(?:\d{3})?\b", text):
        opens = int(stamp[1])
    elif wait := re.search(r"\bin ((?:\d+ ?[dhm][a-z]*(?:,? and |, ?| )?)+)", text, re.IGNORECASE):
        parts = re.findall(r"(\d+) ?([dhm])", wait[1].lower())
        opens = at + sum(int(count) * UNITS[unit] for count, unit in parts)
    else:
        opens = on_the_clock(text, at) or at + LOOK_AGAIN
    return min(max(opens, at), at + LONGEST_PAUSE) + SLACK


def on_the_clock(text: str, at: int) -> int:
    """The moment that "resets 11am (America/New_York)" or "resets Jan 5, 3:30pm (UTC)" means, or 0."""
    said = CLOCK.search(text)
    if not said:
        return 0
    try:
        today = datetime.fromtimestamp(at, ZoneInfo(said["zone"]))
        hour = int(said["hour"]) % 12 + (12 if said["half"].lower() == "p" else 0)
        when = today.replace(hour=hour, minute=int(said["minute"] or 0), second=0, microsecond=0)
        if said["month"]:
            month = MONTHS.index(said["month"].lower()) + 1
            when = when.replace(month=month, day=int(said["day"]))
            if when < today - timedelta(days=180):  # said in December, about January
                when = when.replace(year=when.year + 1)
        elif when.timestamp() < at - LATE:
            when += timedelta(days=1)
    except (ValueError, OSError, LookupError):  # no such time zone, or no such day
        return 0
    return int(when.timestamp())


def account(model: str) -> str:
    """What shares a limit: an agent on a machine, whatever its model is."""
    return model.rsplit(":", 1)[0]


async def pauses(user_id: str) -> dict[str, dict]:
    """The pauses by account, also those that are over."""
    from open_webui.models.functions import Functions

    stored = await Functions.get_user_valves_by_id_and_user_id(PLUGIN_ID, user_id) or {}
    return stored.get("paused") or {}


async def paused(user_id: str, model: str) -> str:
    """Why no agent with this model can start now, or ""."""
    pause = (await pauses(user_id)).get(account(model))
    if not pause or pause["until"] <= now():
        return ""
    until = datetime.fromtimestamp(pause["until"], UTC).strftime("%Y-%m-%d %H:%M UTC")
    return (
        f"Agents are paused until {until}, because of the usage limit: “{pause['why']}” "
        "To start them now, call resume_agents."
    )


async def pause(user_id: str, model: str, why: str) -> None:
    def change(stored: dict[str, Any]) -> None:
        pause = {"until": opens_at(why, now()), "why": why}
        stored["paused"] = {**(stored.get("paused") or {}), account(model): pause}

    await change_stored(user_id, change)


async def lift(user_id: str, model: str = "", over: bool = False) -> bool:
    """End the pause of the model's agent, or all pauses. With `over`, only those whose window is open
    again. Returns whether there was one."""

    def ends(name: str, pause: dict) -> bool:
        return (not model or name == account(model)) and (not over or pause["until"] <= now())

    if not any(ends(*pause) for pause in (await pauses(user_id)).items()):
        return False

    def change(stored: dict[str, Any]) -> None:
        kept = stored.get("paused") or {}
        stored["paused"] = {name: p for name, p in kept.items() if not ends(name, p)}

    await change_stored(user_id, change)
    return True
