# The board's webhook on GitHub, as the GitHub user of the machine's `gh`. GitHub then tells the board
# about a change, at the address that events/webhooks.py answers. Each board has a webhook and a secret
# of its own.

from __future__ import annotations

import logging
import secrets
from urllib.parse import urlsplit

from owpp.lib import PLUGIN_ID

from shared.boards import Board, BoardError, change_board
from shared.machine import Machine

log = logging.getLogger(__name__)

EVENTS = [
    "issues",
    "issue_comment",
    "issue_dependencies",
    "sub_issues",
    "pull_request",
    "pull_request_review",
    "check_suite",
]


def path_of(board: Board) -> str:
    return f"/{PLUGIN_ID}/github/{board.folder_id}"


async def own_hooks(machine: Machine, board: Board) -> list[dict]:
    """The webhooks on GitHub that come to this board, also from an address it had before."""
    found = await machine.read(f"repos/{board.repo}/hooks", per_page=100)
    return [h for h in found if (h["config"].get("url") or "").endswith(path_of(board))]


async def disconnect(user, board: Board) -> None:
    """Remove the webhook from GitHub. From then on, the schedule reads everything again."""
    # First here: whatever GitHub answers, the board must not rely on deliveries any more.
    await change_board(user.id, board.folder_id, hook_secret="", hook_works=False)
    machine = Machine(user, board)
    try:
        for hook in await own_hooks(machine, board):
            await machine.write("DELETE", f"repos/{board.repo}/hooks/{hook['id']}", {})
    except BoardError as e:
        raise BoardError(
            f"GitHub did not let the board change its webhook. The GitHub user of `gh` must be an "
            f"admin of the repository. {e}"
        ) from e


async def connect(user, board: Board, url: str) -> str:
    """Make the webhook, in the place of an earlier one. Returns its address."""
    from open_webui.models.config import Config

    url = (url.strip() or await Config.get("webui.url") or "").rstrip("/")
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise BoardError(
            "Say with url where GitHub reaches this Open-WebUI on the internet. It must start with "
            f"https://, and this is {url or 'empty'}."
        )
    await disconnect(user, board)
    # Kept before GitHub has it: the first delivery can arrive before GitHub's answer does.
    secret = secrets.token_hex(32)
    await change_board(user.id, board.folder_id, hook_secret=secret)
    address = url + path_of(board)
    config = {"url": address, "content_type": "json", "secret": secret, "insecure_ssl": "0"}
    form = {"name": "web", "active": True, "events": EVENTS, "config": config}
    try:
        await Machine(user, board).write("POST", f"repos/{board.repo}/hooks", form)
    except BoardError as e:
        await change_board(user.id, board.folder_id, hook_secret="", hook_works=False)
        raise BoardError(f"GitHub did not make the webhook: {e}") from e
    return address


async def check(user, board: Board) -> None:
    """Whether GitHub's last delivery arrived. If not, the schedule must read everything again, until
    one arrives: only a delivery itself shows that the webhook works. The schedule asks this, and not a
    delivery: at that moment, GitHub can still have the answer to the one before."""
    if not board.hook_works:
        return
    try:
        hooks = await own_hooks(Machine(user, board), board)
    except BoardError:  # `gh` may not read them any more, so nobody knows
        hooks = []
    # No code: GitHub forgets the last delivery after 30 days.
    codes = [(h.get("last_response") or {}).get("code") for h in hooks if h.get("active")]
    if not any(code is None or 200 <= code < 300 for code in codes):
        await change_board(user.id, board.folder_id, hook_works=False)
    await add_events(user, board, hooks)


async def add_events(user, board: Board, hooks: list[dict]) -> None:
    """A webhook from an older version does not report all that the board follows now."""
    for hook in hooks:
        if missing := [event for event in EVENTS if event not in hook["events"]]:
            form = {"events": [*hook["events"], *missing]}
            try:
                await Machine(user, board).write(
                    "PATCH", f"repos/{board.repo}/hooks/{hook['id']}", form
                )
            except BoardError as e:  # the schedule finds the changes later
                log.warning("Banjo: the webhook of %s has no new events: %s", board.repo, e)
