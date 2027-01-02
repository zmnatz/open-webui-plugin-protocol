"""The chats of the cards: a prepared chat, the chat that made the ticket, and what its end does."""

import asyncio
import json
import urllib.request

from banjo_bench import (
    FINISHED,
    KEY,
    REPO,
    answer_in,
    asked,
    chat_of,
    check_first_message,
    commit,
    finish_answer,
    git,
    later_turn,
    send_in,
    settle,
    talk,
    tree_of,
)


def test_the_user_starts_the_agent_in_a_prepared_chat(board, github, terminal):
    """With WORK_ISSUES off, each ready issue gets a chat that waits, and no agent starts. An answer
    in it starts the agent with the whole task, and the board does the rest.

    By hand: turn WORK_ISSUES off, and move two issues to Ready for agent. After a sync, open the
    chat of one, and answer start."""
    github.add(1, "DESCRIBED owls", "ready-for-agent", body="Teach them")
    github.add(2, "Other", "ready-for-agent")
    github.add(3, "Not mine", "ready-for-agent", mine=False)
    board.make()
    board.sync()
    offers = board.status()[0]["waiting_for_your_start"]
    assert offers.keys() == {"1", "2"}
    assert github.moves == github.said == [] and not getattr(
        board.owui.app.state, "banjo_runs", None
    )
    chat = chat_of(board, 1)
    assert (
        "I have not started" in chat.chat["history"]["messages"][chat.current_message_id]["content"]
    )
    assert chat.last_read_at == 0  # it shows as unread

    # What changes in the meantime reaches the chat. A second sync makes no second one. The machine
    # forgets the directory of a chat when it restarts: the agent must not start in another one.
    github.say(1, "Barn owls too.")
    moved = urllib.request.Request(
        f"{terminal}/files/cwd",
        json.dumps({"path": str(board.checkout)}).encode(),
        {
            "Authorization": f"Bearer {KEY}",
            "Content-Type": "application/json",
            "X-Session-Id": chat.id,
        },
    )
    urllib.request.urlopen(moved).close()
    board.owui.run(board.plugin.instance.sync())
    assert board.status()[0]["waiting_for_your_start"] == offers
    assert board.start(issue=1)["waiting_for_you"] == {"1": offers["1"]}

    instructions = check_first_message(
        asked(board, 1),
        f"\n\n## Issue #1: DESCRIBED owls\n\nhttps://github.com/{REPO}/issues/1\n\nTeach them\n"
        "\n## Comment\n\nBarn owls too.\n",
    )
    assert "Your user is in this chat" in instructions

    answer_in(board, 1, "start, but softly")
    work = (tree_of(board, 1) / "work.txt").read_text()
    for part in ("Teach them", "Barn owls too.", "start, but softly"):
        assert part in work
    board.owui.run(board.plugin.instance.sync())
    card = board.cards()[1]
    assert (card.status, card.data["banjo"]["error"]) == ("in-review", None), card.data
    assert [labels for number, labels in github.moves] == [["in-progress"], ["in-review"]]
    assert [pull["title"] for pull in github.pulls.values()] == ['feat: say "hoot"']
    assert board.status()[0]["waiting_for_your_start"].keys() == {"2"}


def test_a_talk_in_a_prepared_chat_is_not_the_end_of_the_work(board, github):
    """The user asks something first. The issue is in progress, and stays there until the agent wrote
    the text of the pull request. Nobody is told that the agent stopped.

    By hand: ask a question in a prepared chat, and wait for a sync."""
    github.add(1, "NOTHING yet", "ready-for-agent")
    board.make()
    board.sync()
    answer_in(board, 1, "What will you do?")
    for _ in range(2):
        board.owui.run(board.plugin.instance.sync())
        assert board.cards()[1].status == "in-progress"
    assert github.said == [] and github.pulls == {}
    commit(board, 1, "the work")
    later_turn(board, 1, FINISHED)
    board.owui.run(board.plugin.instance.sync())
    assert board.cards()[1].status == "in-review"


def test_the_chat_that_made_a_ticket_works_it(board, github):
    """The chat moves to the board's folder, onto the card of its ticket. With WORK_ISSUES off, the
    user starts the work there. The agent knows the conversation, and works in the ticket's worktree,
    not in the checkout where the chat was. It waits for the end of the turn that asked.

    By hand: talk about a change with your coding agent in a chat outside the folder. Ask for a ticket
    in Ready for agent, and then to start it."""
    from open_webui.models.chats import Chats

    folder = board.make()
    chat = talk(board, done=False)
    asked = {"title": "DESCRIBED", "column": "ready-for-agent", "chat_id": chat}
    assert "moves to the board's folder" in board.step("create_issue", **asked)["this_chat"]
    assert board.owui.run(Chats.get_chat_by_id(chat)).folder_id is None
    made = board.step("create_issue", confirmed=True, **asked)
    assert "worked in it" in made["this_chat"]
    moved = board.owui.run(Chats.get_chat_by_id(chat))
    assert (moved.folder_id, moved.task_id) == (folder, board.cards()[1].id)
    assert moved.meta["folder_status"] == "ready-for-agent"

    board.sync()  # no second chat, and no start
    assert board.start(issue=1)["waiting_for_you"] == {"1": f"/c/{chat}"}
    assert github.moves == []

    answer = board.start(chat_id=chat)
    assert answer["chat"] == f"/c/{chat}" and "End the turn" in answer["next"]
    board.owui.run(asyncio.sleep(1))  # the plugin looked at the chat, and more than once
    assert board.cards()[1].status == "in-progress"
    tree = tree_of(board, 1)
    assert not (tree / "work.txt").exists()  # the turn that asked goes on
    board.owui.run(
        Chats.upsert_message_to_chat_by_id_and_message_id(
            chat, "a", {"done": True, "content": "Go"}
        )
    )
    card = board.until(1, "in-review", "ready-for-human")
    assert (card.status, card.data["banjo"]["chat"]) == ("in-review", chat), card.data
    work = (tree / "work.txt").read_text()
    assert "Do barn owls hoot?" in work
    messages = board.owui.run(Chats.get_chat_by_id(chat)).chat["history"]["messages"].values()
    [prompt] = [m["content"] for m in messages if m["role"] == "user" and m["id"] != "q"]
    ticket = f"## Issue #1: DESCRIBED\n\nhttps://github.com/{REPO}/issues/1\n\n(no description)\n"
    assert "Your user is in this chat" in check_first_message(prompt, f"\n\n{ticket}")
    assert not (board.checkout / "work.txt").exists()
    assert [pull["title"] for pull in github.pulls.values()] == ['feat: say "hoot"']


def test_the_schedule_works_a_ticket_in_the_chat_that_made_it(board, github):
    """With WORK_ISSUES on, the board goes on in that chat by itself. A second ticket from the same
    chat gets a chat of its own, and so does one whose chat has no coding agent, or stays away.

    By hand: turn WORK_ISSUES on, and make two tickets in one chat."""
    from open_webui.models.chats import Chats

    board.make()
    chat, plain, away = talk(board), talk(board, "mock-model"), talk(board)

    def make(title, chat_id, **arguments):
        asked = {"title": title, "column": "ready-for-agent", "confirmed": True}
        return board.step("create_issue", chat_id=chat_id, **asked, **arguments)

    make("First", chat)
    assert "this_chat" not in make("Second", chat)
    assert "a chat of its own" in make("Third", plain)["this_chat"]
    assert "this_chat" not in make("Fourth", away, this_chat=False)
    elsewhere = talk(board, "agent:other:codex:x", machine="other")
    assert "this_chat" not in make("Fifth", elsewhere)
    for id in (away, elsewhere):
        assert board.owui.run(Chats.get_chat_by_id(id)).folder_id is None
    for number in (1, 2, 3):
        board.sync(work=True)
        board.until(number, "in-review")
    worked = [board.cards()[number].data["banjo"]["chat"] for number in (1, 2, 3)]
    assert worked[0] == chat and not {chat, plain} & set(worked[1:])


def test_a_prepared_chat_goes_when_nobody_needs_it(board, github):
    """The issue moves on, or WORK_ISSUES comes on: the chat that nobody answered goes, with its
    unused worktree. One that the user deleted does not come back by itself.

    By hand: move an issue with a prepared chat to Needs info, and delete the chat of another."""
    from open_webui.models.chats import Chats

    for number in (1, 2, 3):
        github.add(number, "Owls", "ready-for-agent")
    board.make()
    board.sync()
    chats = {number: chat_of(board, number).id for number in (1, 2, 3)}
    tree = board.checkout.parent / "owls-worktrees"
    assert (tree / "issue-1").is_dir()

    def there(number) -> bool:
        return board.owui.run(Chats.get_chat_by_id(chats[number])) is not None

    board.step("move_issue", issue="1", column="needs-info")
    board.owui.run(Chats.delete_chat_by_id(chats[2]))
    board.owui.run(board.plugin.instance.sync())
    assert not there(1) and not (tree / "issue-1").exists()
    assert "agent/issue-1" not in git(board.checkout, "branch", "--list")
    assert board.status()[0]["waiting_for_your_start"].keys() == {"3"}
    assert board.start(issue=2)["waiting_for_you"].keys() == {"2"}  # they asked for it

    github.issues[2]["labels"] = ["needs-info"]
    board.sync(work=True)
    board.until(3, "in-review")
    assert not there(3) and chat_of(board, 3) is not None


def test_a_chat_does_not_wait_for_the_schedule(board, github):
    """An answer in a prepared chat moves the card at once, and the end of the agent's work opens the
    pull request. This needs no webhook: Open-WebUI itself tells the plugin.

    By hand: answer start in a prepared chat, and look at the card. When the agent has finished, look
    at the pull requests."""
    github.add(1, "SLOW DESCRIBED", "ready-for-agent")
    board.make()
    board.sync()
    reply = send_in(board, 1, "start")
    board.wait(lambda: github.moves)
    assert github.moves == [(1, ["in-progress"])]
    assert github.pulls == {}
    board.go_on()
    finish_answer(board, 1, reply)
    settle(board)
    assert board.cards()[1].status == "in-review" and len(github.pulls) == 1


def test_two_workers_do_not_submit_the_same_work(board, github):
    """The schedule and a chat can be on two workers. While one submits the work of a card, the other
    one leaves it alone. The next turn finds what is left.

    By hand: none, it needs two workers at the same moment."""
    github.add(1, "NOTHING yet", "ready-for-agent")
    board.make()
    board.sync(work=True)
    board.until(1, "ready-for-human")
    commit(board, 1, "the work")
    later_turn(board, 1, FINISHED)
    jobs = type(board.owui.tool("banjo").instance).start_issue.__globals__
    claim = f"go-on:{board.cards()[1].id}"
    assert board.owui.run(jobs["plugin_claim"](claim, 300))
    assert board.step("submit_issue") == {"moved": {}}
    assert github.pulls == {}
    board.owui.run(jobs["plugin_unclaim"](claim))
    assert board.step("submit_issue") == {"moved": {"1": "in-review"}}
    assert len(github.pulls) == 1


def test_a_talk_elsewhere_does_nothing(board, github, reads):
    """A chat that is on no card, or that is not the one of its card's work, is not the board's.

    By hand: write in another chat, and look at the board."""
    github.add(1, "DESCRIBED", "ready-for-agent")
    board.make()
    before = len(github.writes)
    event = {"subject": {"id": talk(board)}, "data": {}}
    board.owui.run(board.plugin.instance.event(event, "chat.response_completed"))
    settle(board)
    assert len(github.writes) == before
