"""The pull requests of others that the user has to review."""

from pathlib import Path

from banjo_bench import REPO, ask_review, git, last_of, push_review, waits_for


def test_a_review_chat_comes_when_all_checks_passed(reviewing, github):
    """Somebody asks the user to review a pull request. While a check runs or after one failed, there is no
    chat. When all passed, the card of the issue gets one. It starts with the links to the issue and the pull
    request, and the text of the pull request. The instructions ask for a review at a high level, without
    lint. The user answers start, and the agent reads the commit in a worktree of its own. Nothing is
    written on GitHub."""
    board = reviewing
    sha = ask_review(board, github, body="Closes #1\n\n<details>\nOwls hoot.")
    check = github.check(50, "test", None)
    board.look_again()
    board.look_again()
    assert board.review_chats() == [] and waits_for(board) == "Its checks still run."
    check |= {"status": "completed", "conclusion": "failure"}
    board.look_again()
    assert board.review_chats() == [] and "test" in waits_for(board)
    assert board.needs() == {}

    check["conclusion"] = "success"
    writes = len(github.writes)
    board.look_again()
    [chat] = board.review_chats()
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
    assert board.needs()[1][0::2] == ("review", f"/c/{chat.id}")
    assert "needs-you" in board.tags(1)

    tree = Path(f"{board.checkout}-reviews/pull-50")
    assert git(tree, "rev-parse", "HEAD") == sha and not git(tree, "branch", "--show-current")
    board.send_to(chat, "start")
    [chat] = board.review_chats()
    assert f"Worked in {tree}" in last_of(chat)
    board.look_again()
    assert len(board.review_chats()) == 1 and len(github.writes) == writes
    assert board.cards()[1].status == "in-review"


def test_with_work_issues_the_review_starts_by_itself(reviewing, github):
    """With WORK_ISSUES on, the agent reads the change before the user looks. For an author who cannot
    write to the repository, the user starts it, and the chat says why."""
    board = reviewing
    board.sync(work=True)
    ask_review(board, github, association="CONTRIBUTOR")
    github.check(50, "test")
    board.look_again()
    board.look_again()
    board.settle()
    [chat] = board.review_chats()
    assert "cannot write to the repository" in last_of(chat) and "needs-you" in board.tags(1)
    github.pulls[50]["requested_reviewers"] = []
    board.look_again()
    assert board.review_chats() == []

    ask_review(board, github)
    github.check(50, "test")
    board.look_again()
    board.look_again()
    board.settle()
    [chat] = board.review_chats()
    assert "Worked in" in last_of(chat) and "needs-you" in board.tags(1)
    assert "An agent read it" in board.needs()[1][1]


def test_one_review_chat_for_each_request(reviewing, github):
    """After the review, GitHub does not list the user any more: the tag goes, and the chat stays. A new
    request makes a new chat at the new commit. An offer that nobody answered follows new commits, and goes
    with the request. The worktree goes when the pull request is closed."""
    board = reviewing
    ask_review(board, github)
    github.check(50, "test")
    board.look_again()
    board.look_again()
    [first] = board.review_chats()

    other, tree = board.checkout.parent / "other", Path(f"{board.checkout}-reviews/pull-50")
    git(other, "commit", "--allow-empty", "-m", "more")
    sha = push_review(board, github)
    board.look_again()
    assert board.review_chats() == []  # the new commit has no checks yet
    github.check(50, "test")
    board.look_again()
    [second] = board.review_chats()
    assert second.id != first.id and git(tree, "rev-parse", "HEAD") == sha
    board.send_to(second, "start, and change NOTHING")

    github.pulls[50]["requested_reviewers"] = []
    board.look_again()
    assert board.needs() == {} and board.tags(1) == set() and tree.exists()
    assert "reviews_asked_of_you" not in board.status()[0]
    github.pulls[50]["requested_reviewers"] = [{"login": "ada"}]
    board.look_again()
    board.look_again()
    assert len(board.review_chats()) == 2

    github.pulls[50] |= {"state": "closed", "merged": True}
    board.look_again()
    assert [chat.id for chat in board.review_chats()] == [second.id]
    assert not tree.exists() and board.needs() == {}


def test_a_worktree_of_a_review_with_changes_stays(reviewing, github):
    """Somebody changed a file where the agent read. The worktree stays, and the status says why, until
    the change is gone."""
    board = reviewing
    ask_review(board, github)
    github.check(50, "test")
    board.look_again()
    board.look_again()
    tree = Path(f"{board.checkout}-reviews/pull-50")
    (tree / "owl.txt").write_text("a try")
    github.pulls[50]["state"] = "closed"
    board.look_again()
    assert tree.exists() and "not committed" in waits_for(board)
    git(tree, "checkout", ".")
    board.look_again()
    assert not tree.exists() and "reviews_asked_of_you" not in board.status()[0]


def test_what_starts_no_review(reviewing, github):
    """No chat comes for a draft, for a pull request that names no issue of the board, for one that asks
    somebody else, or with REVIEW_PULL_REQUESTS off."""
    board = reviewing
    ask_review(board, github, 50)
    ask_review(board, github, 51, body="See #1, which fixes nothing.")
    ask_review(board, github, 52)
    github.pulls[50]["draft"] = True
    github.pulls[52]["requested_reviewers"] = [{"login": "cleo"}]
    for number in (50, 51, 52):
        github.check(number, "test")
    board.look_again()
    board.look_again()
    assert board.review_chats() == [] and waits_for(board) == "It is a draft."
    board.owui.set_valves("banjo", REVIEW_PULL_REQUESTS=False)
    github.pulls[50]["draft"] = False
    board.look_again()
    assert board.review_chats() == []
    board.owui.set_valves("banjo", REVIEW_PULL_REQUESTS=True)
    board.look_again()
    board.look_again()
    assert len(board.review_chats()) == 1


def test_a_review_without_any_checks(reviewing, github):
    """In a repository without CI, the chat comes after 15 minutes. Before that, checks can still come. A
    workflow that runs holds it too, before its jobs show as checks."""
    board = reviewing
    sha = ask_review(board, github)
    board.look_again()
    board.look_again(300)
    assert board.review_chats() == [] and waits_for(board) == "No check ran yet."
    run = {"id": 1, "workflow_id": 1, "event": "push", "name": "CI", "conclusion": None}
    github.workflow_runs[sha] = [{**run, "status": "queued"}]
    board.look_again(900)
    assert board.review_chats() == [] and waits_for(board) == "Its checks still run."
    github.workflow_runs = {}
    board.look_again()
    [chat] = board.review_chats()
    assert "This commit has no checks" in str(chat.chat["history"]["messages"])


def test_a_hook_of_a_pull_request_does_not_run(reviewing, github):
    """A repository can keep Git's hooks in its own files, and anybody can change those in a pull
    request. Making the worktree of a review runs none."""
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
    board.look_again()
    board.look_again()
    assert len(board.review_chats()) == 1 and not ran.exists()


def test_reviews_start_one_after_the_other(board, github):
    """With WORK_ISSUES on, one agent reads at a time. While it reads, its card does not need the user. The
    next pull request waits for it."""
    github.add(1, "SLOW", "in-review", mine=False)
    github.add(2, "Other", "in-review", mine=False)
    board.make()
    board.sync(work=True)
    ask_review(board, github, 50)
    ask_review(board, github, 51, body="Fixes ada/owls#2")
    for number in (50, 51):
        github.check(number, "test")
    board.look_again()
    board.look_again()
    assert len(board.review_chats(1)) == 1 and board.review_chats(2) == []
    assert "another pull request" in waits_for(board, 2) and board.needs() == {}
    board.go_on()
    board.settle()
    board.look_again()
    board.settle()
    assert len(board.review_chats(2)) == 1 and board.needs().keys() == {1, 2}
