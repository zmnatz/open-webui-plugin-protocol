"""The webhook: who can wake the board, and when the schedule reads the site."""

import json
import time

from banjo_bench import (
    ADDRESS,
    answer_in,
    ask_review,
    check_run,
    comments,
    deliver,
    later,
    look_again,
    low_stakes,
    review_chats,
    settle,
    tags,
    tick,
    until_it_waits,
    waited,
)


def connect(board, github, arrives=True) -> dict:
    """Connect the board's webhook. Returns the one that GitHub has. GitHub sends a ping at once."""
    answer = board.step("connect_webhook", url=ADDRESS)
    assert "address" in answer, answer
    [hook] = github.hooks.values()
    if arrives:
        assert deliver(board, hook, "ping").status_code == 202
        settle(board)
    return hook


def test_a_change_on_github_arrives_at_once(board, github):
    """GitHub tells the board about a change, and the board follows it without the schedule: the card
    moves, a new comment comes, a ready issue gets its chat, and a merge finishes the issue.

    By hand: ask for the webhook in a chat with the tool, on an Open-WebUI that GitHub can reach. Then
    change a label on GitHub, and look at the card."""
    github.add(1, "DESCRIBED owls", "needs-info")
    board.make()
    hook = connect(board, github)
    assert {"issues", "issue_comment", "issue_dependencies", "pull_request"} < set(hook["events"])
    assert {"pull_request_review", "check_suite"} < set(hook["events"])
    assert hook["config"]["content_type"] == "json" and hook["config"]["insecure_ssl"] == "0"

    github.issues[1]["labels"] = ["ready-for-agent"]
    github.say(1, "Barn owls too.")
    assert deliver(board, hook).status_code == 202
    settle(board)
    assert board.cards()[1].status == "ready-for-agent"
    assert [c["content"] for c in comments(board, 1)] == ["Barn owls too."]
    assert board.status()[0]["waiting_for_your_start"].keys() == {"1"}

    answer_in(board, 1, "start")
    settle(board)
    [pull] = github.pulls.values()
    pull |= {"state": "closed", "merged": True}
    deliver(board, hook, "pull_request")
    settle(board)
    assert board.cards()[1].status == "done"


def test_only_github_can_wake_the_board(board, github, reads):
    """The address is open to the internet. Without the signature that only GitHub can make, the answer
    is the same as for a board that is not there, and nothing happens. A board without a webhook has no
    secret, and an empty one does not count as a secret that everybody knows.

    By hand: send a request to the address with curl. The answer is 404."""
    folder = board.make()
    before = len(reads)
    config = {"url": f"{ADDRESS}/banjo/github/{folder}", "secret": ""}
    unsigned = [deliver(board, {"config": config})]
    settle(board)
    assert len(reads) == before

    hook = connect(board, github)
    before = len(reads)
    other = {"config": {**hook["config"], "url": f"{ADDRESS}/banjo/github/nowhere"}}
    unsigned += [deliver(board, hook, signature=s) for s in ("", "sha256=", "sha256=0", "sha1=00")]
    unsigned.append(deliver(board, {"config": {**hook["config"], "secret": "guess"}}))
    unsigned.append(deliver(board, {"config": {**hook["config"], "secret": ""}}))
    unsigned.append(deliver(board, other))
    assert {(answer.status_code, answer.text) for answer in unsigned} == {
        (404, '{"detail":"Not Found"}')
    }
    settle(board)
    assert len(reads) == before
    assert deliver(board, hook, body=b" " * (25 * 1024 * 1024 + 1)).status_code == 413


def test_with_a_webhook_the_schedule_leaves_github_alone(board, github, reads, monkeypatch):
    """Once a delivery arrived, the schedule reads GitHub once an hour, because GitHub does not send a
    lost delivery again. Before that, and after a step that failed or a deploy, it reads at each turn.

    By hand: connect the webhook, and look at the card of an issue that changes while Open-WebUI is
    off. After the start, the card is right."""
    github.add(1, "Work", "needs-info")
    board.make()
    connect(board, github, arrives=False)
    assert "no delivery" in board.status()[0]["webhook"]
    for _ in range(2):
        before = len(reads)
        tick(board)
        assert len(reads) > before

    [hook] = github.hooks.values()
    deliver(board, hook, "ping")
    settle(board)
    assert board.status()[0]["webhook"] == "works"
    before = len(reads)
    tick(board)
    assert len(reads) == before

    board.sync()  # a person who saves the valves wants to see what they do
    assert len(reads) > before

    github.strange = True
    deliver(board, hook)
    settle(board)
    github.strange, before = False, len(reads)
    tick(board)
    assert len(reads) > before
    before = len(reads)
    tick(board)
    assert len(reads) == before

    board.owui.run(board.plugin.instance.restart())  # new code can have other columns
    tick(board)
    assert len(reads) > before
    before = len(reads)

    clock = type(board.plugin.instance).sync.__globals__
    later = time.time() + 3700
    monkeypatch.setitem(clock, "now", lambda: int(later))
    tick(board)
    assert len(reads) > before


def test_the_schedule_sees_that_an_agent_waits_for_long(board, github, reads):
    """GitHub sends nothing when an agent has waited for WAIT_FOR_ANSWER_MINUTES. The schedule finds it,
    looks at the board once, and starts the next issue.

    By hand: connect the webhook, set WAIT_FOR_ANSWER_MINUTES to 1, and label two issues, of which the
    first one leaves a decision open. Do not answer. The second one starts at the next turn of the
    schedule after that minute, and not an hour later."""
    github.add(1, "ASKS", "ready-for-agent")
    github.add(2, "HANG", "needs-info")
    board.make()
    connect(board, github)
    board.sync(work=True)
    until_it_waits(board, 1)
    walks = board.owui.app.state.banjo_walks.read
    github.issues[2]["labels"] = ["ready-for-agent"]
    tick(board)  # the last look at GitHub was a moment ago
    assert board.cards()[2].status == "needs-info"
    board.step("sync_board")
    waited(board, 1, minutes=16)
    [folder] = walks
    walks[folder] = int(time.time()) - 600  # the last look was before the wait was long enough
    tick(board)
    assert board.cards()[2].status == "in-progress"
    github.add(3, "Work", "ready-for-agent")
    board.step("sync_board")
    before = len(reads)
    tick(board)
    assert len(reads) == before


def test_with_a_webhook_a_low_stakes_pull_request_is_still_watched(board, github, reads):
    """No delivery says that CI is done, so the schedule reads GitHub at each turn until it is.

    By hand: connect the webhook, and label an issue `low-stakes`."""
    number, sha = low_stakes(board, github)
    github.checks[sha] = [check_run(conclusion=None)]
    deliver(board, connect(board, github, arrives=False), "ping")
    settle(board)
    later(board)
    before = len(reads)
    tick(board)
    assert len(reads) > before
    github.checks[sha] = [check_run()]
    tick(board)
    assert github.pulls[number]["merged"]
    before = len(reads)
    tick(board)
    tick(board)
    assert len(reads) <= before + 1


def test_the_schedule_takes_over_when_deliveries_fail(board, github, reads):
    """GitHub says that its last delivery did not arrive, or somebody removed the webhook. The board
    reads at each turn of the schedule again, until a delivery arrives. That one counts, also while GitHub
    still has the answer to the old one.

    By hand: connect the webhook, delete it on GitHub, save the valves, and ask for
    the status."""
    board.make()
    hook = connect(board, github)
    for problem in ("it fails", "it is gone"):
        if problem == "it fails":
            hook["last_response"] = {"code": 502, "status": "failed", "message": "Bad Gateway"}
        else:
            github.hooks.clear()
        board.sync()
        assert "no delivery" in board.status()[0]["webhook"], problem
        before = len(reads)
        tick(board)
        assert len(reads) > before, problem
        deliver(board, hook)
        settle(board)
        assert board.status()[0]["webhook"] == "works", problem


def test_many_deliveries_are_one_more_look(board, github, reads):
    """One change on GitHub can send several deliveries, and the board's own changes send some, too.
    Those that come while the board looks cause one more look, and not one each.

    By hand: none, the log of Open-WebUI would have to show it."""
    board.make()
    hook = connect(board, github)
    before = len(reads)
    deliver(board, hook)
    settle(board)
    one = len(reads) - before
    before = len(reads)
    github.one_answer.clear()  # the first look waits for GitHub
    for _ in range(8):
        assert deliver(board, hook).status_code == 202
    github.one_answer.set()
    settle(board)
    assert one <= len(reads) - before <= 2 * one


def test_a_webhook_is_made_again_and_removed(board, github):
    """Another call replaces the board's own webhook, and leaves those of others. Removing it makes the
    schedule read again. Without the rights of an admin, the answer says what is missing.

    By hand: connect the webhook two times, look at the settings of the repository, and remove it."""
    folder = board.make()
    theirs = {"config": {"url": "https://ci.example/hook"}, "events": ["push"]}
    github.hooks[1] = {"id": 1, "active": True, "last_response": {"code": 200}, **theirs}
    board.owui.config["webui.url"] = "https://other.example/"
    made = board.step("connect_webhook")
    assert made["address"] == f"https://other.example/banjo/github/{folder}"
    first = max(github.hooks)
    secret = github.hooks[first]["config"]["secret"]
    assert len(secret) >= 32 and secret not in json.dumps([made, board.status()])
    board.step("connect_webhook", url=ADDRESS)
    assert len(github.hooks) == 2 and first not in github.hooks
    assert github.hooks[max(github.hooks)]["config"]["secret"] != secret

    assert board.step("connect_webhook", remove=True) == {"webhook": "removed"}
    assert list(github.hooks) == [1] and "webhook" not in board.status()[0]

    for url in ("http://chat.example", "chat.example", "https://"):
        assert "https" in board.step("connect_webhook", url=url)["error"]
    github.not_admin = True
    assert "admin of the repository" in board.step("connect_webhook", url=ADDRESS)["error"]
    assert "webhook" not in board.status()[0]


def test_the_schedule_follows_checks_with_a_webhook(board, github, reads):
    """The webhook reports a review and the end of the checks. One from an older version gets these
    events, and keeps its others. GitHub does not report every kind of check, so the schedule also looks
    at each turn while a pull request waits for its checks. A report about checks that concern no card
    in review does nothing.

    By hand: connect the webhook, and let an agent open a pull request. The tag comes a few seconds after
    the checks end. With a webhook from before the update, look at its events on GitHub an hour later."""
    board.make()
    hook = connect(board, github)
    before = len(reads)
    assert deliver(board, hook, "check_suite").status_code == 202
    settle(board)
    assert len(reads) == before

    [id] = github.hooks
    github.hooks[id]["events"] = ["issues", "issue_comment", "pull_request", "star"]
    board.sync()
    assert {"star", "pull_request_review", "check_suite"} < set(github.hooks[id]["events"])

    github.add(1, "DESCRIBED", "ready-for-agent")
    board.step("sync_board")
    board.step("start_issue", issue="1")
    answer_in(board, 1, "start")
    settle(board)
    [number] = github.pulls
    check = github.check(number, "test", None)
    before = len(reads)
    tick(board)
    assert len(reads) > before and tags(board, 1) == set()
    check |= {"status": "completed", "conclusion": "success"}
    deliver(board, hook, "check_suite")
    settle(board)
    assert "needs-you" in tags(board, 1)
    before = len(reads)
    tick(board)
    assert len(reads) == before


def test_a_review_with_a_webhook(reviewing, github, reads):
    """While a review waits for its checks, the schedule reads GitHub at each turn, and a report about the
    end of the checks wakes the board.

    By hand: connect the webhook, and ask for a review while the checks run."""
    board = reviewing
    hook = connect(board, github)
    ask_review(board, github)
    check = github.check(50, "test", None)
    deliver(board, hook, "pull_request")
    settle(board)
    before = len(reads)
    tick(board)
    assert len(reads) > before
    look_again(board)
    check |= {"status": "completed", "conclusion": "success"}
    deliver(board, hook, "check_suite")
    settle(board)
    assert len(review_chats(board)) == 1
    before = len(reads)
    tick(board)
    assert len(reads) == before
