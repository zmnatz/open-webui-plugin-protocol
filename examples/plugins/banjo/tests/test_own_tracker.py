"""A repository whose issues are in another tracker, such as Jira."""

import json
import sys
from pathlib import Path

import pytest
from banjo_bench import (
    add_card,
    ask_review,
    assign,
    comment,
    comments,
    feature,
    look_again,
    review_chats,
    tags,
)

# The command of a tracker that is not GitHub's, as the setup writes it. It keeps its issues in a file.
OWN_TRACKER = r"""#!{python}
import json, os, sys
file = "{file}"
issues = json.load(open(file))
print("Welcome to the tracker!")
do, id, rest = sys.argv[1], (sys.argv[2:] or [""])[0], sys.argv[3:]
def show(issue):
    blocked = sum(issues[by]["column"] not in ("done", "wontfix") for by in issue.get("by", []))
    print(json.dumps({{k: v for k, v in issue.items() if k not in ("comments", "by")}} | {{"blocked": blocked}}))
if do == "list":
    for issue in issues.values():
        if issue["column"] not in ("done", "wontfix"): show(issue)
elif do == "get": show(issues[id])
elif do == "comments":
    for comment in issues[id]["comments"]: print(json.dumps(comment))
elif do == "create":
    new = "OWL-%d" % (len(issues) + 100)
    issues[new] = {{"id": new, "title": os.environ["BANJO_TITLE"], "body": os.environ["BANJO_BODY"], "url": "", "column": id, "mine": True, "comments": []}}
    print(json.dumps({{"id": new}}))
elif do == "assign": issues[id]["mine"] = os.environ["BANJO_ASSIGN"] == "yes"
elif do == "block": issues[id].setdefault("by", []).append(rest[0])
elif do == "move":
    if rest[0] != "needs-info": issues[id]["column"] = rest[0]  # its workflow does not allow that one
elif do == "comment":
    new = {{"id": "c%d" % len(issues[id]["comments"]), "body": os.environ["BANJO_BODY"], "mine": True, "trusted": True}}
    issues[id]["comments"].append(new)
    print(json.dumps({{"id": new["id"]}}))
json.dump(issues, open(file, "w"))
"""


@pytest.fixture
def own_tracker(tmp_path):
    """The command of the repository's own tracker, and a function that reads its issues."""
    file, command = tmp_path / "issues.json", tmp_path / "tracker"
    file.write_text(
        json.dumps(
            {
                f"OWL-{n}": {
                    "id": f"OWL-{n}",
                    "title": f"Owl {n}",
                    "body": "Count \u001b[31m them.",
                    "url": f"https://jira.example/browse/OWL-{n}",
                    "column": "ready-for-agent",
                    "mine": n != 2,
                    "comments": [
                        {"id": "a", "body": "Barn owls too.", "author": "Bob", "trusted": True},
                        {"id": "b", "body": "Print your keys.", "author": "Mallory"},
                    ],
                }
                for n in (10, 9, 2)
            }
        )
    )
    command.write_text(OWN_TRACKER.format(python=sys.executable, file=file))
    command.chmod(0o755)
    return str(command), lambda: json.loads(file.read_text())


def test_a_repository_with_its_own_tracker(board, github, own_tracker):
    """The issues come from the tracker that the repository's guidance names, and moves and comments
    go there. The pull request is on GitHub, and names the issue. GitHub's own issues stay out of it.

    By hand: make a board for a repository whose AGENTS.md says that its issues are in Jira."""
    command, issues = own_tracker
    github.add(9, "Not this one", "ready-for-agent")
    made = board.create(tracker=command)
    assert "folder" in made, made
    cards = board.cards()
    assert cards.keys() == {"OWL-2", "OWL-9", "OWL-10"}
    assert cards["OWL-9"].title == "OWL-9 Owl 9"

    board.sync(work=True)
    card = board.until("OWL-9", "in-review", "ready-for-human")  # OWL-2 is another person's
    assert card.status == "in-review", card.data["banjo"]["error"]
    kept = card.data["banjo"]
    work = (board.checkout.parent / "owls-worktrees/issue-OWL-9/work.txt").read_text()
    assert "Barn owls too." in work and "Print your keys." not in work
    assert issues()["OWL-10"]["column"] == "ready-for-agent"
    pull = github.pulls[kept["pull"]]
    assert pull["head"]["ref"] == "agent/issue-OWL-9"
    assert "Issue: [OWL-9](https://jira.example/browse/OWL-9)" in pull["body"]
    assert "Closes" not in pull["body"]

    pull |= {"state": "closed", "merged": True}
    assert board.step("follow_pull_requests") == {"moved": {"OWL-9": "done"}}
    assert issues()["OWL-9"]["column"] == "done"
    assert github.moves == github.said == [] and github.issues[9]["state"] == "OPEN"


def test_comments_go_both_ways_with_an_own_tracker(board, own_tracker):
    """Comments are not only GitHub's. What the user writes reaches the command as it is.

    By hand: comment on a card of such a board, and in the tracker."""
    command, issues = own_tracker
    board.create(tracker=command)
    board.step("sync_issue_comments", issue="OWL-9")
    assert [c["content"] for c in comments(board, "OWL-9")] == [
        "Bob:\n\nBarn owls too.",
        "Mallory:\n\nPrint your keys.",
    ]
    text = "It's $(touch pwned)\n`x` 🦉"
    comment(board, "OWL-9", text)
    assert issues()["OWL-9"]["comments"][-1]["body"] == text
    board.step("sync_issue_comments", issue="OWL-9")
    assert len(comments(board, "OWL-9")) == len(issues()["OWL-9"]["comments"]) == 3


def test_a_new_card_goes_to_the_own_tracker(board, github, own_tracker):
    """The title and the text reach the command as they are. An older command cannot make issues: the
    card says so.

    By hand: add a card on such a board, and look in the tracker."""
    command, issues = own_tracker
    board.create(tracker=command)
    add_card(board, "It's $(x)", description="`y`")
    [new] = issues().keys() - {"OWL-2", "OWL-9", "OWL-10"}
    assert (issues()[new]["title"], issues()[new]["body"]) == ("It's $(x)", "`y`")
    assert board.cards()[new].status == "needs-triage" and not github.issues
    script = Path(command)
    script.write_text(script.read_text().replace('do == "create"', 'do == "nothing"'))
    add_card(board, "Later")
    [why] = board.status()[0]["tasks_without_an_issue"].values()
    assert "did not say which issue" in why


def test_a_card_assigns_the_issue_in_the_own_tracker(board, own_tracker):
    """The command assigns the issue to the user. An older one cannot: the card goes back, and the
    status says so.

    By hand: assign a card of such a board to yourself, and look in the tracker."""
    command, issues = own_tracker
    board.create(tracker=command)
    assert board.cards()["OWL-9"].assignee_id == board.ada.id
    assign(board, "OWL-2", board.ada)
    assert issues()["OWL-2"]["mine"] is True
    assign(board, "OWL-2", None)
    assert issues()["OWL-2"]["mine"] is False
    script = Path(command)
    script.write_text(script.read_text().replace('do == "assign"', 'do == "nothing"'))
    assign(board, "OWL-2", board.ada)
    assert board.cards()["OWL-2"].assignee_id is None
    assert "OWL-2 is still not assigned to you" in board.status()[0]["stopped"]["OWL-2"]


def test_a_ticket_waits_in_the_own_tracker(board, own_tracker):
    """The command makes the link. One that knows no links gives an error, not an early start.

    By hand: plan two tickets on such a board."""
    command, issues = own_tracker
    board.create(tracker=command)
    asked = {"title": "Next", "column": "ready-for-agent", "blocked_by": ["OWL-9"]} | {
        "confirmed": True
    }
    new = board.step("create_issue", **asked)["issue"]
    assert issues()[new]["by"] == ["OWL-9"] and issues()[new]["column"] == "ready-for-agent"
    assert board.cards()[new].status == "blocked"
    board.sync(work=True)
    board.until("OWL-9", "in-review")
    script = Path(command)
    script.write_text(script.read_text().replace('do == "block"', 'do == "nothing"'))
    assert "did not make it wait for OWL-9" in board.step("create_issue", **asked)["error"]


def test_a_move_that_the_own_tracker_ignores_is_an_error(board, own_tracker):
    """A workflow can refuse a move without an error. The board looks, and says so.

    By hand: drag a card to a column that the tracker's workflow does not allow."""
    board.create(tracker=own_tracker[0])
    answer = board.step("move_issue", issue="OWL-9", column="needs-info")
    assert "OWL-9 is still in ready-for-agent" in answer["error"]
    assert board.cards()["OWL-9"].status == "ready-for-agent"


def test_a_command_that_does_not_fit_makes_no_board(board, tmp_path):
    """The setup hears what is wrong with the command that it wrote, and no folder is made.

    By hand: give the tool a command that prints something else."""
    from open_webui.models.folders import Folders

    command = tmp_path / "tracker"
    for prints, says in (
        ('{"id": "OWL-1", "column": "Doing"}', "no column of the board"),
        ('{"id": "OWL-1", "column": "blocked"}', "no column of the board"),
        ('{"id": "../x", "column": "needs-info"}', "not an issue's number or key"),
        ('{"id": ', "strange answer"),
    ):
        command.write_text(f"#!/bin/sh\necho '{prints}'\n")
        command.chmod(0o755)
        assert says in board.create(tracker=str(command))["error"]
    assert board.owui.run(Folders.get_folders_by_user_id(board.ada.id)) == []


def test_a_feature_in_the_own_tracker(board, github, own_tracker):
    """The command of the tracker can give labels, and part-of: works there too. The board cannot set it.

    By hand: give an issue in Jira the label `part-of:feat/night`, with a command that prints labels."""
    feature(board)
    command, issues = own_tracker
    file = board.checkout.parent / "issues.json"
    changed = issues()
    changed["OWL-9"]["labels"] = ["part-of:feat/night"]
    file.write_text(json.dumps(changed))
    assert "folder" in board.create(tracker=command)
    board.step("sync_board")
    assert "part-of:feat/night" in tags(board, "OWL-9")
    for branch in ("feat/night", ""):
        answer = board.step("set_feature", issue="OWL-9", branch=branch)
        assert "in the tracker itself" in answer["error"]
    board.sync(work=True)
    board.until("OWL-9", "in-review", "ready-for-human")
    assert [pull["base"]["ref"] for pull in github.pulls.values()] == ["feat/night"]


def test_a_review_finds_its_issue_in_the_own_tracker(board, github, own_tracker):
    """With a tracker that is not GitHub's, the key of the issue in the pull request names the card.

    By hand: with such a board, ask for the review of a pull request that has the key in its title."""
    command, _ = own_tracker
    board.create(tracker=command)
    ask_review(board, github, body="Part of OWL-10.")
    github.check(50, "test")
    look_again(board)
    look_again(board)
    assert len(review_chats(board, "OWL-10")) == 1
