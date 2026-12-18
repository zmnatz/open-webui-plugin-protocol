"""Function Updates on a real Open-WebUI, against the stack's stand-in `git` file server."""

from __future__ import annotations

import contextlib
import io
import tarfile
from pathlib import Path

import pytest
from conftest import URL

GREETER_OLD = '"""\ntitle: Greeter\nversion: 1.0.0\ngit_url: http://git/greeter.py\n"""\nclass Filter:\n    async def inlet(self, body: dict) -> dict:\n        return body\n'
HELPER = '"""\ntitle: Helper\nversion: 1.0.0\ngit_url: http://git/helper.py\n"""\nclass Filter:\n    async def inlet(self, body: dict) -> dict:\n        return body\n'
REPO_ONLY = '"""\ntitle: Repo Only\nversion: 1.0.0\ngit_url: https://github.com/someone/repo\n"""\nclass Filter:\n    async def inlet(self, body: dict) -> dict:\n        return body\n'
BUNDLED = '"""\ntitle: Bundled\nversion: 1.0.0\n"""\nclass Filter:\n    async def inlet(self, body: dict) -> dict:\n        return body\n'
# The stand-in repository of an owpp plugin: its archive as a git host serves it.
ARCHIVE = Path(__file__).parent / "git" / "sample" / "archive" / "HEAD.tar.gz"


def write_archive():
    files = {
        "plugin.yaml": 'protocol: "0.10"\nfunction:\n  title: Bundled\n  version: 1.1.0\n',
        "function.py": "class Filter:\n    pass\n",
    }
    ARCHIVE.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(ARCHIVE, "w:gz") as tar:
        for name, text in files.items():
            info = tarfile.TarInfo(f"sample/bundled/{name}")
            info.size = len(text.encode())
            tar.addfile(info, io.BytesIO(text.encode()))


@pytest.fixture(scope="module", autouse=True)
def sample_functions(api):
    """Temporary functions for the status page, cleaned up afterwards."""
    write_archive()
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
                # A digest the folder no longer has, so the row offers Update.
                "origin": {"git": "http://git/sample", "path": "bundled", "digest": "0" * 64},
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
        ALLOW_UPDATES=True,  # off by default; the page shows Force update and Update only with it
    )
    try:
        yield
    finally:
        for fid, _, _ in created:
            with contextlib.suppress(Exception):
                api("DELETE", f"/api/v1/functions/id/{fid}/delete")
        api("POST", "/api/v1/functions/id/function_updates/valves/update", before)
        ARCHIVE.unlink(missing_ok=True)


def test_the_status_page_lists_the_functions_and_their_states(admin, shot):
    """By hand: as an admin, open /function-updates and press Check now. Functions with a git
    repository are listed with their versions, status and Force update buttons, and a function
    owpp deployed whose folder changed gets Update."""
    admin.goto(f"{URL}/function-updates")
    # The page may already list them: wait for the reload, not for what is there before it.
    with admin.expect_navigation():
        admin.locator("#check").click()
    admin.locator('button[data-id="sample_greeter"]').wait_for()
    admin.get_by_text("update available").first.wait_for()
    admin.get_by_text("sample_helper").wait_for()
    admin.locator('button[data-id="sample_bundled"]', has_text="Update").wait_for()
    shot(
        admin,
        "function_updates",
        "dashboard",
        "The Function Updates admin page after Check now: update available with Force update, "
        "up to date, skipped (BLOCK_FUNCTIONS), no file, and an owpp plugin whose folder "
        "changed, with Update.",
        illustrates=[
            "test_it_lists_only_the_functions_that_name_a_git_repository",
            "test_a_newer_upstream_version_is_an_update_and_is_left_alone_by_default",
            "test_allow_and_block_lists_pick_the_functions_and_block_wins",
            "test_a_changed_folder_offers_update_and_is_never_installed_by_itself",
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
