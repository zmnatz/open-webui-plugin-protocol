"""Theme Gallery on a real Open-WebUI, against the stack's stand-in `git` file server. The stack
has no Theme Designer Pro (a legacy example), so these show the gallery and not a click."""

from __future__ import annotations

import pytest
from conftest import URL

# A legacy example: the script stays as an example, and a run skips it. Delete this line to run it.
pytestmark = pytest.mark.skip(reason="legacy example: its screenshots are not taken")


@pytest.fixture(scope="module", autouse=True)
def sample_themes(api):
    """The gallery reads tools/screenshots/git/themes/v1/docs/catalog.json."""
    before = api.valves("theme_gallery", SOURCE_URL="http://git/themes", SOURCE_REF="v1")
    yield
    api("POST", "/api/v1/functions/id/theme_gallery/valves/update", before)


def test_the_gallery_lists_the_repositorys_themes(user, shot):
    """By hand: as a user, open Library > Artifacts > Themes. The page lists the themes."""
    user.goto(f"{URL}/library/artifacts")
    user.get_by_role("link", name="Themes", exact=True).click()
    page = user.frame_locator("iframe").frame_locator("iframe")  # the sandbox, then the page
    page.get_by_role("button", name="Lagoon").wait_for()
    shot(
        user,
        "theme_gallery",
        "gallery",
        "The gallery, with six sample themes that the function read from a repository.",
        illustrates=[
            "test_every_user_can_open_the_gallery_and_add_its_widget",
            "test_the_themes_come_from_the_repository",
        ],
    )
