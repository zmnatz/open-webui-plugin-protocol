"""The Stale Data Dashboard on a real Open-WebUI, with chats that really are old."""

from __future__ import annotations

import time

import pytest
from conftest import URL

DAY = 86400


def old_chat(title: str, days: int, pinned: bool = False) -> dict:
    when = int(time.time()) - days * DAY
    return {
        "chat": {"title": title, "messages": [], "history": {"messages": {}, "currentId": None}},
        "pinned": pinned,
        "created_at": when - DAY,
        "updated_at": when,
    }


@pytest.fixture(scope="module", autouse=True)
def old_chats(api, user_api):
    """Chats last touched days ago, for the admin and for a user (Open-WebUI's chat import keeps
    their timestamps), plus one fresh chat that must not be listed."""
    api(
        "POST",
        "/api/v1/chats/import",
        {
            "chats": [
                old_chat("Q3 roadmap draft", 81, pinned=True),
                old_chat("Vendor comparison", 52),
            ]
        },
    )
    user_api(
        "POST",
        "/api/v1/chats/import",
        {
            "chats": [
                old_chat("Trip itinerary", 127),
                old_chat("Reading list for the summer", 96, pinned=True),
                old_chat("Cover letter ideas", 63),
                old_chat("Untangling a CSS grid", 45),
                {**old_chat("Fresh chat, not stale", 0), "updated_at": int(time.time())},
            ]
        },
    )


def test_a_user_sees_and_selects_their_own_old_chats(user, shot):
    """By hand: as a user, open /stale-data. Your own chats that are older than STALE_AFTER_DAYS
    are listed, and nobody else's. Select two: the buttons say what they do."""
    user.goto(f"{URL}/stale-data")
    user.get_by_role("link", name="Trip itinerary").wait_for()
    assert not user.get_by_text("Vendor comparison").count()  # the admin's
    assert not user.get_by_text("Fresh chat, not stale").count()
    for title in ("Trip itinerary", "Cover letter ideas"):
        user.get_by_label(f"Select {title}").check()
    shot(
        user,
        "stale_data",
        "dashboard",
        "A user's own old chats, with two selected to archive or delete. The chats of other "
        "users, and the fresh one, are not listed.",
        illustrates=[
            "test_each_user_sees_only_their_own_data",
            "test_it_lists_what_has_not_changed_for_a_while",
        ],
    )


def test_archive_and_delete_ask_first(user, shot):
    """By hand: select a chat, press Delete and cancel the question: it is still there. Archive one
    chat and delete another, and accept: the archived one is marked, and the other is gone."""
    user.goto(f"{URL}/stale-data")
    asked = []

    def answer(accept):
        def handle(dialog):
            asked.append(dialog.message)
            dialog.accept() if accept else dialog.dismiss()

        user.once("dialog", handle)

    user.get_by_label("Select Cover letter ideas").check()
    answer(False)
    user.locator("#delete").click()
    user.reload()
    user.get_by_label("Select Cover letter ideas").check()
    answer(True)
    with user.expect_navigation():
        user.locator("#delete").click()
    user.get_by_label("Select Trip itinerary").check()
    answer(True)
    with user.expect_navigation():
        user.locator("#archive").click()
    user.locator("tr", has_text="Trip itinerary").get_by_text("archived").wait_for()
    assert not user.get_by_text("Cover letter ideas").count()
    assert "Delete 1 item(s) for good?" in asked[0] and len(asked) == 3
    shot(
        user,
        "stale_data",
        "after",
        "Afterwards: the deleted chat is gone, and the archived one is marked.",
        illustrates=[
            "test_delete_removes_an_item_of_each_kind",
            "test_archive_is_only_for_chats_that_are_not_archived",
        ],
    )
