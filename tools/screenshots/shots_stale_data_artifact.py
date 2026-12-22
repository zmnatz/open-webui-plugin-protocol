"""The Stale Data Artifact on a real Open-WebUI: its artifact, opened from the library."""

from __future__ import annotations

from conftest import URL


def test_the_artifact_opens_from_the_library(admin, shot):
    """By hand: as an admin, open /library/artifacts, then Stale Data. The page lists three
    sample items."""
    admin.goto(f"{URL}/library/artifacts")
    admin.get_by_text("Stale Data", exact=True).first.click()
    page = admin.frame_locator("iframe").frame_locator("iframe")  # the sandbox, then the page
    page.get_by_text("budget-2024.xlsx").wait_for()
    shot(
        admin,
        "stale_data_artifact",
        "artifact",
        "The plugin's artifact, opened from Library > Artifacts, with its three sample items.",
        illustrates=["test_enabling_the_function_installs_its_artifact"],
    )
