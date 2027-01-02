"""The usage limit of an agent: the pause, and how the work goes on after it."""

import time

import pytest
from banjo_bench import (
    FINISHED,
    HANDOFF,
    REPO,
    ask_review,
    git,
    in_review,
    land,
    until_chat,
    waits_for,
)


def test_a_handoff_waits_for_the_usage_limit(limited, github):
    """The agents are paused when a chat ends with a handoff. The next one starts after the pause, and
    nobody is called meanwhile."""
    board = limited
    github.add(1, "NOTHING", "ready-for-agent")
    board.sync(work=True)
    board.until(1, "ready-for-human")
    limits = type(board.owui.tool("banjo").instance).start_issue.__globals__
    board.owui.run(limits["pause"](board.ada.id, "agent:box:acp-scripted:scripted", LIMIT))
    board.later_turn(1, HANDOFF)
    for _ in range(2):
        assert "paused until" in board.step("submit_issue")["error"]
    assert 1 not in board.needs() and not board.cards()[1].data["banjo"].get("handoffs")
    window(board, seconds=8 * 86400)
    assert board.step("submit_issue") == {"moved": {"1": "in-progress"}}
    until_chat(board, 1, 1)


LIMIT = "You've hit your 5-hour limit · resets 11am (America/New_York)"


@pytest.fixture
def limited(board):
    """A board whose agent has no usage left for a LIMITED issue."""
    (board.checkout.parent / "limit").write_text(LIMIT)
    board.make()
    return board


def until_limited(board, number):
    """Let the board run until the limit stopped the agent of this issue."""
    board.wait(lambda: board.cards()[number].data["banjo"].get("limited"))
    board.settle()
    return board.cards()[number]


def window(board, seconds=0) -> dict:
    """The pauses that the plugin keeps for the owner. With `seconds`, as if they began earlier."""
    from open_webui.models.functions import Functions

    async def change():
        valves = await Functions.get_user_valves_by_id_and_user_id("banjo", board.ada.id)
        for pause in valves.get("paused", {}).values():
            pause["until"] -= seconds
        if seconds:
            await Functions.update_user_valves_by_id_and_user_id("banjo", board.ada.id, valves)
        return valves.get("paused", {})

    return board.owui.run(change())


def test_a_usage_limit_pauses_the_board_until_it_resets(limited, github):
    """The issue stays in progress, no other issue starts, and GitHub gets no comment. When the window
    opens, the agent goes on in the same chat and worktree, and then the next issue starts."""
    board = limited
    github.add(1, "LIMITED DESCRIBED", "ready-for-agent")
    github.add(2, "Next", "ready-for-agent")
    board.sync(work=True)
    card = until_limited(board, 1)
    assert card.status == "in-progress" and github.said == [] and github.pulls == {}
    # It waits for the time, and not for its owner.
    assert 1 not in board.needs() and "needs-you" not in board.tags(1) and board.comments(1) == []
    board.tick()
    board.tick()
    cards = board.cards()
    assert [cards[n].status for n in (1, 2)] == ["in-progress", "ready-for-agent"]
    assert "usage limit" in cards[2].data["banjo"]["error"]
    assert len(board.refused) == 1  # nobody asked the agent again
    assert LIMIT in board.status()[0]["paused"] and LIMIT in board.status()[0]["stopped"]["1"]

    board.open_window()
    window(board, seconds=8 * 86400)
    board.tick()
    done = board.until(1, "in-review", "ready-for-human")
    assert done.status == "in-review", done.data
    assert done.data["banjo"]["chat"] == card.data["banjo"]["chat"]
    assert "Your usage limit stopped you" in board.messages(1)[-2]["content"]
    assert "paused" not in board.status()[0] and window(board) == {}
    board.tick()
    assert board.until(2, "in-review", "ready-for-human").status == "in-review"


def test_a_limit_that_is_still_there_pauses_again(limited, github):
    """The user starts the agents again too early. The issue stays in progress, and the board pauses
    again. With usage, the same step lets it go on at once."""
    board = limited
    github.add(1, "LIMITED TOLD DESCRIBED", "ready-for-agent")
    assert "nothing" in board.step("resume_agents")
    board.sync(work=True)
    until_limited(board, 1)
    assert board.step("resume_agents") == {"going_on": [REPO]}
    board.wait(lambda: len(board.refused) == 2)
    assert until_limited(board, 1).status == "in-progress" and github.said == []
    assert window(board)
    board.open_window()
    assert board.step("resume_agents") == {"going_on": [REPO]}
    assert board.until(1, "in-review", "ready-for-human").status == "in-review"


def test_an_answer_in_the_chat_ends_the_pause(limited, github):
    """The user goes on in the chat of the stopped card before the window opens. An answer that fails
    with the limit changes nothing. One that works ends the pause, and its work is submitted."""
    board = limited
    github.add(1, "LIMITED DESCRIBED", "ready-for-agent")
    github.add(2, "Next", "ready-for-agent")
    board.sync(work=True)
    until_limited(board, 1)
    window(board, seconds=8 * 86400)  # over, but the schedule did not run yet
    board.answer_in(1, "LIMITED go on")
    board.settle()
    [pause] = window(board).values()
    assert pause["until"] > time.time() and board.cards()[1].data["banjo"]["limited"]
    assert board.cards()[2].status == "ready-for-agent"

    board.open_window()
    event = {"subject": {"id": board.chat_of(1).id}, "data": {}}
    board.commit(1, "the work")
    board.later_turn(1, FINISHED)
    board.owui.run(board.plugin.instance.event(event, "chat.response_completed"))
    board.settle()
    assert window(board) == {}
    assert board.until(1, "in-review", "ready-for-human").status == "in-review"
    board.tick()
    assert board.until(2, "in-review", "ready-for-human").status == "in-review"


def test_an_agent_that_waits_for_its_limit_can_be_stopped(limited, github):
    """The issue goes to a person, and does not go on when the window opens. To start another issue
    while the board is paused is refused, and the answer says why."""
    board = limited
    github.add(1, "LIMITED", "ready-for-agent")
    github.add(2, "Next", "ready-for-agent")
    board.sync(work=True)
    until_limited(board, 1)
    assert "goes on first" in board.start(issue=2)["not_started"]
    assert board.step("stop_issue", issue=1) == {"stopped": 1}
    assert board.cards()[1].status == "ready-for-human"
    assert "resume_agents" in board.start(issue=2)["not_started"]
    board.step("recover_lost_runs")
    assert board.cards()[1].status == "ready-for-human" and len(board.refused) == 1


def test_a_conflict_waits_for_the_usage_limit(limited, github):
    """The user finished work in the chat of a card, and it conflicts with the base. While the agent is
    paused, nobody asks it. After that, it resolves the conflict."""
    board = limited
    github.add(1, "NOTHING yet", "ready-for-agent")
    board.sync(work=True)
    board.until(1, "ready-for-human")
    limits = type(board.owui.tool("banjo").instance).start_issue.__globals__
    board.owui.run(limits["pause"](board.ada.id, "agent:box:acp-scripted:scripted", LIMIT))
    tree = board.tree_of(1)
    (tree / "work.txt").write_text("mine")
    git(tree, "add", ".")
    board.commit(1, "the work")
    land(board, "work.txt")
    board.later_turn(1, FINISHED)
    for _ in range(2):
        assert "paused until" in board.step("submit_issue")["error"]
    assert board.cards()[1].status == "ready-for-human" and len(board.messages(1)) == 4
    window(board, seconds=8 * 86400)
    assert board.step("submit_issue") == {"moved": {"1": "in-progress"}}
    assert board.until(1, "in-review", "ready-for-human").status == "in-review"


AT = 1798732800  # 2026-12-31 16:00 UTC, which is 11:00 in New York


def test_when_the_window_opens(board):
    """The board reads the time in the words of the agent, and looks again after an hour when they
    have none."""
    module = board.owui.tool("banjo").module
    for said, seconds in (
        ("You've hit your 5-hour limit · resets 1:30pm (America/New_York)", 2.5 * 3600),
        ("You've hit your session limit · resets 11am (America/New_York)", 0),
        ("You've hit your limit · resets 10am (America/New_York)", 23 * 3600),
        ("You've hit your weekly limit · resets Jan 2, 12pm (UTC)", 44 * 3600),
        ("Claude AI usage limit reached|1798736400", 3600),
        ("You've hit your usage limit. Try again in 1 day 2 hours 5 minutes.", 93900),
        ("You've hit your usage limit. Try again at 3:05 PM.", 3600),  # no time zone
        ("You've hit your limit · resets 11am (Mars/Base)", 3600),
        ("You've hit your limit · resets Feb 20, 1am (UTC)", 8 * 86400),  # look again before that
    ):
        assert module.limit_in({"error": {"content": f"Internal error: {said}"}}) == said
        assert module.limit_in({"content": f"Done so far.\n\n{said}\n", "done": True}) == said
        assert module.opens_at(said, AT) == AT + seconds + 60, said


def test_a_talk_about_limits_is_no_limit(board):
    """An agent can work on an issue that is about usage limits."""
    limits = type(board.owui.tool("banjo").instance).start_issue.__globals__
    for reply in (
        {"content": f"{LIMIT}\n\nThat is what the page says now."},
        {"content": f"The page says: {LIMIT}"},
        {"content": LIMIT + FINISHED},
        {"error": {"content": "Too many requests"}, "content": "Hm."},
        {},
    ):
        assert limits["limit_in"](reply) == ""


def test_a_usage_limit_only_delays_a_repair(board, github):
    """No repair starts while the agent is paused, and one that the limit stopped goes on after it. The
    owner has nothing to do, and the commit goes to the same pull request."""
    (board.checkout.parent / "limit").write_text(LIMIT)
    number = in_review(board, github)
    was, module = github.head(number), board.owui.tool("banjo").module
    board.owui.run(module.pause(board.ada.id, "agent:box:acp-scripted:scripted", LIMIT))
    github.check(number, "LIMITED test", "failure")
    board.by_itself()
    board.step("follow_pull_requests")
    assert board.cards()[1].status == "in-review" and board.refused == []
    assert board.needs() == {} and board.tags(1) == set()

    window(board, seconds=8 * 86400)  # the pause is over, and the limit is still there
    board.tick()
    assert until_limited(board, 1).status == "in-progress" and len(board.refused) == 1
    assert board.needs() == {} and board.tags(1) == set()

    board.open_window()
    window(board, seconds=8 * 86400)
    board.tick()
    board.until(1, "in-review", "ready-for-human")
    board.settle()
    assert board.cards()[1].status == "in-review" and len(github.pulls) == 1
    assert github.head(number) == board.commit_of(1) != was


def test_a_usage_limit_pauses_the_reviews(limited, github):
    """An agent that reaches its usage limit in a review pauses the boards, and the next review waits."""
    board = limited
    github.add(1, "LIMITED", "in-review", mine=False)
    github.add(2, "Other", "in-review", mine=False)
    board.sync(work=True)
    ask_review(board, github, 50)
    github.check(50, "test")
    board.look_again()
    board.look_again()
    board.settle()
    assert "stopped before it was done" in board.needs()[1][1]
    assert "usage limit" in board.status()[0]["paused"]
    ask_review(board, github, 51, body="Fixes #2")
    github.check(51, "test")
    board.look_again()
    board.look_again()
    assert board.review_chats(2) == [] and "paused until" in waits_for(board, 2)
