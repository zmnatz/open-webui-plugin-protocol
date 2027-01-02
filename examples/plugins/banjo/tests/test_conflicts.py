"""The commits of a pull request: the latest base, conflicts, rebases and the push."""

import os
import subprocess
from pathlib import Path

import pytest
from banjo_bench import (
    FINISHED,
    commit,
    commit_of,
    git,
    land,
    later_turn,
    lose,
    requests_to,
    settle,
    subjects,
    tree_of,
    until_it_works,
)


def test_a_pull_request_starts_on_the_latest_base(board, github):
    """The base went on while the agent worked. The board puts the agent's commits on top of it before
    it opens the pull request, and does not ask the agent.

    By hand: start an issue, merge another pull request while the agent works, and look at the commits
    of the new pull request."""
    github.add(1, "SLOW work", "ready-for-agent")
    board.make()
    board.sync(work=True)
    until_it_works(board, 1)
    land(board, "other.txt")
    board.go_on()
    card = board.until(1, "in-review", "ready-for-human")
    assert card.status == "in-review", card.data["banjo"]["error"]
    assert subjects(board, 1) == ["feat: the work", "landed: other.txt", "latest", "first"]
    assert len(requests_to(board, 1)) == 1 and len(github.pulls) == 1
    # The board follows the checks of the commit that it pushed, not of the one before the rebase.
    [number] = github.pulls
    assert card.data["banjo"]["look"]["head"] == github.head(number)


def test_a_look_at_the_files_does_not_disturb_the_agent(board, github, monkeypatch):
    """The board looks at the changed files while the agent works. Git then wants to save what it learned
    in the index, and a commit of the agent at that moment fails. So the board does not save it. When a
    file changes during the look, `git diff` prints an error between its lines. The board leaves it out.

    By hand: none, the moment is too short."""
    other = board.checkout.parent / "other"
    (other / "owl.txt").write_text("hoot")
    git(other, "add", ".")
    git(other, "commit", "-m", "an owl")
    git(other, "push")
    github.add(1, "Work", "ready-for-agent")
    board.make()
    board.sync(work=True)
    board.until(1, "in-review")
    settle(board)
    tree = tree_of(board, 1)
    index = Path(git(tree, "rev-parse", "--path-format=absolute", "--git-path", "index").strip())
    os.utime(tree / "owl.txt", (1, 1))  # git has to look at the file again, and finds no change
    before = index.read_bytes()
    names = type(board.owui.tool("banjo").instance).start_issue.__globals__

    async def look(what):
        [found] = await names["load_boards"](board.ada.id)
        user = await names["owner_of"](board.ada.id)
        return await getattr(names["Machine"](user, found), what)(1)

    assert board.owui.run(look("changed_files")) == ["work.txt"]
    assert index.read_bytes() == before
    assert board.owui.run(look("finished_work")) == commit_of(board, 1)
    assert index.read_bytes() == before

    real = names["Machine"].git

    async def interrupted(machine, *arguments, **options):
        said = await real(machine, *arguments, **options)
        noise = "error: short read while indexing a.txt\n"
        return noise + said if "--numstat" in arguments else said

    monkeypatch.setattr(names["Machine"], "git", interrupted)
    assert board.owui.run(look("changed_files")) == ["work.txt"]


def test_the_agent_resolves_a_conflict_before_the_pull_request(board, github):
    """Git cannot join the work with the latest base. The agent gets the files in the same chat, and
    resolves the conflict. Only then there is a pull request.

    By hand: while an agent works, merge a change of the same lines."""
    github.add(1, "SLOW work", "ready-for-agent")
    board.make()
    board.sync(work=True)
    until_it_works(board, 1)
    land(board, "work.txt")
    board.go_on()
    card = board.until(1, "in-review", "ready-for-human")
    assert card.status == "in-review", card.data["banjo"]["error"]
    assert subjects(board, 1) == ["feat: the work", "landed: work.txt", "latest", "first"]
    _, again = requests_to(board, 1)
    assert "conflicts with the latest develop in work.txt" in again
    assert len(github.pulls) == 1 and github.said == []


@pytest.mark.parametrize(("how", "requests"), [("STUBBORN", 2), ("UNSURE", 1)])
def test_a_conflict_that_the_agent_does_not_resolve_goes_to_a_person(board, github, how, requests):
    """After two tries of the agent, or at once when it has a question, a person takes over. The
    worktree has the work as it was, and the schedule does not ask the agent again. When the person
    resolved the conflict, the work can be submitted.

    By hand: write in an issue that the agent must ask you about each conflict. While it works, merge
    a change of the same lines. The card goes to Ready for human, and the status names the files."""
    github.add(1, f"SLOW {how} work", "ready-for-agent")
    board.make()
    board.sync(work=True)
    until_it_works(board, 1)
    land(board, "work.txt")
    board.go_on()
    card = board.until(1, "ready-for-human", "in-review")
    settle(board)
    assert card.status == "ready-for-human" and github.pulls == {}
    assert "conflicts with the latest develop in work.txt" in card.data["banjo"]["error"]
    assert len(requests_to(board, 1)) == 1 + requests
    tree = tree_of(board, 1)
    assert git(tree, "status", "--porcelain") == ""
    assert git(tree, "branch", "--show-current") == "agent/issue-1"
    assert board.step("submit_issue") == {"moved": {}}
    assert len(requests_to(board, 1)) == 1 + requests
    assert "git rebase origin/develop" in board.step("submit_issue", issue=1)["error"]
    git(tree, "rebase", "-X", "theirs", "origin/develop")
    assert "pull_request" in board.step("submit_issue", issue=1)


def test_a_conflict_after_a_turn_with_the_user(board, github):
    """The agent finished in its chat with the user, and its work conflicts. It goes on in that chat,
    the card is in progress, and the end of that turn opens the pull request.

    By hand: with WORK_ISSUES off, start an agent, and merge a change of the same lines meanwhile."""
    github.add(1, "NOTHING yet", "ready-for-agent")
    board.make()
    board.sync(work=True)
    board.until(1, "ready-for-human")
    tree = tree_of(board, 1)
    (tree / "work.txt").write_text("mine")
    git(tree, "add", ".")
    commit(board, 1, "the work")
    land(board, "work.txt")
    later_turn(board, 1, FINISHED)
    assert board.step("submit_issue") == {"moved": {"1": "in-progress"}}
    assert board.until(1, "in-review", "ready-for-human").status == "in-review"
    assert len(github.pulls) == 1
    assert (1, ["in-progress"]) in github.moves[-2:]
    assert subjects(board, 1)[:2] == ["the work", "landed: work.txt"]


def test_a_conflict_of_a_lost_run(board, github):
    """The agent finished while Open-WebUI restarted, and its work conflicts. The board follows the
    agent again until the pull request is open.

    By hand: restart Open-WebUI in the last seconds of a run, after a merge of the same lines."""
    from open_webui.runs import has_active_runs

    github.add(1, "SLOW DESCRIBED", "ready-for-agent")
    board.make()
    board.sync(work=True)
    lose(board, 1)
    land(board, "work.txt")
    board.go_on()
    chat = board.cards()[1].data["banjo"]["chat"]
    board.wait(lambda: not board.owui.run(has_active_runs(None, chat)))
    assert board.step("recover_lost_runs") == {"moved": {"1": "in-progress"}}
    assert board.until(1, "in-review", "ready-for-human").status == "in-review"
    assert subjects(board, 1)[:2] == ["feat: the work", "landed: work.txt"]


def test_a_rebase_that_was_left_open_does_not_stop_another_try(board, github):
    """An agent was stopped in the middle of a rebase. The next one goes on in the same worktree.

    By hand: stop the agent while it resolves a conflict, and drag the card to Ready for agent. The
    issue gets a new chat."""
    github.add(1, "NOTHING yet", "ready-for-agent")
    board.make()
    board.sync(work=True)
    board.until(1, "ready-for-human")
    tree = tree_of(board, 1)
    (tree / "work.txt").write_text("mine")
    git(tree, "add", ".")
    commit(board, 1, "the work")
    land(board, "work.txt")
    git(tree, "fetch")
    with pytest.raises(subprocess.CalledProcessError):
        git(tree, "rebase", "origin/develop")
    github.issues[1]["labels"] = ["ready-for-agent"]
    assert "chat" in board.start(issue=1)


def test_a_rebase_that_git_refuses(board, github):
    """A rebase can fail without a conflict. The status says why, and nothing is pushed.

    By hand: add a hook `pre-rebase` that fails to the checkout, and merge something while an agent
    works. The card goes to Ready for human, with the text of the hook."""
    hook = board.checkout / ".git/hooks/pre-rebase"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\necho no rebase here\nexit 1\n")
    hook.chmod(0o755)
    github.add(1, "SLOW work", "ready-for-agent")
    board.make()
    board.sync(work=True)
    until_it_works(board, 1)
    land(board, "other.txt")
    board.go_on()
    card = board.until(1, "in-review", "ready-for-human")
    assert card.status == "ready-for-human" and github.pulls == {}
    assert "no rebase here" in card.data["banjo"]["error"]
    assert len(requests_to(board, 1)) == 1


def test_an_open_pull_request_keeps_its_commits(board, github):
    """A person can have read them. New commits of the agent go on top, also when the base went on.

    By hand: merge another pull request, and ask the agent for a change during the review."""
    github.add(1, "Work", "ready-for-agent")
    board.make()
    board.sync(work=True)
    board.until(1, "in-review")
    land(board, "other.txt")
    commit(board, 1, "what the review asked for")
    later_turn(board, 1, FINISHED)
    board.step("submit_issue")
    after = ["what the review asked for", "feat: the work", "latest", "first"]
    assert subjects(board, 1) == after


def test_a_branch_that_was_pushed_before_the_rebase(board, github):
    """GitHub took the commits, but not the pull request, and a person takes over. Then the base went
    on. The next try replaces its own old commits on GitHub, and never those of another person.

    By hand: use a connection that can only write issues, then one that can open pull requests."""
    github.refuse_pulls = True
    github.add(1, "Work", "ready-for-agent")
    board.make()
    board.sync(work=True)
    card = board.until(1, "ready-for-human")
    assert "403" in card.data["banjo"]["error"]
    assert subjects(board, 1)[0] == "feat: the work"
    github.refuse_pulls = False
    land(board, "other.txt")
    other = board.checkout.parent / "other"
    git(other, "fetch")
    git(other, "checkout", "agent/issue-1")
    git(other, "commit", "--allow-empty", "-m", "by a person")
    git(other, "push")
    assert "git push failed" in board.step("submit_issue", issue=1)["error"]
    assert github.pulls == {} and subjects(board, 1)[0] == "by a person"

    git(other, "push", "--force", "origin", "HEAD~1:agent/issue-1")
    answer = board.step("submit_issue", issue=1)
    assert "pull_request" in answer, answer
    assert subjects(board, 1)[:2] == ["feat: the work", "landed: other.txt"]


def test_work_that_is_on_the_base_already(board, github):
    """Somebody else merged the same change meanwhile. There is nothing left for a pull request.

    By hand: cherry-pick the agent's commit to the base before the agent has finished."""
    github.add(1, "NOTHING yet", "ready-for-agent")
    board.make()
    board.sync(work=True)
    board.until(1, "ready-for-human")
    tree = tree_of(board, 1)
    (tree / "same.txt").write_text("theirs")
    git(tree, "add", ".")
    commit(board, 1, "the same")
    land(board, "same.txt")
    assert "on develop already" in board.step("submit_issue", issue=1)["error"]
    assert github.pulls == {}
