# GitHub tells the board that something changed: a webhook of the repository (shared/hooks.py) sends a
# request here. The address is open to the internet, so only a request with GitHub's signature counts.

from __future__ import annotations

import hashlib
import hmac

from fastapi import APIRouter, HTTPException, Request

from owpp.lib import PLUGIN_ID, PluginEvents, on, plugin_mount

from shared.boards import change_board
from shared.steps import board_in, in_review, read_anew, review_waits, wake

LARGEST = 25 * 1024 * 1024  # bytes: GitHub sends no more


async def delivered(folder_id: str, request: Request) -> dict:
    """GitHub waits only ten seconds for the answer, so the work goes on in the background. What
    changed is not taken from the request: the board reads it, as it does on its schedule."""
    signature = request.headers.get("X-Hub-Signature-256") or ""
    found = await board_in(folder_id) if signature.startswith("sha256=") else None
    # One answer for all of these: it does not tell a stranger which boards there are.
    unknown = HTTPException(status_code=404, detail="Not Found")
    if not found or not found[0].hook_secret:
        raise unknown
    board, user = found
    signed, size = hmac.new(board.hook_secret.encode(), digestmod=hashlib.sha256), 0
    async for part in request.stream():
        size += len(part)
        if size > LARGEST:
            raise HTTPException(status_code=413, detail="Too large")
        signed.update(part)
    if not hmac.compare_digest(f"sha256={signed.hexdigest()}".encode(), signature.encode()):
        raise unknown
    if not board.hook_works:
        await change_board(user.id, folder_id, hook_works=True)
    # Each push to the repository has checks. They concern only the pull requests that wait for them.
    checks = request.headers.get("X-GitHub-Event") == "check_suite"
    if not checks or await in_review(board) or await review_waits(board):
        wake(user, board)
    return {"ok": True}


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
        router, prefix = APIRouter(), f"/{PLUGIN_ID}/github"
        router.add_api_route(
            f"{prefix}/{{folder_id}}",
            delivered,
            methods=["POST"],
            status_code=202,
            include_in_schema=False,
        )
        plugin_mount(app, router, prefix, name="github", access="public")
