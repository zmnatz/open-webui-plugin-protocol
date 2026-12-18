"""What the deploy and the plugins' functions put into Open-WebUI: functions, tools, skills, and
the tool servers mcpo Sync writes."""

from __future__ import annotations

from conftest import URL


def test_the_deployed_functions(admin, shot):
    """By hand: after `owpp deploy`, open Admin Panel > Functions. Every plugin is there, on,
    with the note that edits are overwritten by the next deploy."""
    admin.goto(f"{URL}/settings/admin/functions")
    admin.get_by_text("Stale Data Dashboard").wait_for()
    shot(
        admin,
        "deploy",
        "functions",
        "The example plugins after `owpp deploy`: one function each, switched on, each marked as "
        "controlled by git.",
    )


# Open-WebUI v0.14.1 keeps a hidden copy of each name in the page, ahead of the visible one, so
# each wait takes the visible match.


def test_the_tools_the_functions_installed(admin, shot):
    """By hand: open Workspace > Tools. The Excalidraw and Inline Visualizer tools are there,
    installed by their functions, not by hand."""
    admin.goto(f"{URL}/workspace/tools")
    admin.get_by_text("Inline Visualizer").filter(visible=True).first.wait_for()
    shot(
        admin,
        "inline_visualizer",
        "tools",
        "Workspace > Tools: the tools the Excalidraw and Inline Visualizer functions installed.",
        illustrates=[
            "test_loading_it_installs_the_tool_and_the_skill_for_everyone",
            "test_loading_the_function_installs_the_tool_for_everyone",
        ],
    )


def test_the_skill_the_function_installed(admin, shot):
    """By hand: open Workspace > Skills. The visualize skill is there."""
    admin.goto(f"{URL}/workspace/skills")
    admin.get_by_text("visualize").filter(visible=True).first.wait_for()
    shot(
        admin,
        "inline_visualizer",
        "skills",
        "Workspace > Skills: the visualize skill, fetched from upstream at the pinned commit.",
        illustrates=["test_loading_it_installs_the_tool_and_the_skill_for_everyone"],
    )


def test_disabling_the_function_removes_them(admin, api, shot):
    """By hand: switch Inline Visualizer off under Admin Panel > Functions, then open
    Workspace > Tools. Its tool is gone; switch the function on again and it is back."""
    api("POST", "/api/v1/functions/id/inline_visualizer/toggle")  # off
    try:
        admin.goto(f"{URL}/workspace/tools")
        admin.get_by_text("Excalidraw").filter(visible=True).first.wait_for()
        admin.wait_for_timeout(1000)
        assert admin.get_by_text("Inline Visualizer").filter(visible=True).count() == 0
        shot(
            admin,
            "inline_visualizer",
            "disabled",
            "With the function switched off, its tool is gone from Workspace > Tools.",
            illustrates=["test_disabling_removes_both_and_enabling_reinstalls_them"],
        )
    finally:
        api("POST", "/api/v1/functions/id/inline_visualizer/toggle")  # on again


def test_the_tool_servers_mcpo_sync_wrote(admin, shot):
    """By hand: open Admin Settings > Integrations. Under External Tool Servers, one entry per
    mcpo server, named as config.yaml says (time is "Clock")."""
    admin.goto(f"{URL}/settings/admin/integrations")
    admin.get_by_text("Clock").wait_for()
    shot(
        admin,
        "mcpo_sync",
        "tool-servers",
        "Admin Settings > Integrations: the mcpo servers, synced as tool servers. config.yaml "
        'renames "time" to Clock; "fetch" keeps the default name.',
        illustrates=[
            "test_saving_the_valves_syncs_every_mcpo_server_as_a_tool_server",
            "test_it_applies_the_config_it_ships",
        ],
    )


def test_the_tool_servers_without_a_name_suffix(admin, api, shot):
    """By hand: clear mcpo Sync's NAME_SUFFIX valve and save, then open Admin Settings >
    Integrations. "fetch" has no "(mcpo)" after its name."""
    path = "/api/v1/functions/id/mcpo_sync/valves"
    valves = api("GET", path) or {}
    api("POST", f"{path}/update", {**valves, "NAME_SUFFIX": ""})
    try:
        # The save starts the sync; reload until the new names are there.
        for _ in range(30):
            admin.goto(f"{URL}/settings/admin/integrations")
            admin.get_by_text("Clock").wait_for()
            if not admin.get_by_text("(mcpo)").count():
                break
            admin.wait_for_timeout(1000)
        assert not admin.get_by_text("(mcpo)").count()
        shot(
            admin,
            "mcpo_sync",
            "tool-servers-no-suffix",
            'With the NAME_SUFFIX valve empty, "fetch" keeps its bare name. Clock is named by '
            "config.yaml.",
            illustrates=["test_name_suffix_sets_or_removes_the_text_after_each_name"],
        )
    finally:
        api("POST", f"{path}/update", valves)
