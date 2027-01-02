"""The label `low-stakes`: when the board merges a pull request itself, and when it does not."""

from banjo_bench import (
    by_itself,
    check_run,
    commit,
    follow,
    git,
    later,
    low_stakes,
    needs,
    not_merged,
    said,
    settle,
    tags,
    tree_of,
)


def test_a_low_stakes_issue_is_merged_when_ci_passes(board, github):
    """With `low-stakes`, the board merges the pull request once CI passed, finishes the issue and
    says why. CI can be checks, statuses or runs of a workflow. Until it passed, the board waits.

    By hand: label an issue `ready-for-agent` and `low-stakes`, in a repository with CI."""
    number, sha = low_stakes(board, github)
    for kind, running, passed in (
        ("statuses", {"context": "ci", "state": "pending"}, {"context": "ci", "state": "success"}),
        ("workflow_runs", check_run(conclusion=None), check_run()),
        ("checks", check_run(conclusion=None), check_run()),
    ):
        ci = getattr(github, kind)
        ci[sha] = [running]
        follow(board)
        assert "CI still runs" in not_merged(board), kind
        ci[sha] = [passed]
        if kind != "checks":  # the board tries to merge, and GitHub does not let it yet
            github.refuse_merge = True
            board.step("follow_pull_requests")
            assert "approving review" in not_merged(board), kind
            del ci[sha]
    assert not github.pulls[number]["merged"]
    github.refuse_merge = False
    assert board.step("follow_pull_requests") == {"moved": {"12": "done"}}
    assert github.pulls[number]["merged"] and github.pulls[number]["merge_method"] == "squash"
    assert github.issues[12]["state"] == "closed"
    assert "CI passed" in said(github)[-1] and "`low-stakes`" in said(github)[-1]


def test_a_low_stakes_issue_without_ci_is_left_to_a_person(board, github):
    """With no CI, the board ignores the label, says so once, and asks for CI. It waits first: the
    checks of a new pull request can take a moment to show. A check that was skipped tested nothing.

    By hand: label an issue `low-stakes` in a repository without CI."""
    number, _ = low_stakes(board, github)
    follow(board, seconds=300)
    assert not github.said
    later(board)
    board.step("follow_pull_requests")
    board.step("follow_pull_requests")
    [comment] = said(github)
    assert "ignores `low-stakes`" in comment and "set up CI" in comment
    assert not github.pulls[number]["merged"] and board.cards()[12].status == "in-review"
    assert "set up CI" in not_merged(board)
    # A new commit does not say it again.
    tree = tree_of(board, 12)
    git(tree, "commit", "--allow-empty", "-m", "more")
    git(tree, "push", "origin", "HEAD")
    github.checks[github.head(number)] = [check_run(conclusion="skipped")]
    follow(board)
    assert not github.pulls[number]["merged"] and "set up CI" in not_merged(board)
    assert len(said(github)) == 1


def test_a_low_stakes_pull_request_that_needs_a_person(board, github):
    """A failed check, a change of CI itself, a refusal of GitHub, or a review that asks for changes: the
    pull request stays. The status says why, and the issue says it once for a commit. When the board
    cannot read the checks, only the status says it.

    By hand: break a test in a low-stakes pull request. Or use a token for `gh` that cannot read
    checks."""
    number, sha = low_stakes(board, github)
    by_itself(board, work=False)  # with it on, the agent repairs a failed check and a review
    github.checks[sha] = [check_run()]
    github.hide_checks = True
    assert "error" not in follow(board)
    assert "not accessible" in not_merged(board) and not github.said
    github.hide_checks = False

    def says(why, *checks) -> None:
        """A new commit with these checks, and CI that passed, stays for this reason."""
        before = len(said(github))
        commit(board, 12, "more")
        git(tree_of(board, 12), "push", "origin", "HEAD")
        github.checks[github.head(number)] = [check_run(), *checks]
        follow(board)
        board.step("follow_pull_requests")
        assert why in not_merged(board) and not github.pulls[number]["merged"]
        [comment] = said(github)[before:]
        assert why in comment

    says("CI failed: lint", check_run("lint", "failure"))
    github.files[number] = ["src/a.py", ".github/workflows/ci.yml"]
    says("changes the CI")
    del github.files[number]
    github.refuse_merge = True
    says("approving review")
    github.review(number, "CHANGES_REQUESTED", login="bob")
    github.review(number, "COMMENTED", login="bob")
    says("asked for changes")
    assert board.cards()[12].status == "in-review"


def test_what_the_board_does_not_merge(board, github):
    """Without the label or with the valve off, and when the branch is not what the worktree has, a
    passed CI merges nothing. When all of that is right again, the board merges, in a way that the
    repository allows.

    By hand: remove the label before CI is done."""
    number, sha = low_stakes(board, github)
    pull, tree = github.pulls[number], tree_of(board, 12)
    github.allowed = ["merge_commit", "rebase_merge"]
    github.checks[sha] = [check_run()]

    def stays():
        follow(board)
        assert not pull["merged"]

    board.owui.set_valves("banjo", WORK_ISSUES=True, MERGE_LOW_STAKES=False)
    stays()
    board.owui.set_valves("banjo", WORK_ISSUES=True, MERGE_LOW_STAKES=True)
    pull["draft"] = True
    stays()
    pull["draft"], pull["base"]["ref"] = False, "main"
    stays()
    pull["base"]["ref"] = "develop"
    github.issues[12]["labels"].remove("low-stakes")
    stays()
    github.issues[12]["labels"].append("low-stakes")
    board.step("sync_board")
    (tree / "mine.txt").write_text("not committed")
    stays()
    (tree / "mine.txt").unlink()
    other = board.checkout.parent / "other"
    git(other, "fetch")
    git(other, "checkout", "agent/issue-12")
    git(other, "commit", "--allow-empty", "-m", "by a person")
    git(other, "push")
    github.checks[github.head(number)] = [check_run()]
    stays()
    assert "worktree differ" in not_merged(board)
    git(tree, "pull", "origin", "agent/issue-12")
    assert board.step("follow_pull_requests") == {"moved": {"12": "done"}}
    assert pull["merge_method"] == "merge"


def test_a_low_stakes_merge_whose_answer_got_lost(board, github):
    """A lost answer is still a merge. A label with capitals counts, a newer run of a workflow replaces
    a cancelled one, and a repository that only allows a rebase gets one.

    By hand: allow only rebase merging in the repository's settings, and write the label as
    `Low-Stakes`. The lost answer is not practical."""
    number, sha = low_stakes(board, github)
    github.issues[12]["labels"] = ["in-review", "Low-Stakes"]
    board.step("sync_board")
    github.allowed, github.lose_merge = ["rebase_merge"], True
    github.workflow_runs[sha] = [check_run(id=2), check_run(conclusion="cancelled", id=1)]
    assert follow(board) == {"moved": {"12": "done"}}
    assert github.pulls[number]["merge_method"] == "rebase"
    assert len(said(github)) == 1 and "CI passed" in said(github)[0]


def test_the_repository_gets_the_low_stakes_label(board, github):
    """The board makes the label, so that a person can choose it on GitHub.

    By hand: make a board, and look at the repository's labels."""
    board.make()
    assert "CI passes" in github.labels["low-stakes"]


def test_a_low_stakes_pull_request_is_repaired_and_then_merged(board, github):
    """With WORK_ISSUES on, the agent repairs a failed check of a low-stakes pull request too. When CI
    passes, the board merges it. All that time it does not need the user.

    By hand: label an issue `low-stakes`, let its check fail one time, and wait."""
    number, sha = low_stakes(board, github)
    by_itself(board)
    github.check(number, "test", "failure")
    board.step("follow_pull_requests")
    board.until(12, "in-review")
    settle(board)
    assert github.head(number) != sha
    github.check(number, "test")
    board.step("follow_pull_requests")
    assert needs(board) == {} and tags(board, 12) == set()
    later(board)
    assert board.step("follow_pull_requests") == {"moved": {"12": "done"}}
    assert github.pulls[number]["merged"] and len(said(github)) == 1
