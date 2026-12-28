"""Tools that let any LLM agent with "Device control" use Portal screens."""

from __future__ import annotations

from typing import Any

import probatio
from homeassistant.components.llm import LLMTools
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.llm import (
    LLM_API_ASSIST,
    LLMContext,
    Tool,
    ToolAnnotations,
    ToolInput,
    ToolResult,
)

from . import PortalConfigEntry, PortalData, pages
from .const import DOMAIN, MESSAGE_SECONDS
from .dashboards import Dashboard
from .screens import area_name, find_entities, find_viewer, viewer_place

_SCREEN = probatio.Optional(
    "screen",
    description="Screen name or area. Leave out to use the one in the same room.",
)
_NAME = probatio.Required("name", description="Dashboard name")
_CHANGES = ToolAnnotations(destructive=True, idempotent=True, open_world=False)


class PortalTool(Tool):
    """A tool that reports problems to the model instead of failing."""

    integration = DOMAIN
    annotations = _CHANGES

    def __init__(self, data: PortalData) -> None:
        """Initialize the tool."""
        self.coordinator = data.coordinator
        self.manager = data.manager

    async def async_call(
        self, hass: HomeAssistant, tool_input: ToolInput, llm_context: LLMContext
    ) -> ToolResult:
        """Check the arguments and run the tool."""
        try:
            # Models send null for what they mean to leave out.
            args = self.parameters(
                {k: v for k, v in tool_input.tool_args.items() if v not in (None, "")}
            )
            return ToolResult(data=await self._async_run(hass, args, llm_context))
        except (HomeAssistantError, probatio.Invalid) as err:
            return ToolResult(data={"error": str(err)}, error=True)

    async def _async_run(
        self, hass: HomeAssistant, args: dict[str, Any], context: LLMContext
    ) -> dict[str, Any]:
        raise NotImplementedError

    def _dashboard(self, name: str) -> Dashboard:
        if dashboard := self.manager.find(name):
            return dashboard
        names = ", ".join(d.name for d in self.manager.dashboards.values()) or "none"
        raise HomeAssistantError(f"No dashboard '{name}'. Saved dashboards: {names}")

    async def _async_save_and_show(
        self,
        hass: HomeAssistant,
        dashboard: Dashboard,
        args: dict[str, Any],
        context: LLMContext,
    ) -> dict[str, Any]:
        # Find the screen first, so that a wrong name saves nothing.
        viewer = find_viewer(hass, self.coordinator, args.get("screen"), context.device_id)
        replaced = await self.manager.async_save(dashboard, [viewer.id])
        return {
            "dashboard": dashboard.name,
            "screen": viewer_place(self.coordinator, viewer)[0],
            "screen_connected": viewer.connected,
            "replaced_existing": replaced,
        }


class ListScreensTool(PortalTool):
    """List screens and dashboards."""

    name = f"{DOMAIN}__list_screens"
    title = "List screens"
    description = "Lists the Portal screens, what they show, and the saved dashboards."
    annotations = ToolAnnotations(
        read_only=True, destructive=False, idempotent=True, open_world=False
    )

    async def _async_run(
        self, hass: HomeAssistant, args: dict[str, Any], context: LLMContext
    ) -> dict[str, Any]:
        screens = []
        for viewer in self.coordinator.data.values():
            name, area = viewer_place(self.coordinator, viewer)
            showing = self.manager.showing(viewer.id)
            screens.append(
                {
                    "name": name,
                    "area": area_name(hass, area),
                    "connected": viewer.connected,
                    "width": viewer.width,
                    "height": viewer.height,
                    "dashboard": showing.name if showing else None,
                }
            )
        return {
            "screens": screens,
            "saved_dashboards": [d.name for d in self.manager.dashboards.values()],
        }


class MakeDashboardTool(PortalTool):
    """Make a dashboard in the built-in layout."""

    name = f"{DOMAIN}__make_dashboard"
    title = "Make dashboard"
    description = (
        "Makes a dashboard with a large live tile for each entity, saves it and shows "
        "it on a screen. Use this unless the user wants a particular design. The same "
        "name replaces a dashboard, so to change one, send all of its entities again."
    )
    parameters = probatio.Schema(
        {
            _NAME: cv.string,
            probatio.Required(
                "entities", description="Names of the entities to show, in order"
            ): probatio.All([cv.string], probatio.Length(min=1, max=24)),
            probatio.Optional("note", description="Text above the tiles"): cv.string,
            probatio.Optional("clock", description="Show the time"): cv.boolean,
            _SCREEN: cv.string,
        }
    )

    async def _async_run(
        self, hass: HomeAssistant, args: dict[str, Any], context: LLMContext
    ) -> dict[str, Any]:
        dashboard = Dashboard(
            name=args["name"],
            entities=find_entities(hass, args["entities"], context.assistant),
            note=args.get("note"),
            clock=args.get("clock", True),
            assistant=context.assistant,
        )
        return await self._async_save_and_show(hass, dashboard, args, context)


class MakePageTool(PortalTool):
    """Make a dashboard from HTML."""

    name = f"{DOMAIN}__make_custom_page"
    title = "Make custom page"
    description = (
        "Makes a dashboard from your own HTML, for a design the tiles cannot do. "
        "Write one complete page with inline CSS, sized in vw, vh and vmin to fill the "
        "screen without scrolling, with text readable from across a room. "
        "Never write entity values into the HTML. Put "
        '<span data-entity="NAME"></span> where a value belongs, with a NAME from '
        'entities; add data-attribute="temperature" for an attribute. Any element '
        "with data-entity also gets data-state, for CSS such as "
        '[data-state="unlocked"]. For more, call ha.onUpdate(states => ...), where '
        "states[NAME] is {state, text, name, unit, attributes, last_changed} or null."
    )
    parameters = probatio.Schema(
        {
            _NAME: cv.string,
            probatio.Required("html"): cv.string,
            probatio.Required("entities", description="Names of the entities the page uses"): [
                cv.string
            ],
            _SCREEN: cv.string,
        }
    )

    async def _async_run(
        self, hass: HomeAssistant, args: dict[str, Any], context: LLMContext
    ) -> dict[str, Any]:
        dashboard = Dashboard(
            name=args["name"],
            entities=find_entities(hass, args["entities"], context.assistant),
            html=args["html"],
            assistant=context.assistant,
        )
        return await self._async_save_and_show(hass, dashboard, args, context)


class GetDashboardTool(PortalTool):
    """Read a dashboard."""

    name = f"{DOMAIN}__get_dashboard"
    title = "Get dashboard"
    description = "Reads a saved dashboard. Do this before you change it."
    parameters = probatio.Schema({_NAME: cv.string})
    annotations = ListScreensTool.annotations

    async def _async_run(
        self, hass: HomeAssistant, args: dict[str, Any], context: LLMContext
    ) -> dict[str, Any]:
        dashboard = self._dashboard(args["name"])
        result: dict[str, Any] = {
            "name": dashboard.name,
            "entities": list(dashboard.entities),
        }
        if dashboard.html is not None:
            return result | {"html": dashboard.html}
        return result | {"note": dashboard.note, "clock": dashboard.clock}


class ShowDashboardTool(PortalTool):
    """Show a saved dashboard."""

    name = f"{DOMAIN}__show_dashboard"
    title = "Show dashboard"
    description = "Shows a saved dashboard on a screen."
    parameters = probatio.Schema({_NAME: cv.string, _SCREEN: cv.string})

    async def _async_run(
        self, hass: HomeAssistant, args: dict[str, Any], context: LLMContext
    ) -> dict[str, Any]:
        dashboard = self._dashboard(args["name"])
        viewer = find_viewer(hass, self.coordinator, args.get("screen"), context.device_id)
        await self.manager.async_show(viewer.id, dashboard.name)
        return {
            "dashboard": dashboard.name,
            "screen": viewer_place(self.coordinator, viewer)[0],
            "screen_connected": viewer.connected,
        }


class ClearScreenTool(PortalTool):
    """Clear a screen."""

    name = f"{DOMAIN}__clear_screen"
    title = "Clear screen"
    description = "Clears a screen. Saved dashboards are kept."
    parameters = probatio.Schema({_SCREEN: cv.string})

    async def _async_run(
        self, hass: HomeAssistant, args: dict[str, Any], context: LLMContext
    ) -> dict[str, Any]:
        viewer = find_viewer(hass, self.coordinator, args.get("screen"), context.device_id)
        await self.manager.async_clear(viewer.id)
        return {"cleared": viewer_place(self.coordinator, viewer)[0]}


class ShowMessageTool(PortalTool):
    """Show a message for a while."""

    name = f"{DOMAIN}__show_message"
    title = "Show message"
    description = "Shows a short message on top of a screen for some seconds."
    parameters = probatio.Schema(
        {
            probatio.Required("message"): cv.string,
            probatio.Optional("seconds"): probatio.All(
                probatio.Coerce(int), probatio.Range(min=1, max=3600)
            ),
            _SCREEN: cv.string,
        }
    )
    annotations = ToolAnnotations(destructive=False, open_world=False)

    async def _async_run(
        self, hass: HomeAssistant, args: dict[str, Any], context: LLMContext
    ) -> dict[str, Any]:
        viewer = find_viewer(hass, self.coordinator, args.get("screen"), context.device_id)
        await self.manager.client.async_overlay(
            viewer.id,
            pages.message_overlay(args["message"]),
            args.get("seconds", MESSAGE_SECONDS),
        )
        return {"shown_on": viewer_place(self.coordinator, viewer)[0]}


TOOLS: tuple[type[PortalTool], ...] = (
    ListScreensTool,
    MakeDashboardTool,
    MakePageTool,
    GetDashboardTool,
    ShowDashboardTool,
    ClearScreenTool,
    ShowMessageTool,
)


@callback
def async_get_tools(hass: HomeAssistant, llm_context: LLMContext, api_id: str) -> LLMTools | None:
    """Return the tools while Portal has a screen to use them on."""
    if api_id != LLM_API_ASSIST:
        return None
    entries: list[PortalConfigEntry] = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries or not entries[0].runtime_data.coordinator.data:
        return None
    data = entries[0].runtime_data
    coordinator = data.coordinator
    names = sorted(viewer_place(coordinator, v)[0] for v in coordinator.data.values())
    return LLMTools(
        tools=[tool(data) for tool in TOOLS],
        prompt=(
            f"Portal screens in the home: {', '.join(names)}. When the user asks to "
            "put, show or change something on a screen, tablet or display with one of "
            f"these names, use the {DOMAIN} tools. Their values stay live on their own."
        ),
    )
