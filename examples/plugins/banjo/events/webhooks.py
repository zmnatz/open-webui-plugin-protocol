# The site of a repository tells the board that something changed: a webhook of the repository
# (shared/hooks.py) sends a request here. The address is open to the internet, so only a request that shows
# the webhook's secret counts.

from __future__ import annotations

import hashlib
import hmac

from fastapi import APIRouter, HTTPException, Request

from owpp.lib import PLUGIN_ID, PluginEvents, on, plugin_mount

from shared.boards import change_board
from shared.steps import board_in, in_review, read_anew, review_waits, wake

LARGEST = 25 * 1024 * 1024  # bytes: no site sends more


async def signed(secret: str, request: Request) -> bool:
    """GitHub and Forgejo sign the request with the secret."""
    signature = request.headers.get("X-Hub-Signature-256") or ""
    if not signature.startswith("sha256="):
        return False
    wanted, size = hmac.new(secret.encode(), digestmod=hashlib.sha256), 0
    async for part in request.stream():
        size += len(part)
        if size > LARGEST:
            raise HTTPException(status_code=413, detail="Too large")
        wanted.update(part)
    return hmac.compare_digest(f"sha256={wanted.hexdigest()}".encode(), signature.encode())


async def with_token(secret: str, request: Request) -> bool:
    """GitLab sends the secret itself."""
    token = request.headers.get("X-Gitlab-Token") or ""
    return hmac.compare_digest(secret.encode(), token.encode())


SENDERS = {"github": signed, "gitlab": with_token, "forgejo": signed}


def is_about_checks(request: Request) -> bool:
    names = ("X-GitHub-Event", "X-Gitlab-Event", "X-Forgejo-Event")
    events = [request.headers.get(name) or "" for name in names]
    return any(e in ("check_suite", "Pipeline Hook") or e[:11] == "action_run_" for e in events)


async def delivered(forge: str, folder_id: str, request: Request) -> dict:
    """A site waits only some seconds for the answer, so the work goes on in the background. What
    changed is not taken from the request: the board reads it, as it does on its schedule."""
    board, user = await board_in(folder_id) or (None, None)
    known = board and board.hook_secret and board.forge == forge
    if not known or not await SENDERS[forge](board.hook_secret, request):
        # One answer for all of these: it does not tell a stranger which boards there are.
        raise HTTPException(status_code=404, detail="Not Found")
    if not board.hook_works:
        await change_board(user.id, folder_id, hook_works=True)
    # Each push to the repository has checks. They concern only the pull requests that wait for them.
    if not is_about_checks(request) or await in_review(board) or await review_waits(board):
        wake(user, board)
    return {"ok": True}


def receiver(forge: str):
    async def receive(folder_id: str, request: Request) -> dict:
        return await delivered(forge, folder_id, request)

    return receive


class Webhooks(PluginEvents):
    @on(
        "system.startup.completed",
        "function.enabling",
        "function.updated",
        "function.valves_updated",
        own=True,
    )
    async def listen(self, app):
        """Mounting again replaces the earlier route, which has the old code. The sync that comes
        after this one reads everything: a person who saves the valves wants to see what they do."""
        read_anew()
        if app is None:
            return
        for forge in SENDERS:
            router, prefix = APIRouter(), f"/{PLUGIN_ID}/{forge}"
            router.add_api_route(
                f"{prefix}/{{folder_id}}",
                receiver(forge),
                methods=["POST"],
                status_code=202,
                include_in_schema=False,
            )
            plugin_mount(app, router, prefix, name=forge, access="public")
