"""Larger features: the label `part-of:<branch>`, the base of the work, and sub-issues."""

import pytest
from banjo_bench import (
    REPO,
    add_card,
    check_run,
    comment,
    commit,
    feature,
    filtered,
    follow,
    git,
    land,
    requests_to,
    subjects,
    tags,
    tree_of,
    until_it_works,
)
from fake_github import Refused


def test_an_issue_of_a_feature_is_worked_on_its_branch(board, github):
    """The label part-of:<branch> says that an issue is part of a larger feature. Its work starts from that
    branch, and its pull request goes into it, also when the branch went on meanwhile. The agent, the
    card, the tags and the status say so. After the merge, the issue is done.

    By hand: push a branch `feat/night`, and give an issue the labels `part-of:feat/night` and
    `ready-for-agent`. Look at its card, at the instructions in its chat, and at the base of its pull
    request."""
    feature(board)
    github.labels["part-of:feat/night"] = "Dark pages"
    github.add(1, "SLOW work", "ready-for-agent", "part-of:feat/night")
    github.add(2, "Other", "needs-info")
    board.make()
    board.sync(work=True)
    feature(board, file="moon.txt")
    land(board, "day.txt")  # on develop, and not in the feature
    assert (tree_of(board, 1) / "night.txt").exists()
    board.go_on()
    card = board.until(1, "in-review", "ready-for-human")
    assert card.status == "in-review", card.data["banjo"]["error"]
    [pull] = github.pulls.values()
    assert pull["base"]["ref"] == "feat/night"
    both = ["feat/night: moon.txt", "feat/night: night.txt", "latest", "first"]
    assert subjects(board, 1) == ["feat: the work", *both]

    [prompt] = requests_to(board, 1)
    assert "`feat/night` (Dark pages)" in prompt
    assert "part of a larger feature" in prompt and "`origin/feat/night`" in prompt
    assert "goes into it, and not into `develop`" in prompt
    assert card.description.startswith(
        f"https://github.com/{REPO}/issues/1\n\n**Part of the feature"
    )
    assert "part-of:feat/night" in tags(board, 1) and tags(board, 2) == set()
    assert filtered(board, "part-of:feat/night") == {1}
    assert board.status()[0]["features"] == {"feat/night": [1]}
    assert card.data["banjo"]["files"] == ["work.txt"]

    pull |= {"state": "closed", "merged": True}
    assert board.step("follow_pull_requests") == {"moved": {"1": "done"}}
    assert "features" not in board.status()[0]


def test_a_low_stakes_issue_of_a_feature_is_merged_into_it(board, github):
    """CI passed, so the board merges the pull request into the branch of the feature.

    By hand: add the label `low-stakes` to an issue of a feature, in a repository with CI. After CI
    passes, GitHub shows the merge into the branch of the feature."""
    feature(board)
    github.add(12, "Work", "ready-for-agent", "low-stakes", "part-of:feat/night")
    board.make()
    board.sync(work=True)
    number = board.until(12, "in-review").data["banjo"]["pull"]
    github.checks[github.head(number)] = [check_run()]
    follow(board)
    assert github.pulls[number]["merged"], board.cards()[12].data
    assert github.pulls[number]["base"]["ref"] == "feat/night"


@pytest.mark.parametrize(("into", "conflict"), [("feature", True), ("base", False)])
def test_a_feature_that_changes_during_the_work(board, github, into, conflict):
    """A person marks an issue as part of a feature while its agent works, or takes the mark away. The pull
    request has only the commits of the agent, and none of the branch that the work started from.

    By hand: while an agent works, give its issue the label of a feature. Look at the base and the commits
    of its pull request."""
    feature(board)
    land(board, "day.txt")  # on develop, and not in the feature
    mark = ["part-of:feat/night"]
    github.add(1, "SLOW work", "ready-for-agent", *(mark if into == "base" else []))
    board.make()
    board.sync(work=True)
    until_it_works(board, 1)
    if conflict and into == "feature":
        feature(board, file="work.txt")
    elif conflict:
        land(board, "work.txt")
    github.issues[1]["labels"] = ["in-progress", *(mark if into == "feature" else [])]
    board.go_on()
    card = board.until(1, "in-review", "ready-for-human")
    assert card.status == "in-review", card.data["banjo"]["error"]
    [pull] = github.pulls.values()
    night, day = ["feat/night: night.txt"], ["landed: day.txt"]
    clash = "feat/night: work.txt" if into == "feature" else "landed: work.txt"
    on = ([clash] if conflict else []) + (night if into == "feature" else day)
    assert pull["base"]["ref"] == ("feat/night" if into == "feature" else "develop")
    assert subjects(board, 1) == ["feat: the work", *on, "latest", "first"]
    _, *again = requests_to(board, 1)
    assert len(again) == conflict
    if conflict:  # with the branch of the feature, not with the base branch
        assert "conflicts with the latest feat/night in work.txt" in again[0]
        assert "`git rebase" in again[0] and "origin/feat/night" in again[0]


def test_a_prepared_chat_follows_the_feature(board, github):
    """With WORK_ISSUES off, a prepared chat waits. When its issue becomes part of a feature, the unused
    worktree and the instructions change. An agent that works keeps its branch.

    By hand: with WORK_ISSUES off, label an issue `ready-for-agent`, and sync. Then ask in a chat to make
    it part of a feature, and sync. Read the instructions in its chat."""
    feature(board)
    land(board, "day.txt")
    github.add(1, "Work", "ready-for-agent")
    board.make()
    board.sync()
    assert (tree_of(board, 1) / "day.txt").exists()
    answer = board.step("set_feature", issue="1", branch="feat/night")
    assert answer == {"issue": 1, "pull_request_goes_into": "feat/night"}
    assert github.issues[1]["labels"] == ["ready-for-agent", "part-of:feat/night"]
    assert "starts from feat/night" in github.labels["part-of:feat/night"]
    github.issues[1]["updated_at"] = "later"
    board.sync()
    tree = tree_of(board, 1)
    assert (tree / "night.txt").exists() and not (tree / "day.txt").exists()
    [prompt] = requests_to(board, 1)
    assert "merge --ff-only origin/feat/night" in prompt

    answer = board.step("set_feature", issue="1")
    assert answer["pull_request_goes_into"] == "develop"
    assert github.issues[1]["labels"] == ["ready-for-agent"]
    assert "part-of:feat/night" not in tags(board, 1)
    github.issues[1]["updated_at"] = "even later"
    board.sync()
    assert (tree / "day.txt").exists() and not (tree / "night.txt").exists()
    assert "part of a larger feature" not in requests_to(board, 1)[0]


def test_what_cannot_be_a_feature(board, github):
    """The branch of a feature must be on GitHub, because no work can start from it otherwise. An issue
    goes into one branch only. An agent that works keeps its branch until somebody stops it.

    By hand: ask in a chat to make an issue part of a branch that is not there. Then give an issue two
    labels that start with `part-of:`, and start it."""
    feature(board)
    github.add(1, "HANG", "ready-for-agent")
    board.make()
    for branch, why in {
        "feat/gone": "origin/develop:refs/heads/feat/gone",
        "$(owls)": "is not the name of a branch",
        "f" * 60: "at most 42 characters",
        "develop": "is the base branch",
    }.items():
        assert why in board.step("set_feature", issue="1", branch=branch)["error"]
    assert github.writes == []
    board.sync(work=True)
    assert "stop it first" in board.step("set_feature", issue="1", branch="feat/night")["error"]
    board.step("stop_issue", issue="1")
    board.until(1, "ready-for-human")

    github.add(2, "Two", "ready-for-agent", "part-of:feat/night", "part-of:feat/day")
    github.add(3, "Gone", "ready-for-agent", "part-of:feat/gone")
    board.sync(work=True)
    card = board.until(2, "ready-for-human")
    assert "part of more than one feature" in card.data["banjo"]["error"]
    assert "**Part of more than one feature:**" in card.description
    board.sync(work=True)
    card = board.until(3, "ready-for-human")
    assert card.data["banjo"]["error"] == "There is no branch feat/gone on GitHub."


def test_a_sub_issue_is_part_of_the_feature_of_its_parent(board, github):
    """The sync gives the label of an open parent to its sub-issues, also over more than one step. One with
    a feature of its own keeps it, and work that is under way is left alone.

    By hand: on GitHub, give an issue with sub-issues the label of a feature, and sync."""
    here, elsewhere = (
        {"parent_issue_url": f"https://api.github.com/repos/{repo}/issues/1"}
        for repo in (REPO, "ada/bats")
    )
    github.add(1, "Night mode", "ready-for-human", "part-of:feat/night")
    github.add(2, "Child", "ready-for-agent", "bug", **here)
    two = {"parent_issue_url": f"https://api.github.com/repos/{REPO}/issues/2"}
    github.add(3, "Child of the child", "needs-triage", **two)
    github.add(4, "Own", "needs-triage", "part-of:feat/day", **here)
    github.add(5, "Under way", "in-review", **here)
    github.add(6, "Of another repository", "needs-triage", **elsewhere)
    three = {"parent_issue_url": f"https://api.github.com/repos/{REPO}/issues/7"}
    github.add(7, "Its own parent", "needs-triage", **three)
    board.make()
    board.step("sync_board")
    found = {n: [x for x in i["labels"] if "part-of" in x] for n, i in github.issues.items()}
    night, day = ["part-of:feat/night"], ["part-of:feat/day"]
    assert found == {1: night, 2: night, 3: night, 4: day, 5: [], 6: [], 7: []}
    assert github.issues[2]["labels"] == ["ready-for-agent", "bug", *night]
    assert len(github.moves) == 2  # and not again at the second sync
    assert tags(board, 3) == set(night)


def test_a_new_card_with_the_tag_of_a_feature(board, github):
    """The tag is the same word as the label, so a new card can have it, and the issue gets the label. A
    branch that is not there makes no issue, and the status says why. On a card that has an issue, the label
    decides: a tag that a person changes goes back.

    By hand: add a card with the tag `part-of:feat/night`, and look at the labels of its issue."""
    feature(board)
    board.make()
    add_card(board, "Moon", tags=["part-of:feat/night", "mine"])
    assert github.issues[1]["labels"] == ["part-of:feat/night", "needs-triage"]
    assert "part-of:feat/night" in github.labels
    assert tags(board, 1) == {"part-of:feat/night", "mine"}
    add_card(board, "Sun", tags=["part-of:feat/gone"])
    assert len(github.issues) == 1
    assert "no branch feat/gone" in board.status()[0]["tasks_without_an_issue"]["Sun"]

    api, url = board.owui.client(board.ada), f"/api/v1/tasks/id/{board.cards()[1].id}/tags"
    api.request("DELETE", url, json={"name": "part-of:feat/night"}).raise_for_status()
    api.post(url, json={"name": "part-of:feat/day"}).raise_for_status()
    board.step("sync_board")
    assert tags(board, 1) == {"part-of:feat/night", "mine"}


def test_a_chat_makes_an_issue_of_a_feature(board, github):
    """The first call says where the pull request would go, and makes nothing. The second one makes the
    label and the issue. The label can also come as one of the labels.

    By hand: ask in a chat for an issue that is part of `feat/night`."""
    feature(board)
    board.make()
    asked = {"title": "Moon", "feature": "feat/night"}
    first = board.step("create_issue", **asked)["not_made_yet"]
    assert first["pull_request_goes_into"] == "feat/night"
    assert first["labels"] == ["part-of:feat/night"]
    assert "part-of:feat/night" not in github.labels and not github.issues
    made = board.step("create_issue", confirmed=True, **asked)
    assert made["labels"] == ["part-of:feat/night"] and "part-of:feat/night" in github.labels
    first = board.step("create_issue", title="Sun", labels=["part-of:feat/night"])
    assert first["not_made_yet"]["pull_request_goes_into"] == "feat/night"
    assert (
        board.step("create_issue", title="x")["not_made_yet"]["pull_request_goes_into"] == "develop"
    )
    assert (
        "no branch feat/gone" in board.step("create_issue", title="x", feature="feat/gone")["error"]
    )


def test_the_agent_hears_of_features_that_an_issue_can_belong_to(board, github):
    """Nobody marked the issue. Its agent gets the features that are there, with what their labels say, and
    asks if the issue belongs to one. One whose branch is gone is not among them.

    By hand: with a label `part-of:feat/night` in the repository, start an issue without it. Read the
    instructions in its chat."""
    feature(board)
    github.labels["part-of:feat/night"] = "Dark pages"
    github.labels["part-of:feat/gone"] = "Merged long ago"
    github.add(1, "Work", "ready-for-agent")
    board.make()
    board.sync(work=True)
    board.until(1, "in-review")
    [prompt] = requests_to(board, 1)
    assert "- `feat/night`: Dark pages\n\nThis issue is not marked" in prompt
    assert "commit nothing, and end with the question" in prompt and "feat/gone" not in prompt
    assert [pull["base"]["ref"] for pull in github.pulls.values()] == ["develop"]


def test_a_triage_reads_the_branch_of_the_feature(board, github, triage):
    """The agent reads the code of the feature. Without the label, it hears which features there are. The
    label changes what it reads, so the triage can run again.

    By hand: ask for the triage of an issue, give it the label of a feature, and ask again."""
    feature(board)
    github.labels["part-of:feat/night"] = None
    github.add(1, "CLEAR", "needs-triage")
    board.make()
    triage()
    copy = board.checkout.parent / "owls-triage/issue-1"
    assert not (copy / "night.txt").exists()
    prompt = (copy / "work.txt").read_text()
    assert "- `feat/night`\n" in prompt and "ask about that too" in prompt
    github.issues[1]["labels"].append("part-of:feat/night")
    assert "unchanged" not in triage()
    assert (copy / "night.txt").exists()
    assert "part of a larger feature" in (copy / "work.txt").read_text()


@pytest.mark.parametrize("how", ["forced", "deleted"])
def test_the_commits_of_an_old_feature_stay_behind(board, github, how):
    """The branch that the work started from was rewritten or deleted, and the issue is no part of the
    feature any more. The pull request still has only the commits of the agent.

    By hand: while an agent works an issue of a feature, delete the branch of the feature and the label.
    The pull request goes into the base branch, without the commits of the feature."""
    feature(board)
    github.add(1, "SLOW work", "ready-for-agent", "part-of:feat/night")
    board.make()
    board.sync(work=True)
    other = board.checkout.parent / "other"
    if how == "forced":
        git(other, "checkout", "feat/night")
        git(other, "commit", "--amend", "-m", "rewritten")
        git(other, "push", "--force", "origin", "feat/night")
        git(other, "checkout", "develop")
    else:
        git(other, "push", "origin", ":feat/night")
    git(board.checkout, "fetch", "--prune", "origin")
    github.issues[1]["labels"] = ["in-progress"]
    board.go_on()
    card = board.until(1, "in-review", "ready-for-human")
    assert card.status == "in-review", card.data["banjo"]["error"]
    assert subjects(board, 1) == ["feat: the work", "latest", "first"]


def test_a_label_does_not_stop_an_open_pull_request(board, github):
    """The pull request keeps its base, so later commits reach it also when the label of its issue is wrong.

    By hand: give the issue of an open pull request a label with a branch that is not there. Ask the agent
    in its chat for another change. The pull request gets the commit."""
    github.add(1, "DESCRIBED", "ready-for-agent")
    board.make()
    board.sync(work=True)
    board.until(1, "in-review")
    github.issues[1]["labels"] += ["part-of:feat/gone", "part-of:feat/night"]
    board.sync(work=True)
    tree = tree_of(board, 1)
    (tree / "more.txt").write_text("more")
    git(tree, "add", ".")
    commit(board, 1, "more")
    assert "pull_request" in board.step("submit_issue", issue=1)
    assert subjects(board, 1)[0] == "more"
    [number] = github.pulls
    github.check(number, "test", "failure")
    board.step("follow_pull_requests")
    card = board.until(1, "in-review", "ready-for-human")
    assert card.status == "in-review", card.data["banjo"]["error"]


def test_an_answer_that_the_issue_is_part_of_a_feature(board, github):
    """The agent asked, and built nothing. The user gives the label and answers with a comment. The agent
    goes on in the same chat, on the branch of the feature, and the message says so.

    By hand: let an agent ask whether its issue belongs to a feature. Ask in a chat to make it part of it,
    and write "yes" on the card."""
    feature(board)
    github.add(1, "NOTHING QUESTION", "ready-for-agent")
    board.make()
    board.sync(work=True)
    board.until(1, "ready-for-human")
    board.step("set_feature", issue="1", branch="feat/night")
    comment(board, 1, "Yes, build it there.")
    assert (tree_of(board, 1) / "night.txt").exists()
    last = requests_to(board, 1)[-1]
    assert last.startswith("Yes, build it there.") and "starts from `feat/night` now" in last


def test_features_that_cannot_be_read_stop_nothing(board, github, monkeypatch):
    """The list of features only helps the agent. Without it, the work starts all the same.

    By hand: there is nothing to see. The log of Open-WebUI says it."""
    github.add(1, "Work", "ready-for-agent")
    board.make()
    read = github.read

    def refuse(path, query):
        if path.endswith("/labels"):
            raise Refused(502, "Server Error")
        return read(path, query)

    monkeypatch.setattr(github, "read", refuse)
    board.sync(work=True)
    assert board.until(1, "in-review", "ready-for-human").status == "in-review"


def test_a_sub_issue_taken_out_of_a_feature(board, github):
    """The parent still has the label, so the answer says what else to change.

    By hand: ask in a chat to take a sub-issue out of the feature of its parent."""
    parent = {"parent_issue_url": f"https://api.github.com/repos/{REPO}/issues/1"}
    github.add(1, "Night mode", "ready-for-human", "part-of:feat/night")
    github.add(2, "Child", "needs-triage", **parent)
    board.make()
    answer = board.step("set_feature", issue="2")
    assert "sub-issue of #1" in answer["but_first"]
