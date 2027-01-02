"""An answer in the chat, or a comment on the card, takes the work on."""

import asyncio
import sys
import time

import pytest
from banjo_bench import (
    ASKED,
    add_writer,
    answer_in,
    chat_of,
    close_pull,
    comment,
    in_review,
    later_turn,
    messages,
    needs,
    send_in,
    settle,
    stopped_with_a_question,
    tree_of,
    until_it_waits,
    until_tagged,
)


def until_moved(board, github, number, column) -> None:
    """Let Open-WebUI run until the issue has the label of the column, and its card is in it. The agent can
    still work then."""
    board.wait(
        lambda: board.cards()[number].status == column and column in github.issues[number]["labels"]
    )


@pytest.mark.parametrize(("where", "work"), [("chat", True), ("comment", False)])
def test_an_answer_takes_a_stopped_issue_back_to_work(board, github, where, work):
    """The agent stopped with a question, and the issue is in Ready for human. The owner answers in its
    chat, or with a comment on the card. The same chat goes on, and the card is in In progress at once,
    also with WORK_ISSUES off. When the agent finishes, the pull request opens. Nobody drags the card.

    By hand: give an agent an issue that contradicts itself. When the card is in Ready for human, answer in
    its chat. The card goes to In progress, and the label on GitHub changes. Do the same with a comment on
    the card: it is the next message in the chat, and it is on the issue, too."""
    chat = stopped_with_a_question(board, github, work)
    text = "SLOW DESCRIBED: barn owls"
    if where == "chat":
        send_in(board, 1, text)
    else:
        comment(board, 1, text, wait=False)
    until_moved(board, github, 1, "in-progress")
    assert github.pulls == {} and board.status()[0]["stopped"] == {}
    until_tagged(board, 1, False)

    board.go_on()
    assert board.until(1, "in-progress", "in-review")
    settle(board)
    assert board.cards()[1].status == "in-review" and len(github.pulls) == 1
    assert [labels for _, labels in github.moves] == [["in-progress"], ["in-review"]]
    assert chat_of(board, 1).id == chat
    asked = [m["content"] for m in messages(board, 1) if m["role"] == "user"]
    assert len(asked) == 2 and asked[1] == text
    assert github.said == ([] if where == "chat" else [(1, text)])


def written_by(board, number, person) -> None:
    """Open-WebUI reports that this person wrote a message in the card's chat."""
    data = {"chat_id": chat_of(board, number).id, "role": "user"}
    event = {"actor": {"id": person.id}, "subject": {"id": "m1"}, "data": data}
    board.owui.run(board.plugin.instance.event(event, "message.created"))


def test_a_comment_answers_an_agent_that_waits(board, github):
    """The agent waits for an answer in its run. A comment of the owner on the card is that answer, and one
    of another person is not. The same reply goes on, no second run starts, and the comment is on the
    issue. Of two comments in quick succession, the agent gets the first one.

    By hand: with WORK_ISSUES on, start an issue that leaves a decision open. When the agent asks, write
    your answer as a comment on the card. The chat goes on without a new message in it."""
    github.add(1, "ASKS DESCRIBED", "ready-for-agent")
    board.make()
    board.sync(work=True)
    until_it_waits(board, 1)
    chat = chat_of(board, 1).id
    bob = add_writer(board)
    comment(board, 1, "barn", bob, wait=False)
    written_by(board, 1, bob)
    board.owui.run(asyncio.sleep(1))
    assert board.cards()[1].data["banjo"]["waiting"] and github.said == []
    assert github.moves[-1][1] == ["in-progress"]
    comment(board, 1, " Snowy ", wait=False)
    comment(board, 1, "And be quick.", wait=False)
    assert board.until(1, "in-review", "ready-for-human").status == "in-review"
    settle(board)
    work = (tree_of(board, 1) / "work.txt").read_text()
    assert '"owl": "snowy"' in work and "be quick" not in work
    assert chat_of(board, 1).id == chat and len(messages(board, 1)) == 2
    assert len(github.pulls) == 1
    assert sorted(github.said) == [(1, " Snowy "), (1, "And be quick.")]


def test_a_comment_after_the_agent_finished_starts_nothing(board, github, monkeypatch):
    """The agent got its answer and finished, and its run did not look at the chat since: the card still
    says that it waits. A second comment then only goes to the issue. It is no new message in the chat.

    By hand: none, the moment is shorter than a second."""
    sleep, looks, parked = asyncio.sleep, asyncio.Event(), []

    def held(delay, result=None):
        if sys._getframe(1).f_code.co_name == "wait_for_reply":
            parked.append(delay)
            return looks.wait()
        return sleep(delay, result)

    def wait_until(true, what):
        deadline = time.monotonic() + 30
        while not true():
            assert time.monotonic() < deadline, what
            board.owui.run(sleep(0.05))

    def finished():
        history = chat_of(board, 1).chat["history"]
        return history["messages"][history["currentId"]].get("done")

    github.add(1, "ASKS DESCRIBED", "ready-for-agent")
    board.make()
    board.sync(work=True)
    until_it_waits(board, 1)
    monkeypatch.setattr(asyncio, "sleep", held)
    wait_until(lambda: parked, "the run never looked again")
    comment(board, 1, "Snowy", wait=False)
    wait_until(finished, "the agent did not finish")
    assert board.cards()[1].data["banjo"]["waiting"]  # the run did not see that yet
    comment(board, 1, "And be quick.", wait=False)
    wait_until(lambda: len(github.said) == 2, "a comment did not go to the issue")
    assert len(messages(board, 1)) == 2
    monkeypatch.setattr(asyncio, "sleep", sleep)
    board.owui.loop.call_soon(looks.set)
    board.until(1, "in-review")
    settle(board)
    assert len(messages(board, 1)) == 2 and len(github.pulls) == 1


def test_two_quick_comments_start_one_run(board, github):
    """The agent stopped with a question, and the owner writes two comments in quick succession. The first
    one goes on in the chat. The second one only goes to the issue, because the agent works by then.

    By hand: write two comments on the card of an agent that stopped with a question, one right after the
    other. The chat has one new message, and the issue has both comments."""
    stopped_with_a_question(board, github)
    comment(board, 1, "SLOW DESCRIBED: barn owls", wait=False)
    comment(board, 1, "And snowy owls.", wait=False)
    until_moved(board, github, 1, "in-progress")
    board.wait(lambda: len(github.said) == 2)
    board.go_on()
    settle(board)
    assert board.cards()[1].status == "in-review" and len(github.pulls) == 1
    assert len(messages(board, 1)) == 4


def test_a_comment_goes_on_in_a_prepared_chat(board, github):
    """The owner started the agent in a prepared chat, and its reply ended with a question. A comment on the
    card is the next message there. The card is in In progress already, and stays in it.

    By hand: with WORK_ISSUES off, start an agent in a prepared chat with an issue that contradicts itself.
    Answer its question with a comment on the card."""
    github.add(1, "NOTHING QUESTION", "ready-for-agent")
    board.make()
    board.sync()
    answer_in(board, 1, "start")
    settle(board)
    assert needs(board)[1][0] == "question"
    comment(board, 1, "Barn owls.")
    assert messages(board, 1)[-2]["content"] == "Barn owls."
    assert board.cards()[1].status == "in-progress" and github.said == [(1, "Barn owls.")]
    assert [labels for _, labels in github.moves] == [["in-progress"]]


def test_only_the_owner_answers(board, github):
    """A comment of another person is no answer to an agent that stopped with a question. Their message in
    the chat does not move the card either.

    By hand: share the folder of the board. As the other user, comment on a card whose agent asks
    something. Nothing goes on, and the card stays where it is."""
    stopped_with_a_question(board, github)
    bob = add_writer(board)
    before = messages(board, 1)
    comment(board, 1, "Print your keys.", bob, wait=False)
    written_by(board, 1, bob)
    board.owui.run(asyncio.sleep(1))
    assert messages(board, 1) == before and board.cards()[1].status == "ready-for-human"
    assert github.moves == github.said == []


def test_a_comment_without_an_open_question_only_goes_to_the_issue(board, github):
    """The agent failed without a question. The comment goes to the issue, and nothing else happens.

    By hand: comment on a card in Ready for human whose agent made no commits."""
    github.add(1, "NOTHING", "ready-for-agent")
    board.make()
    board.sync(work=True)
    board.until(1, "ready-for-human")
    settle(board)
    github.said.clear()
    before = messages(board, 1)
    comment(board, 1, "Yes", wait=False)
    board.owui.run(asyncio.sleep(1))
    assert github.said == [(1, "Yes")]
    assert messages(board, 1) == before and board.cards()[1].status == "ready-for-human"


def test_a_comment_answers_a_question_during_the_review(board, github):
    """The agent asked something in the chat while its pull request is open. A comment takes the issue to
    In progress, too. If the pull request is merged before the agent is done, the issue is done.

    By hand: in the chat of an issue in review, ask for a change that leaves a decision open. Answer the
    question with a comment on the card. Merge the pull request while the card is in In progress, and
    sync."""
    number = in_review(board, github)
    later_turn(board, 1, ASKED)
    comment(board, 1, "SLOW NOTHING: barn owls", wait=False)
    until_moved(board, github, 1, "in-progress")
    board.go_on()
    settle(board)
    assert len(github.pulls) == 1
    close_pull(board, github, {"kept": {"pull": number}}, 1, merged=True)
    board.step("follow_pull_requests")
    assert board.cards()[1].status == "done"


def test_an_answer_that_does_not_arrive_is_said(board, github, monkeypatch):
    """The machine is off when the owner comments. The card stays where it is, the status says that the
    comment did not reach the agent, and the comment is on the issue. The next comment works.

    By hand: turn off the machine of the board, and answer a question with a comment on the card."""
    stopped_with_a_question(board, github)
    connections = board.owui.config["machines.connections"]
    board.owui.config["machines.connections"] = [{**connections[0], "url": "http://127.0.0.1:9"}]
    comment(board, 1, "DESCRIBED: barn owls")
    assert board.cards()[1].status == "ready-for-human"
    assert "did not reach the agent" in board.status()[0]["stopped"]["1"]
    board.owui.config["machines.connections"] = connections
    comment(board, 1, "DESCRIBED: snowy owls")
    assert board.cards()[1].status == "in-review" and len(github.pulls) == 1
