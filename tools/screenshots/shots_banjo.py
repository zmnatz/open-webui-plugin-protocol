"""Banjo on a real Open-WebUI: from the setup in the chat to the pull requests. The machine is a
real one, with stand-ins for GitHub and for the coding agent (machine/)."""

from __future__ import annotations

from banjo import Stage, inside
from conftest import URL

WIDE = {"width": 1600, "height": 620}  # the columns side by side
USUAL = {"width": 1280, "height": 800}


def test_from_the_setup_to_the_pull_request(admin, shot):
    """By hand: in a chat on a machine that has the checkout, type /banjo and answer yes. Turn
    on WORK_ISSUES, open the board, and drag tasks to Ready for agent. Answer an agent's question
    with a comment on its task, and drag the task back. Look at the canvas in the folder on the way."""
    with Stage() as stage:
        stage.ask_for_a_board(admin)
        shot(
            admin,
            "banjo",
            "1-setup",
            "/banjo in a chat: the agent finds the repository, reads its code, and shows what "
            "it would set up. It makes nothing before you say yes.",
            illustrates=[
                "test_the_setup_prompt_is_installed",
                "test_repositories_can_be_searched",
            ],
        )
        stage.say_yes(admin)

        stage.valves(WORK_ISSUES=False)  # a changed valve makes the schedule run
        stage.sync()
        stage.open_prepared_chat(admin, 3)
        admin.wait_for_timeout(1000)
        shot(
            admin,
            "banjo",
            "7-start",
            "With `WORK_ISSUES` off, each ready issue gets a chat with the work prepared. The agent "
            "starts when you answer.",
            illustrates=["test_the_user_starts_the_agent_in_a_prepared_chat"],
        )

        # One issue in review, one that stopped with a question, and one in progress.
        stage.valves(WORK_ISSUES=True)
        stage.wait_for(3, "in-review")
        admin.set_viewport_size(WIDE)
        stage.open_board(admin)
        stage.drag(admin, "#5 Send the digest in the reader's language", "Ready for agent")
        stage.wait_for(5, "ready-for-agent")
        stage.sync()
        stage.wait_for(5, "ready-for-human")
        stage.hold()
        stage.drag(admin, "#6 Show when an owl was seen", "Ready for agent")
        stage.wait_for(6, "ready-for-agent")
        stage.sync()
        stage.wait_for(6, "in-progress")
        stage.wait(lambda: stage.marked("#6 in progress"), "the canvas never showed #6")
        admin.mouse.move(800, 590)
        admin.get_by_text("In review", exact=True).wait_for()
        admin.wait_for_timeout(1000)
        shot(
            admin,
            "banjo",
            "2-board",
            "The board: the columns are the issue labels, and each task is an issue. An agent works "
            "#6. #3 has a pull request and #5 has a question, so both have the tag needs-you.",
            illustrates=[
                "test_the_columns_are_the_issues_labels",
                "test_a_card_moved_by_hand_moves_the_issue",
                "test_one_issue_at_a_time_and_a_lost_run_is_handed_over",
            ],
        )

        admin.set_viewport_size(USUAL)
        lists = ("Banjo: needs you", "Banjo: in work", "Banjo: triage")
        for name in lists:
            stage.add_to_home(admin, name)
        admin.goto(URL)
        for name in lists:
            inside(admin, name).locator(".task").first.wait_for()
        admin.wait_for_timeout(1000)
        shot(
            admin,
            "banjo",
            "8-home",
            "Three widgets on Home: the tasks that need you, the ones in work, and the ones to "
            "triage. Each person sees their own.",
            illustrates=[
                "test_the_lists_are_installed_with_a_widget_for_home",
                "test_the_lists_find_the_tasks_of_the_one_who_looks",
            ],
        )
        admin.goto(f"{URL}/canvases/{stage.canvas()['id']}")
        admin.get_by_text("in progress").first.wait_for()
        admin.wait_for_timeout(1500)  # the canvas moves to its elements
        shot(
            admin,
            "banjo",
            "3-architecture",
            "The architecture diagram, a canvas in the board's folder. Each ticket in work is on "
            "the part that it changes: in progress, or in need of you.",
            illustrates=[
                "test_the_diagram_shows_the_tickets_in_work",
                "test_a_board_comes_with_its_diagram",
                "test_the_diagram_is_tidy",
            ],
        )
        stage.release()
        stage.wait_for(6, "in-review")

        stage.open_card(admin, 5)
        stage.comment(admin, "Dutch and German, please.")
        stage.wait(
            lambda: len(stage.github["comments"].get("5", [])) == 2, "the comment never arrived"
        )
        admin.mouse.move(640, 700)
        admin.wait_for_timeout(1000)
        shot(
            admin,
            "banjo",
            "4-card",
            "The task of an issue, with the chat of its agent. The comment answers the agent's "
            "question, and goes to the issue on GitHub, too.",
            illustrates=[
                "test_comments_go_both_ways",
                "test_a_comment_and_a_move_start_the_agent_with_both",
            ],
        )

        admin.set_viewport_size(WIDE)
        stage.open_board(admin)
        stage.drag(admin, "#5 Send the digest in the reader's language", "Ready for agent")
        stage.wait_for(5, "ready-for-agent")
        stage.sync()
        card = stage.wait_for(5, "in-review")
        admin.set_viewport_size(USUAL)
        admin.goto(f"{URL}/c/{card['data']['banjo']['chat']}")
        admin.get_by_text("The tests pass, and my review found nothing to fix.").wait_for()
        admin.wait_for_timeout(1000)
        shot(
            admin,
            "banjo",
            "5-agent",
            "The agent's own chat, in a worktree of the issue. It has read the comment. The board "
            "pushes its commit, and opens the pull request with the text at the end.",
            illustrates=[
                "test_an_issue_goes_from_ready_to_merged",
                "test_the_agent_writes_the_text_of_the_pull_request",
                "test_an_issue_can_be_started_again",
            ],
        )
        stage.open_board(admin)
        stage.new_card(
            admin, "Let people add a photo", "One photo for each sighting, shown on the map."
        )
        admin.wait_for_timeout(500)
        shot(
            admin,
            "banjo",
            "6-new-issue",
            "A new task on the board becomes an issue on GitHub, in the column that you choose. "
            "Without a choice it needs triage, so no agent starts on it.",
            illustrates=["test_a_new_card_becomes_an_issue"],
        )
        assert [pull["title"] for pull in stage.github["pulls"].values()] == [
            "fix: refuse a sighting without a place",
            "feat: show when an owl was seen",
            "feat: send the digest in the reader's language",
        ]
