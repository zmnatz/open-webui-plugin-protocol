"""Which issues come to a board: those that concern its owner."""

from banjo_bench import ask_review

BRAMS = {"assignees": [], "user": {"login": "bram"}}


def test_a_board_has_only_the_issues_of_its_owner(board, github):
    """An issue comes when the owner created it, has it, or is asked to review its pull request."""
    github.add(1, "Created by Ada", "ready-for-agent", assignees=[], user={"login": "Ada"})
    github.add(2, "Given to Ada", "ready-for-agent", **BRAMS | {"assignees": ["ada"]})
    github.add(3, "Bram's", "ready-for-agent", **BRAMS)
    github.add(4, "Bram's other", "ready-for-agent", **BRAMS)
    board.make()
    assert set(board.cards()) == {1, 2}

    ask_review(board, github, body="Closes #3")
    board.step("sync_board")
    assert set(board.cards()) == {1, 2, 3}


def test_a_review_request_is_enough_for_a_review(board, github):
    """Nobody has to mention the owner: the request brings the issue and, after CI, its chat."""
    github.add(1, "Bram's", "in-review", **BRAMS)
    board.make()
    assert board.cards() == {}
    ask_review(board, github)
    github.check(50, "test")
    board.step("sync_board")
    board.look_again()
    board.look_again()
    assert len(board.review_chats()) == 1


def test_an_issue_with_a_task_stays(board, github):
    """An issue that is given to somebody else keeps its task, and the task still follows it."""
    github.add(1, "Given to Ada", "needs-info", **BRAMS | {"assignees": ["ada"]})
    board.make()
    github.issues[1] |= {"assignees": ["bram"], "labels": ["in-review"], "updated_at": "later"}
    board.step("sync_board")
    assert board.cards()[1].status == "in-review"
