"""Function Updates on a real Open-WebUI, against the stack's stand-in `git` file server."""

from __future__ import annotations

import contextlib

import pytest
from conftest import URL

GREETER_OLD = '"""\ntitle: Greeter\nversion: 1.0.0\ngit_url: http://git/greeter.py\n"""\nclass Filter:\n    async def inlet(self, body: dict) -> dict:\n        return body\n'
HELPER = '"""\ntitle: Helper\nversion: 1.0.0\ngit_url: http://git/helper.py\n"""\nclass Filter:\n    async def inlet(self, body: dict) -> dict:\n        return body\n'
REPO_ONLY = '"""\ntitle: Repo Only\nversion: 1.0.0\ngit_url: https://github.com/someone/repo\n"""\nclass Filter:\n    async def inlet(self, body: dict) -> dict:\n        return body\n'
BUNDLED = '"""\ntitle: Bundled\nversion: 1.0.0\n"""\nclass Filter:\n    async def inlet(self, body: dict) -> dict:\n        return body\n'
# A pin behind the stand-in repository's HEAD (tools/screenshots/git/repo.git/info/refs).
BUNDLED_PIN = "a" * 40


@pytest.fixture(scope="module", autouse=True)
def sample_functions(api):
    """Temporary functions for the status page, cleaned up afterwards."""
    created = [
        ("sample_greeter", "Sample Greeter", GREETER_OLD),
        ("sample_helper", "Sample Helper", HELPER),
        ("sample_blocked", "Sample Blocked", HELPER),
        ("sample_repo_only", "Sample Repo Only", REPO_ONLY),
        ("sample_bundled", "Sample Bundled", BUNDLED),
    ]
    for fid, name, content in created:
        meta = (
            {
                "managed_by": "open-webui-plugin-protocol",
                "sources": {"http://git/repo.git functions": BUNDLED_PIN},
            }
            if fid == "sample_bundled"
            else {}
        )
        api(
            "POST",
            "/api/v1/functions/create",
            {"id": fid, "name": name, "content": content, "meta": meta},
        )
    before = api.valves(
        "function_updates",
        BLOCK_FUNCTIONS="sample_blocked, inline_visualizer",
        OWPP_UPDATE_URL="http://git/owpp-updater",
    )
    try:
        yield
    finally:
        for fid, _, _ in created:
            with contextlib.suppress(Exception):
                api("DELETE", f"/api/v1/functions/id/{fid}/delete")
        api("POST", "/api/v1/functions/id/function_updates/valves/update", before)


def test_the_status_page_lists_the_functions_and_their_states(admin, shot):
    """By hand: as an admin, open /function-updates and press Check now. Functions with a git
    repository are listed with their versions, status and Force update buttons, and a function
    owpp deployed behind its pin gets Pull upstream."""
    admin.goto(f"{URL}/function-updates")
    # The page may already list them: wait for the reload, not for what is there before it.
    with admin.expect_navigation():
        admin.locator("#check").click()
    admin.locator('button[data-id="sample_greeter"]').wait_for()
    admin.get_by_text("update available").first.wait_for()
    admin.get_by_text("sample_helper").wait_for()
    admin.get_by_role("button", name="Pull upstream").wait_for()
    shot(
        admin,
        "function_updates",
        "dashboard",
        "The Function Updates admin page after Check now: update available with Force update, "
        "up to date, skipped (BLOCK_FUNCTIONS), no file, and owpp behind its pin with Pull "
        "upstream.",
        illustrates=[
            "test_it_lists_only_the_functions_that_name_a_git_repository",
            "test_a_newer_upstream_version_is_an_update_and_is_left_alone_by_default",
            "test_allow_and_block_lists_pick_the_functions_and_block_wins",
            "test_an_owpp_row_offers_pull_upstream_only_with_an_updater",
        ],
        full_page=True,
    )


def test_a_user_is_refused(user, shot):
    """By hand: open /function-updates as a user who is not an admin. The answer is 403, "Admins
    only."."""
    user.goto(f"{URL}/function-updates")
    user.get_by_text("Admins only.").wait_for()
    shot(
        user,
        "function_updates",
        "not-an-admin",
        'A user who is not an admin gets 403, "Admins only.".',
        illustrates=["test_only_admins_reach_the_page_and_its_buttons"],
    )
