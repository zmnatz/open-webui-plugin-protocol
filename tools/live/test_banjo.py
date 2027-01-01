"""Banjo on a real Open-WebUI, in the browser. Its own tests run on the test harness, so here is
what they cannot show: the chat page runs the tool, the mouse moves a card, the schedule and the
agent run in the real server, and a machine in another container does the work.

The machine is a real Open Terminal with real git. GitHub and the coding agent are stand-ins
(tools/screenshots/machine/). The tests share one board, and each has an issue of its own."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from owpp.live import url
from owpp.live.pages import sign_in

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "screenshots"))
from banjo import CHECKOUT, REPO, Stage, inside  # noqa: E402

pytestmark = pytest.mark.example("banjo")


@pytest.fixture(scope="module")
def stage(browser, admin_account):
    """The board, made in the chat as a person makes it."""
    with Stage() as stage:
        page = sign_in(browser, admin_account)
        stage.ask_for_a_board(page)
        stage.say_yes(page)
        page.context.close()
        yield stage


def shows_the_ticket(chat, title: str) -> None:
    """The first message of an issue's chat: the instructions are folded, and the ticket shows."""
    chat.get_by_role("heading", name=title).wait_for()
    rule = chat.get_by_text("Leave nothing behind on this machine.")
    assert not rule.is_visible()
    fold = chat.get_by_role("button", name="Instructions for the agent").first
    fold.click()
    rule.wait_for()
    fold.click()
    rule.wait_for(state="hidden")


def test_the_chat_makes_the_board_with_its_diagram(stage):
    """The model calls the tool in the chat page. The folder has the issue labels as columns, a card
    for each open issue, the machine and its checkout, and the canvas.

    By hand: in a chat on a machine that has the checkout, type /banjo and answer yes. Open the
    folder of the new board."""
    folder = stage.ask("GET", f"/api/v1/folders/{stage.folder}")
    assert folder["name"] == REPO
    assert folder["data"]["machine_id"] == "box"
    assert folder["data"]["working_directory"] == CHECKOUT
    assert "ready-for-agent" in [column["id"] for column in folder["meta"]["statuses"]]
    assert {number: card["status"] for number, card in stage.cards().items()} == {
        3: "ready-for-agent",
        5: "needs-triage",
        6: "needs-triage",
        8: "needs-info",
        9: "ready-for-human",
    }
    canvas = stage.ask("GET", f"/api/v1/canvases/{stage.canvas()['id']}")
    assert "Sightings" in str(canvas) and "Database" in str(canvas)


def test_only_admins_have_the_tool_and_its_prompts(stage, api, user_api):
    """The plugin is for admins only: a board runs commands on a machine.

    By hand: as a user who is not an admin, look for Banjo in the tools of a chat, and type
    /banjo."""

    def seen(who) -> tuple[bool, bool]:
        tools = [tool["id"] for tool in who("GET", "/api/v1/tools/")[1]]
        return "banjo" in tools, "banjo" in str(who("GET", "/api/v1/prompts/")[1])

    assert seen(api) == (True, True)
    assert seen(user_api) == (False, False)


def test_a_list_of_tasks_is_a_widget_on_home(stage, admin):
    """A page that calls a tool runs in a closed frame, and the viewer allows the tool first. The list
    then shows their tasks, and its widget shows them on Home.

    By hand: open Library > Artifacts > Banjo: triage, and allow its tool. In its menu, choose Add to
    Home, and open Home."""
    stage.add_to_home(admin, "Banjo: triage")
    admin.goto(url())
    tile = inside(admin, "Banjo: triage")
    tile.get_by_text("#6 Show when an owl was seen").wait_for()
    assert tile.locator("#count").inner_text() == "3"  # #5 and #6, and #8 in Needs info


def test_a_card_moved_with_the_mouse_changes_the_label(stage, admin):
    """Open-WebUI's own board sends the event that the plugin listens to. The other labels stay.

    By hand: drag a card to another column, and look at the labels of its issue on GitHub."""
    stage.open_board(admin)
    stage.drag(admin, "#8 Import the sightings of the bird club", "Ready for human")

    def labels():
        return stage.github["issues"]["8"]["labels"]

    stage.wait(lambda: "ready-for-human" in labels(), "the label of #8 never changed")
    assert labels() == ["enhancement", "ready-for-human"]
    assert stage.cards()[8]["status"] == "ready-for-human"


def test_a_card_added_on_the_board_becomes_an_issue(stage, admin):
    """The dialog of Open-WebUI offers Needs triage for a new card, so that no agent starts on it. The
    issue has the title and the text, and the page of the card then shows the link to it.

    By hand: add a card with New task on the board, and look at the issues on GitHub. Open the
    card."""
    stage.open_board(admin)
    stage.new_card(admin, "Let people add a photo", "One photo for each sighting.")
    admin.get_by_role("dialog").get_by_text("Needs triage").wait_for()
    admin.get_by_role("button", name="Create task").click()

    def made():
        issues = stage.github["issues"].items()
        return next((int(n) for n, i in issues if i["title"] == "Let people add a photo"), None)

    number = stage.wait(made, "GitHub has no new issue")
    issue = stage.github["issues"][str(number)]
    assert issue["body"].strip() == "One photo for each sighting."
    assert (issue["labels"], issue["assignees"]) == (["needs-triage"], ["ada"])
    stage.wait_for(number, "needs-triage")
    stage.open_card(admin, number)
    admin.get_by_text(f"/ada/owl-post/issues/{number}").first.wait_for()
    admin.get_by_text("One photo for each sighting.").first.wait_for()


def test_comments_go_both_ways_in_the_browser(stage, admin):
    """A comment on the card goes to the issue at once, and one on the issue comes to the card.

    By hand: write a comment on a card, and look at the issue. Write one on the issue, and look at
    the card after the next sync."""
    stage.open_card(admin, 9)
    stage.comment(admin, "I asked them for a price.")

    def said():
        return [comment["body"] for comment in stage.github["comments"].get("9", [])]

    stage.wait(said, "the comment never came to the issue")
    assert said() == ["I asked them for a price."]
    stage.on_github("say", "9", "bram", "They want twice as much.")
    stage.sync()
    admin.get_by_text("They want twice as much.").first.wait_for(timeout=30_000)
    assert said() == ["I asked them for a price.", "They want twice as much."]  # none came back


def test_an_answer_in_a_prepared_chat_starts_the_agent(stage, admin):
    """With WORK_ISSUES off, the card gets a chat that says that nothing started. The user answers in
    the chat page, and the agent works in the issue's worktree. The board opens the pull request.
    The chat shows the ticket, and the instructions for the agent are folded.

    By hand: with WORK_ISSUES off, drag a card to Ready for agent. After a sync, open the chat of the
    card: it starts with a closed section for the instructions, and then the ticket. Answer start."""
    stage.open_board(admin)
    stage.drag(admin, "#6 Show when an owl was seen", "Ready for agent")
    stage.wait_for(6, "ready-for-agent")
    stage.wait(
        lambda: "ready-for-agent" in stage.github["issues"]["6"]["labels"], "#6 got no label"
    )
    stage.sync()
    stage.open_prepared_chat(admin, 6)
    assert not stage.github["pulls"]
    # The page keeps other chats of the folder open, too, in tabs.
    chat = admin.get_by_role("region", name="Chat Conversation")
    shows_the_ticket(chat, "Issue #6: Show when an owl was seen")
    admin.get_by_role("textbox", name="Send a Message").click()  # the folder's own one is hidden
    admin.keyboard.type("start")
    admin.keyboard.press("Enter")
    chat.get_by_text("The tests pass, and my review found nothing to fix.").wait_for()
    stage.sync()
    stage.wait_for(6, "in-review")
    [pull] = stage.github["pulls"].values()
    assert pull["title"] == "feat: show when an owl was seen"


def test_the_schedule_works_an_issue_until_its_merge(stage, admin):
    """The schedule starts the agent in a chat of the card, in a worktree. The board pushes the
    commit and opens the pull request with the agent's text. The chat page folds that text and the
    instructions, shows the ticket, and shows no raw tags. After the merge, the issue is closed, and
    the worktree and the branch are gone.

    By hand: turn on WORK_ISSUES, with an issue that has the label ready-for-agent. When its card is
    in In review, open the chat of the card: it starts with a fold for the instructions, and then the
    ticket. Its last reply ends with a fold for the pull request, and shows no tags.
    Merge the pull request, and wait for the next sync."""
    stage.valves(WORK_ISSUES=True)
    card = stage.wait_for(3, "in-review")
    pulls = stage.github["pulls"].items()
    number, pull = next((n, p) for n, p in pulls if p["head"]["ref"] == "agent/issue-3")
    assert pull["title"] == "fix: refuse a sighting without a place"
    assert pull["body"].startswith("Closes #3") and "## Evidence" in pull["body"]
    assert "agent/issue-3" in stage.git("worktree", "list")
    admin.goto(f"{url()}/c/{card['data']['banjo']['chat']}")
    # The page keeps other chats of the folder open, too, in tabs.
    chat = admin.get_by_role("region", name="Chat Conversation")
    chat.get_by_text("The tests pass, and my review found nothing to fix.").wait_for()
    # Open-WebUI prints a tag that it does not know. It folds these.
    chat.get_by_role("button", name=f"Pull request: {pull['title']}").first.wait_for()
    shows_the_ticket(chat, "Issue #3: ")
    assert "<details" not in chat.inner_text() and "<summary" not in chat.inner_text()

    stage.on_github("merge", number)
    stage.sync()
    stage.wait_for(3, "done")
    assert stage.github["issues"]["3"]["state"] == "closed"
    stage.wait(
        lambda: "agent/issue-3" not in stage.git("branch", "--list"),
        "the branch of #3 is still there",
    )
    assert "Say where you saw it" in stage.run("cat", f"{CHECKOUT}/api/sightings.py")
