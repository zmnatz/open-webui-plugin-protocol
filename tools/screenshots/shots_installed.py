"""What the deploy and the plugins' functions put into Open-WebUI: functions, and the tool
servers mcpo Sync writes."""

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
