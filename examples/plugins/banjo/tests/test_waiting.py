"""An agent that asks something, or needs an approval, and waits for the answer."""

import asyncio
import time

import pytest
from banjo_bench import calls, inbox, waited


def ask_before_tools(board) -> None:
    """The owner's tool permission mode is Ask: an agent waits for an approval."""
    from open_webui.models.users import Users

    board.owui.config["chat.tool_permissions.enable"] = True
    mode = {"ui": {"params": {"tool_approval_mode": "ask"}}}
    board.owui.run(Users.update_user_settings_by_id(board.ada.id, mode))


def resolve(board, number, action="answer", **answers) -> None:
    """The user answers the agent's question, or approves its tool, as the chat page sends it."""
    chat = board.chat_of(number)
    reply = chat.chat["history"]["messages"][chat.chat["history"]["currentId"]]
    [call] = [i for i in reply["output"] if i.get("status") == "pending"]
    board.owui.client(board.ada).post(
        f"/api/v1/chats/{chat.id}/messages/{reply['id']}/resolve",
        json={"call_id": call["call_id"], "action": action, "answers": answers or None},
    ).raise_for_status()


def test_an_agent_that_waits_can_be_stopped(board, github):
    """`stop_issue` ends a run that waits for an answer, too."""
    from open_webui.runs import has_active_runs

    board.work("ASKS")
    board.until_it_waits(1)
    assert board.step("stop_issue", issue=1) == {"stopping": 1}
    kept = board.until(1, "ready-for-human").data["banjo"]
    assert "stop_issue" in kept["error"] and kept["waiting"] is None
    assert not board.owui.run(has_active_runs(None, kept["chat"]))


def test_the_time_that_an_agent_waits_does_not_count(board, github, monkeypatch):
    """MAX_RUN_MINUTES is for the agent's work. It stands still while the agent waits, and goes on
    after the answer."""
    start = time.time()
    clock = type(board.owui.tool("banjo").instance).start_issue.__globals__
    monkeypatch.setitem(clock, "now", lambda: int(start + (time.time() - start) * 30))
    github.add(1, "ASKS HANG", "ready-for-agent")
    board.make()
    board.sync(work=True, minutes=1)
    board.until_it_waits(1)
    board.owui.run(asyncio.sleep(4))  # two minutes
    assert board.cards()[1].status == "in-progress"
    resolve(board, 1, owl={"type": "option", "label": "barn"})
    kept = board.until(1, "ready-for-human").data["banjo"]
    assert "not done after 1 minutes" in kept["error"]


def test_the_next_issue_starts_when_an_agent_waits_for_long(board, github):
    """A question holds the board for WAIT_FOR_ANSWER_MINUTES. Then one more issue starts. The first
    agent goes on as soon as it has its answer, and no other issue starts while either of them works."""
    github.add(1, "ASKS", "ready-for-agent")
    github.add(2, "SLOW work", "ready-for-agent")
    board.work("Work", number=3)
    board.until_it_waits(1)
    waited(board, 1, minutes=14)
    board.tick()
    cards = board.cards()
    assert [cards[n].status for n in (2, 3)] == ["ready-for-agent"] * 2
    assert "#1 waits for you" in cards[2].data["banjo"]["error"]

    waited(board, 1, minutes=16)
    board.tick()
    cards = board.cards()
    assert [cards[n].status for n in (1, 2, 3)] == ["in-progress"] * 2 + ["ready-for-agent"]
    board.tick()  # the second one works
    assert board.cards()[3].status == "ready-for-agent"

    resolve(board, 1, owl={"type": "option", "label": "barn"})
    assert board.until(1, "in-review", "ready-for-human").status == "in-review"
    board.tick()
    cards = board.cards()
    assert [cards[n].status for n in (2, 3)] == ["in-progress", "ready-for-agent"]
    board.go_on()
    assert board.until(2, "in-review", "ready-for-human").status == "in-review"
    board.tick()
    assert board.until(3, "in-review", "ready-for-human").status == "in-review"


def test_the_wait_before_the_next_issue_is_a_valve(board, github):
    """With WAIT_FOR_ANSWER_MINUTES at 0, the next issue starts at the next sync. If its agent also
    asks something, the one after it starts, too."""
    github.add(1, "ASKS", "ready-for-agent")
    github.add(2, "ASKS", "ready-for-agent")
    github.add(3, "HANG", "ready-for-agent")
    board.make()
    board.owui.set_valves("banjo", WORK_ISSUES=True, WAIT_FOR_ANSWER_MINUTES=0)
    board.until_it_waits(1)
    board.tick()
    board.until_it_waits(2)
    board.tick()
    cards = board.cards()
    assert [cards[n].status for n in (1, 2, 3)] == ["in-progress"] * 3
    assert board.status()[0]["waiting_for_your_answer"].keys() == {"1", "2"}


def test_an_agent_that_goes_on_holds_the_board(board, github):
    """The first agent has its answer and works again, and the second one is done. No other issue
    starts before the first one is done, too."""
    github.add(1, "ASKS SLOW", "ready-for-agent")
    github.add(2, "Work", "ready-for-agent")
    board.work("Work", number=3)
    board.until_it_waits(1)
    waited(board, 1, minutes=16)
    board.tick()
    resolve(board, 1, owl={"type": "option", "label": "barn"})
    assert board.until(2, "in-review", "ready-for-human").status == "in-review"
    board.wait(lambda: not board.cards()[1].data["banjo"]["waiting"])
    board.tick()
    cards = board.cards()
    assert [cards[n].status for n in (1, 3)] == ["in-progress", "ready-for-agent"]
    assert "works on #1 already" in cards[3].data["banjo"]["error"]
    board.go_on()
    assert board.until(1, "in-review", "ready-for-human").status == "in-review"


def test_a_restart_while_an_agent_waits_gives_the_question_to_a_person(board, github):
    """The agent that asked is gone, so nobody can answer it any more. A person gets the issue, with
    the question as the reason. The question can be private: it is not in the comment on the issue."""
    board.work("ASKS")
    board.until_it_waits(1)
    board.move(1, "needs-info", wait=False)  # refused, and the card says so
    board.wait(lambda: board.cards()[1].data["banjo"]["error"])
    assert "stop it first" in board.cards()[1].data["banjo"]["error"]
    board.lose(1)
    assert "waiting_for_your_answer" not in board.status()[0]  # an answer would not arrive
    assert board.step("recover_lost_runs") == {"moved": {"1": "ready-for-human"}}
    kept = board.cards()[1].data["banjo"]
    assert "waited for the answer to a question" in kept["error"]
    assert "Which owls?" in kept["error"] and kept["waiting"] is None
    assert board.status()[0]["stopped"] == {"1": kept["error"]}
    assert len(github.said) == 1 and "owls?" not in str(github.said)


@pytest.mark.parametrize(
    ("kind", "who"), [("question", "the board"), ("approval", "the user")], ids=lambda value: value
)
def test_an_agent_that_waits_needs_the_user(board, github, kind, who):
    """An agent that asks something, or needs an approval, waits, also when the user started it. The card
    and the status say since when and for what. The card has the tag, and the diagram shows it with a hand,
    although the issue is in progress. The tag goes with the answer. The same reply goes on, up to the pull
    request. A comment answers a question, but it approves nothing."""
    if kind == "approval":
        ask_before_tools(board)
    board.add_files("src/nest/owl.ts")
    title = "ASKS SLOW DESCRIBED" if kind == "question" else "PERMIT SLOW DESCRIBED"
    github.add(1, title, "ready-for-agent", body="Fix `src/nest/owl.ts`, please.")
    parts = [{"id": "nest", "name": "Nest", "paths": ["src/nest/"]}]
    made = board.create(parts=parts)
    assert "canvas" in made, made
    before = int(time.time())
    board.sync(work=who == "the board")
    if who == "the user":
        board.send_in(1, "start", params={"tool_approval_mode": "ask"})
        board.owui.run(asyncio.sleep(0.1))
    board.wait(lambda: board.needs().get(1, ("start",))[0] != "start")
    board.until_tagged(1)
    chat, text = board.chat_of(1), "Which owls?" if kind == "question" else "Run make"
    found = board.needs()[1]
    assert (found[0], found[2]) == (kind, f"/c/{chat.id}") and text in found[1]
    if who == "the board":
        waiting = board.cards()[1].data["banjo"]["waiting"]
        assert waiting["for"] == kind and text in waiting["what"]
        assert before <= waiting["since"] <= time.time()
        shown = board.status()[0]["waiting_for_your_answer"]["1"]
        where = {"minutes": 0, "chat": f"/c/{chat.id}"}
        assert shown == {"for": kind, "what": waiting["what"], **where}
    nodes, _ = board.drawing()
    assert nodes["part-nest"]["text"] == f"Nest\n✋ #1 needs you: {kind}"
    assert nodes["part-nest"]["color"] == nodes["ticket-1"]["color"] == "1"
    board.tick()
    assert board.cards()[1].status == "in-progress" and github.said == [] and github.pulls == {}
    [call] = calls(board, 1)
    assert text in call and len(inbox(board)) == 1

    if kind == "question":
        resolve(board, 1, owl={"type": "option", "label": "snowy"})
    else:
        board.comment(1, "Yes", wait=False)
        board.wait(lambda: github.said == [(1, "Yes")])
        assert board.needs()[1][0] == "approval" and len(board.messages(1)) == len(
            chat.chat["history"]["messages"]
        )
        resolve(board, 1, "approve")
    board.until_tagged(1, False)
    assert board.cards()[1].status == "in-progress" and board.needs() == {}
    nodes, _ = board.drawing()
    assert nodes["part-nest"]["text"] == "Nest\n▶ #1 in progress"
    board.go_on()
    board.until(1, "in-review")
    assert "waiting_for_your_answer" not in board.status()[0] and len(github.pulls) == 1
    work = (board.tree_of(1) / "work.txt").read_text()
    assert ('"owl": "snowy"' if kind == "question" else '"optionId": "yes"') in work
    assert len(board.messages(1)) == len(chat.chat["history"]["messages"])


def test_an_agent_that_waits_calls_the_user(board, github):
    """A question brings one comment on the card and one entry in the inbox, however often the board
    syncs. The comment never goes to the issue, but a reply of the owner does."""
    board.work("ASKS DESCRIBED")
    board.until_it_waits(1)
    board.until_tagged(1)
    for _ in range(3):
        board.tick()
    [made] = board.comments(1)
    assert made["user"]["name"] == "Banjo" and "Which owls?" in made["content"]
    assert f"(/c/{board.chat_of(1).id})" in made["content"]
    assert "also published on the issue" in made["content"]
    [entry] = inbox(board)
    assert (entry["object_id"], entry["resource_id"]) == (made["id"], board.cards()[1].id)
    assert entry["actor"]["name"] == "Banjo"
    assert entry["read_at"] is None and entry["preview"].startswith(made["content"][:40])
    assert github.said == []

    board.comment(1, "Barn owls.", wait=False)
    board.tick()
    assert github.said == [(1, "Barn owls.")]
    board.until(1, "in-review")
    board.settle()
    board.tick()
    assert len(calls(board, 1)) == len(inbox(board)) == 1
    assert github.said == [(1, "Barn owls.")]
