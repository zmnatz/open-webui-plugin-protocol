# Everything the plugin does, it does as the board's owner: their account, their tools.

from __future__ import annotations

from datetime import timedelta
from typing import Any

from owpp.lib import plugin_app

from shared.boards import BoardError


async def owner_of(user_id: str):
    """The user, if they may still run things while they are away: the check Open-WebUI makes
    before each run of an automation."""
    from open_webui.models.config import Config
    from open_webui.utils.access_control import has_permission
    from open_webui.utils.auth import get_verified_user_by_id

    user = await get_verified_user_by_id(user_id)
    if user is None:
        return None
    if user.role != "admin" and not await has_permission(
        user.id, "features.automations", await Config.get("user.permissions")
    ):
        return None
    return user


async def owner_request(user):
    """A request signed in as the owner, as Open-WebUI builds one for an automation. Make a new one
    for each step: its token lasts an hour."""
    from fastapi.security import HTTPAuthorizationCredentials
    from open_webui.models.auths import Auths
    from open_webui.utils.auth import create_token
    from open_webui.utils.subagents import build_internal_request

    auth = await Auths.get_auth_by_id(user.id)
    if auth is None:
        raise BoardError("The board's owner no longer exists.")
    token = create_token(
        data={"id": user.id, "typ": "automation", "session_stamp": auth.session_stamp},
        expires_delta=timedelta(hours=1),
    )
    request = await build_internal_request(plugin_app(), "/api/v1/automations/internal")
    request.state.token = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    request.state.enable_api_keys = False
    return request


async def call_tool(user, source: dict, **arguments: Any) -> Any:
    """One tool that the user has access to, called as them and without a model."""
    from open_webui.utils.oauth import get_system_oauth_token
    from open_webui.utils.tools import call_tool_source

    request = await owner_request(user)
    extra = {
        "__user__": user.model_dump(),
        "__request__": request,
        "__metadata__": {},
        "__event_emitter__": None,
        "__event_call__": None,
        "__oauth_token__": await get_system_oauth_token(request, user),
    }
    return await call_tool_source(request, user, source, arguments, extra, {})


async def call_mcp(user, server: str, tool: str, **arguments: Any) -> Any:
    """One tool of an MCP server that the user is connected to."""
    source = {"type": "mcp", "server_id": server, "name": tool}
    return await call_tool(user, source, **arguments)
