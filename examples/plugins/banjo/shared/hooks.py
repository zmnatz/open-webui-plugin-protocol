# The board's webhook on the site of its repository, as the user of the site's command-line tool. The site
# then tells the board about a change, at the address that events/webhooks.py answers. Each board has a
# webhook and a secret of its own.

from __future__ import annotations

import logging
import secrets
from urllib.parse import urlsplit

from owpp.lib import PLUGIN_ID

from shared.boards import Board, BoardError, change_board
from shared.forge import Hook
from shared.forges import forge_of

log = logging.getLogger(__name__)


def path_of(board: Board) -> str:
    return f"/{PLUGIN_ID}/{board.forge}/{board.folder_id}"


async def own_hooks(user, board: Board) -> list[Hook]:
    """The webhooks on the site that come to this board, also from an address it had before."""
    found = await forge_of(user, board).hooks()
    return [hook for hook in found if hook.url.endswith(path_of(board))]


async def disconnect(user, board: Board) -> None:
    """Remove the webhook. From then on, the schedule reads everything again."""
    # First here: whatever the site answers, the board must not rely on deliveries any more.
    await change_board(user.id, board.folder_id, hook_secret="", hook_works=False)
    try:
        for hook in await own_hooks(user, board):
            await forge_of(user, board).remove_hook(hook.id)
    except BoardError as e:
        site = board.site
        raise BoardError(
            f"{site.title} did not let the board change its webhook. The {site.title} user of "
            f"`{site.cli}` must be an admin of the repository. {e}"
        ) from e


async def connect(user, board: Board, url: str) -> str:
    """Make the webhook, in the place of an earlier one. Returns its address."""
    from open_webui.models.config import Config

    url = (url.strip() or await Config.get("webui.url") or "").rstrip("/")
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise BoardError(
            f"Say with url where {board.site.title} reaches this Open-WebUI. It must start with "
            f"https://, and this is {url or 'empty'}."
        )
    await disconnect(user, board)
    # Kept before the site has it: the first delivery can arrive before the answer does.
    secret = secrets.token_hex(32)
    await change_board(user.id, board.folder_id, hook_secret=secret)
    address = url + path_of(board)
    try:
        await forge_of(user, board).add_hook(address, secret)
    except BoardError as e:
        await change_board(user.id, board.folder_id, hook_secret="", hook_works=False)
        raise BoardError(f"{board.site.title} did not make the webhook: {e}") from e
    return address


async def check(user, board: Board) -> None:
    """Whether the last delivery arrived, as far as the site says it. If not, the schedule must read
    everything again, until one arrives: only a delivery itself shows that the webhook works. The schedule
    asks this, and not a delivery: at that moment, the site can still have the answer to the one before."""
    if not board.hook_works:
        return
    try:
        hooks = await own_hooks(user, board)
    except BoardError:  # the tool may not read them any more, so nobody knows
        hooks = []
    if not any(hook.works is not False for hook in hooks):
        await change_board(user.id, board.folder_id, hook_works=False)
    for hook in hooks:
        try:
            await forge_of(user, board).renew_hook(hook)
        except BoardError as e:  # the schedule finds the changes later
            log.warning("Banjo: the webhook of %s has no new events: %s", board.repo, e)
