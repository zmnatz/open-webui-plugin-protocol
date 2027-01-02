"""Large issues: work that goes from chat to chat, and an issue that is too large."""

import pytest
from banjo_bench import (
    HANDOFF,
    answer_in,
    asked,
    chat_of,
    comment,
    comments,
    commit,
    later_turn,
    lose,
    move,
    needs,
    send_in,
    settle,
    subjects,
    tags,
    until_chat,
)


@pytest.mark.parametrize("work", [True, False], ids=["on", "off"])
def test_a_large_issue_goes_from_chat_to_chat(board, github, work):
    """The agent breaks a large issue into steps, and hands each one over. The next chat starts by itself,
    in the same worktree, with the issue, the handoff and the links to the chats before it. The issue
    stays one task, with one pull request. Nobody is called, and no other issue starts in between.

    By hand: give an agent an issue with three large steps, and ask in it for a chat for each. The task
    gets one chat after the other, and then there is one pull request with the commits of all."""
    github.add(1, "HANDS DESCRIBED", "ready-for-agent", body="Teach them")
    if work:
        github.add(2, "Next", "ready-for-agent")
    board.make()
    board.sync(work=work)
    if not work:
        send_in(board, 1, "HANDS: start")
    card = board.until(1, "in-review", "ready-for-human")
    settle(board)
    kept = card.data["banjo"]
    assert card.status == "in-review", kept["error"]
    chats = [handoff["chat"] for handoff in kept["handoffs"]]
    assert len({*chats, kept["chat"]}) == 3
    assert len(github.pulls) == 1 and github.said == [] and comments(board, 1) == []
    assert subjects(board, 1)[:3] == ["feat: the work"] * 3
    start = asked(board, 1)
    for part in (
        f"1. [Chat 1](/c/{chats[0]}): teach the snowy owls\n2. [Chat 2](/c/{chats[1]})",
        "## Handoff: teach the snowy owls\n\nThe barn owls hoot.\n",
        "This is chat 3 for this issue",
        "Teach them",
    ):
        assert part in start
    chat = chat_of(board, 1)
    assert chat.title == "#1 HANDS DESCRIBED (3)" and chat.task_id == card.id
    if work:
        assert board.cards()[2].status == "ready-for-agent"


def test_the_handoffs_end(board, github):
    """An agent that hands over again and again does not go on for ever. After six chats, a person gets
    the issue, and the schedule starts no other chat.

    By hand: tell an agent in an issue to hand over in each chat."""
    github.add(1, "HANDS FOREVER", "ready-for-agent")
    board.make()
    board.sync(work=True)
    card = board.until(1, "ready-for-human", "in-review")
    settle(board)
    assert card.status == "ready-for-human" and github.pulls == {}
    assert len(card.data["banjo"]["handoffs"]) == 5
    assert "after 6 chats" in board.status()[0]["stopped"]["1"]
    assert needs(board)[1][0] == "failure"
    assert board.step("submit_issue") == {"moved": {}}
    move(board, 1, "ready-for-agent")  # another try counts anew
    board.step("start_issue")
    until_chat(board, 1, 1)
    board.until(1, "ready-for-human")


def test_a_handoff_of_a_lost_run(board, github):
    """The agent handed over while Open-WebUI restarted. The next chat starts all the same.

    By hand: restart Open-WebUI in the last seconds of a run that ends with a handoff."""
    github.add(1, "HANG", "ready-for-agent")
    board.make()
    board.sync(work=True)
    lose(board, 1)
    github.issues[1]["title"] = "DESCRIBED"
    later_turn(board, 1, HANDOFF)
    assert 1 not in needs(board)
    assert board.step("recover_lost_runs") == {"moved": {"1": "in-progress"}}
    assert board.until(1, "in-review", "ready-for-human").status == "in-review"
    assert asked(board, 1).startswith("**Chat 2 for #1.**")


@pytest.mark.parametrize(("where", "work"), [("chat", True), ("comment", False)])
def test_an_issue_that_is_too_large_goes_to_needs_info(board, github, where, work):
    """The agent recommends to break the issue down. The issue goes to Needs info, and its owner is called
    with the recommendation, which is not on GitHub. When they answer that the agent must go on, it does.

    By hand: label an issue that asks for a whole new product. The task goes to Needs info, has the tag
    needs-you, and a comment with the smaller issues. Answer there what to build first."""
    github.add(1, "NOTHING HUGE", "ready-for-agent")
    board.make()
    board.sync(work=work)
    if not work:
        answer_in(board, 1, "NOTHING HUGE: start")
        board.step("submit_issue")
    board.until(1, "needs-info")
    settle(board)
    advice = "Split it: barn owls first, then snowy owls."
    assert github.pulls == {} and github.issues[1]["labels"] == ["needs-info"]
    assert board.status()[0]["stopped"] == {"1": advice}
    assert needs(board)[1][0] == "question" and "needs-you" in tags(board, 1)
    [called] = comments(board, 1)
    assert advice in called["content"]
    [(_, said)] = github.said
    assert "too large" in said and "owls" not in said
    assert board.step("submit_issue") == {"moved": {}}

    commit(board, 1, "feat: barn owls")  # the scripted agent still reads NOTHING in the title
    (send_in if where == "chat" else comment)(board, 1, "DESCRIBED: only the barn owls")
    board.until(1, "in-review")
    settle(board)
    assert len(github.pulls) == 1 and board.status()[0]["stopped"] == {}


def test_a_person_can_move_an_issue_to_needs_info(board, github):
    """Only the agent's word makes an issue too large. One that a person puts in Needs info after a run
    calls nobody, and a talk in its chat leaves it there.

    By hand: drag an issue from Ready for human to Needs info, and write in its chat."""
    github.add(1, "NOTHING", "ready-for-agent")
    board.make()
    board.sync(work=True)
    board.until(1, "ready-for-human")
    move(board, 1, "needs-info")
    settle(board)
    assert 1 not in needs(board)
    answer_in(board, 1, "NOTHING to do?")
    settle(board)
    assert board.cards()[1].status == "needs-info"
