"""Which issues come to a board, and when a review of another person's issue starts."""

from banjo_bench import ask_review


def test_a_board_pulls_only_issues_in_the_owners_scope(board, github):
    """An issue comes to the board when the owner created it, has it assigned to them, or is asked to
    review a pull request that names it. Other people's issues stay out."""
    github.add(1, "Assigned", "ready-for-agent")
    github.add(
        2, "Created by you", "ready-for-agent", mine=False, assignees=[], user={"login": "ada"}
    )
    github.add(3, "Bram's", "ready-for-agent", mine=False, assignees=[], user={"login": "bram"})
    github.add(
        4, "Given to you", "ready-for-agent", mine=False, assignees=["ada"], user={"login": "bram"}
    )
    board.make()
    assert set(board.cards()) == {1, 2, 4}

    ask_review(board, github, body="Closes #3")
    board.step("sync_board")
    assert set(board.cards()) == {1, 2, 3, 4}


def test_a_board_can_pull_all_issues(board, github):
    """With WORK_ANY_ISSUE on, or a board made for all issues, other people's issues come too."""
    github.add(1, "Bram's", "ready-for-agent", mine=False, assignees=[], user={"login": "bram"})
    board.make()
    assert board.cards() == {}

    board.owui.set_valves("banjo", WORK_ANY_ISSUE=True)
    board.step("sync_board")
    assert set(board.cards()) == {1}


def test_a_review_of_another_persons_issue_waits_until_you_are_called_on(board, github):
    """The issue comes here through the review request, but the review chat waits until somebody
    @mentions the owner in a comment."""
    github.add(1, "Bram's", "in-review", mine=False, assignees=[], user={"login": "bram"})
    board.make()
    ask_review(board, github, body="Closes #1")
    github.check(50, "test")
    board.step("sync_board")
    board.look_again()
    board.look_again()
    assert board.cards() and board.review_chats() == []

    github.say(1, "Ada, could you look?", "bram", in_reply_to=None)
    github.say(1, "@Ada please look", "bram")
    board.step("sync_board")
    board.look_again()
    board.look_again()
    assert len(board.review_chats()) == 1


def test_a_reply_to_your_comment_calls_on_you(board, github):
    """A reply to a comment of the owner calls on them, without an @mention."""
    github.add(1, "Bram's", "in-review", mine=False, assignees=[], user={"login": "bram"})
    board.make()
    ask_review(board, github, body="Closes #1")
    github.check(50, "test")
    board.step("sync_board")
    board.look_again()
    board.look_again()
    assert board.review_chats() == []

    own = github.say(1, "Looks good to me.", "ada")
    github.say(1, "Thanks!", "bram", in_reply_to=own["id"])
    board.step("sync_board")
    board.look_again()
    board.look_again()
    assert len(board.review_chats()) == 1
