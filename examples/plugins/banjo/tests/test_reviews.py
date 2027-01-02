"""The pull requests of others that the user has to review."""

from pathlib import Path

from banjo_bench import (
    REPO,
    ask_review,
    git,
    last_of,
    look_again,
    needs,
    push_review,
    review_chats,
    send_to,
    settle,
    tags,
    waits_for,
)


def test_a_review_chat_comes_when_all_checks_passed(reviewing, github):
    """Somebody asks the user to review a pull request. While a check runs or after one failed, there is no
    chat. When all passed, the card of the issue gets one. It starts with the links to the issue and the pull
    request, and the text of the pull request. The instructions ask for a review at a high level, without
    lint. The user answers start, and the agent reads the commit in a worktree of its own. Nothing is
    written on GitHub.

    By hand: let another person ask you to review a pull request with "Closes #<issue>". Sync while its
    checks run, and after they passed. Open the new chat on the card, and answer start."""
    board = reviewing
    sha = ask_review(board, github, body="Closes #1\n\n<details>\nOwls hoot.")
    check = github.check(50, "test", None)
    look_again(board)
    look_again(board)
    assert review_chats(board) == [] and waits_for(board) == "Its checks still run."
    check |= {"status": "completed", "conclusion": "failure"}
    look_again(board)
    assert review_chats(board) == [] and "test" in waits_for(board)
    assert needs(board) == {}

    check["conclusion"] = "success"
    writes = len(github.writes)
    look_again(board)
    [chat] = review_chats(board)
    first = next(m for m in chat.chat["history"]["messages"].values() if m["role"] == "user")[
        "content"
    ]
    lines = first.splitlines()
    assert lines[0].startswith(
        f"**Issue:** [#1](https://github.com/{REPO}/issues/1) Teach the owls"
    )
    assert (
        lines[1]
        == f"**Pull request:** [#50](https://github.com/{REPO}/pull/50) feat: hoot at night"
    )
    assert lines[3:6] == ["Closes #1", "", "\\<details>"]
    assert first.index("They must hoot.") < first.index('<details type="instructions">')
    assert "Review it at a high level" in first and "Leave out low-level remarks" in first
    assert "I have not started" in last_of(chat)
    assert needs(board)[1][0::2] == ("review", f"/c/{chat.id}")
    assert "needs-you" in tags(board, 1)

    tree = Path(f"{board.checkout}-reviews/pull-50")
    assert git(tree, "rev-parse", "HEAD") == sha and not git(tree, "branch", "--show-current")
    send_to(board, chat, "start")
    [chat] = review_chats(board)
    assert f"Worked in {tree}" in last_of(chat)
    look_again(board)
    assert len(review_chats(board)) == 1 and len(github.writes) == writes
    assert board.cards()[1].status == "in-review"


def test_with_work_issues_the_review_starts_by_itself(reviewing, github):
    """With WORK_ISSUES on, the agent reads the change before the user looks. For an author who cannot
    write to the repository, the user starts it, and the chat says why.

    By hand: turn WORK_ISSUES on, and let a collaborator ask for your review. After the checks, the chat on
    the card has the review. With the pull request of a stranger, the chat waits for your start."""
    board = reviewing
    board.sync(work=True)
    ask_review(board, github, association="CONTRIBUTOR")
    github.check(50, "test")
    look_again(board)
    look_again(board)
    settle(board)
    [chat] = review_chats(board)
    assert "cannot write to the repository" in last_of(chat) and "needs-you" in tags(board, 1)
    github.pulls[50]["requested_reviewers"] = []
    look_again(board)
    assert review_chats(board) == []

    ask_review(board, github)
    github.check(50, "test")
    look_again(board)
    look_again(board)
    settle(board)
    [chat] = review_chats(board)
    assert "Worked in" in last_of(chat) and "needs-you" in tags(board, 1)
    assert "An agent read it" in needs(board)[1][1]


def test_one_review_chat_for_each_request(reviewing, github):
    """After the review, GitHub does not list the user any more: the tag goes, and the chat stays. A new
    request makes a new chat at the new commit. An offer that nobody answered follows new commits, and goes
    with the request. The worktree goes when the pull request is closed.

    By hand: review the pull request on GitHub, and sync. Let its author ask you again after a commit."""
    board = reviewing
    ask_review(board, github)
    github.check(50, "test")
    look_again(board)
    look_again(board)
    [first] = review_chats(board)

    other, tree = board.checkout.parent / "other", Path(f"{board.checkout}-reviews/pull-50")
    git(other, "commit", "--allow-empty", "-m", "more")
    sha = push_review(board, github)
    look_again(board)
    assert review_chats(board) == []  # the new commit has no checks yet
    github.check(50, "test")
    look_again(board)
    [second] = review_chats(board)
    assert second.id != first.id and git(tree, "rev-parse", "HEAD") == sha
    send_to(board, second, "start, and change NOTHING")

    github.pulls[50]["requested_reviewers"] = []
    look_again(board)
    assert needs(board) == {} and tags(board, 1) == set() and tree.exists()
    assert "reviews_asked_of_you" not in board.status()[0]
    github.pulls[50]["requested_reviewers"] = [{"login": "ada"}]
    look_again(board)
    look_again(board)
    assert len(review_chats(board)) == 2

    github.pulls[50] |= {"state": "closed", "merged": True}
    look_again(board)
    assert [chat.id for chat in review_chats(board)] == [second.id]
    assert not tree.exists() and needs(board) == {}


def test_a_worktree_of_a_review_with_changes_stays(reviewing, github):
    """Somebody changed a file where the agent read. The worktree stays, and the status says why, until
    the change is gone.

    By hand: change a file in the worktree of a review, and close the pull request. Sync."""
    board = reviewing
    ask_review(board, github)
    github.check(50, "test")
    look_again(board)
    look_again(board)
    tree = Path(f"{board.checkout}-reviews/pull-50")
    (tree / "owl.txt").write_text("a try")
    github.pulls[50]["state"] = "closed"
    look_again(board)
    assert tree.exists() and "not committed" in waits_for(board)
    git(tree, "checkout", ".")
    look_again(board)
    assert not tree.exists() and "reviews_asked_of_you" not in board.status()[0]


def test_what_starts_no_review(reviewing, github):
    """No chat comes for a draft, for a pull request that names no issue of the board, for one that asks
    somebody else, or with REVIEW_PULL_REQUESTS off.

    By hand: ask for a review of a draft, and mark it as ready later."""
    board = reviewing
    ask_review(board, github, 50)
    ask_review(board, github, 51, body="See #1, which fixes nothing.")
    ask_review(board, github, 52)
    github.pulls[50]["draft"] = True
    github.pulls[52]["requested_reviewers"] = [{"login": "cleo"}]
    for number in (50, 51, 52):
        github.check(number, "test")
    look_again(board)
    look_again(board)
    assert review_chats(board) == [] and waits_for(board) == "It is a draft."
    board.owui.set_valves("banjo", REVIEW_PULL_REQUESTS=False)
    github.pulls[50]["draft"] = False
    look_again(board)
    assert review_chats(board) == []
    board.owui.set_valves("banjo", REVIEW_PULL_REQUESTS=True)
    look_again(board)
    look_again(board)
    assert len(review_chats(board)) == 1


def test_a_review_without_any_checks(reviewing, github):
    """In a repository without CI, the chat comes after 15 minutes. Before that, checks can still come. A
    workflow that runs holds it too, before its jobs show as checks.

    By hand: ask for a review in a repository without CI."""
    board = reviewing
    sha = ask_review(board, github)
    look_again(board)
    look_again(board, 300)
    assert review_chats(board) == [] and waits_for(board) == "No check ran yet."
    run = {"id": 1, "workflow_id": 1, "event": "push", "name": "CI", "conclusion": None}
    github.workflow_runs[sha] = [{**run, "status": "queued"}]
    look_again(board, 900)
    assert review_chats(board) == [] and waits_for(board) == "Its checks still run."
    github.workflow_runs = {}
    look_again(board)
    [chat] = review_chats(board)
    assert "This commit has no checks" in str(chat.chat["history"]["messages"])


def test_a_hook_of_a_pull_request_does_not_run(reviewing, github):
    """A repository can keep Git's hooks in its own files, and anybody can change those in a pull
    request. Making the worktree of a review runs none.

    By hand: none."""
    board = reviewing
    ask_review(board, github)
    other, ran = board.checkout.parent / "other", board.checkout.parent / "ran"
    (other / "hooks").mkdir()
    (other / "hooks/post-checkout").write_text(f"#!/bin/sh\ntouch '{ran}'\n")
    (other / "hooks/post-checkout").chmod(0o755)
    git(other, "add", ".")
    git(other, "commit", "-m", "hooks")
    push_review(board, github)
    git(board.checkout, "config", "core.hooksPath", "hooks")
    github.check(50, "test")
    look_again(board)
    look_again(board)
    assert len(review_chats(board)) == 1 and not ran.exists()


def test_reviews_start_one_after_the_other(board, github):
    """With WORK_ISSUES on, one agent reads at a time. While it reads, its card does not need the user. The
    next pull request waits for it.

    By hand: turn WORK_ISSUES on, and let a collaborator ask for two reviews at the same time."""
    github.add(1, "SLOW", "in-review", mine=False)
    github.add(2, "Other", "in-review", mine=False)
    board.make()
    board.sync(work=True)
    ask_review(board, github, 50)
    ask_review(board, github, 51, body="Fixes ada/owls#2")
    for number in (50, 51):
        github.check(number, "test")
    look_again(board)
    look_again(board)
    assert len(review_chats(board, 1)) == 1 and review_chats(board, 2) == []
    assert "another pull request" in waits_for(board, 2) and needs(board) == {}
    board.go_on()
    settle(board)
    look_again(board)
    settle(board)
    assert len(review_chats(board, 2)) == 1 and needs(board).keys() == {1, 2}
