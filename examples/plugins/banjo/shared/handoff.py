# Work that is too long for one chat. The agent ends a chat with a handoff, and the next chat of the task
# goes on from it, in the same worktree: one chat at a time, one issue and one pull request.

from __future__ import annotations

from typing import Any

from shared.agent import in_its_place, last_block, last_reply
from shared.boards import DATA_KEY, BoardError, Ticket, ref
from shared.cards import note

CHATS = 6  # how many chats work on an issue, one after the other, before a person must look at it

# It comes before the instructions, which say what it is.
SO_FAR = """\
**Chat {count} for {ref}.** It goes on with the work of these chats, the oldest first:

{chats}

## Handoff: {title}

{text}

"""


class TooLarge(BoardError):
    """The agent recommends to break the issue down, or to decide more about it, before the work."""


async def open_end(chat_id: str | None) -> tuple[str, str]:
    """How the chat's last reply ends when its agent did not finish: `too_large` or `handoff`, and the
    id of the reply. Both are empty when the work is finished, or when the agent asks something first."""
    reply = await last_reply(chat_id)
    text = reply.get("content") or ""
    if last_block(text, "pull_request") or last_block(text, "question"):
        return "", ""
    kind = next((kind for kind in ("too_large", "handoff") if last_block(text, kind)), "")
    return kind, reply["id"] if kind else ""


async def why_too_large(chat_id: str) -> str:
    """What the agent recommends for an issue that is too large."""
    _, text = last_block((await last_reply(chat_id)).get("content") or "", "too_large") or ("", "")
    return text[:4000] or "The issue is too large. Its chat says more."  # the task keeps it


async def hand_off(user, task: Any) -> tuple[list[dict], str]:
    """The chats that worked on the issue, with the one that ends now, and the text of its handoff.
    Refuses when there were too many."""
    kept = (await note(user, task.id)).data[DATA_KEY]  # as it is now
    reply = await last_reply(kept["chat"])
    title, text = last_block(reply.get("content") or "", "handoff") or ("", "")
    title = title.removeprefix("Handoff:").strip() or "the next step"
    chats = [*(kept.get("handoffs") or []), {"chat": kept["chat"], "title": title}]
    if len(chats) >= CHATS:
        raise BoardError(f"The work was not done after {CHATS} chats. What is left: {title}")
    return chats, text


def so_far(issue: Ticket, chats: list[dict], text: str) -> str:
    """What the next chat starts with: the links to the earlier ones, and the last handoff."""
    links = (f"{n}. [Chat {n}](/c/{c['chat']}): {c['title']}" for n, c in enumerate(chats, 1))
    return SO_FAR.format(
        count=len(chats) + 1,
        ref=ref(issue),
        chats=in_its_place("\n".join(links)),
        title=in_its_place(chats[-1]["title"]),
        text=in_its_place(text),
    )
