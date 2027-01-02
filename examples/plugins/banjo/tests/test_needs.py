"""What needs the user: the tag `needs-you`, the status, and the calls on the card and in the inbox."""

import time

from banjo_bench import FINISHED, by_hand, calls, filtered, inbox, talk


def test_a_start_needs_the_user(board, github):
    """A card with a prepared chat has the tag needs-you, until the user starts the agent or moves the
    card. The user's own tags stay, and Open-WebUI finds the cards by the tag. The agent works then, so
    nothing needs the user. With WORK_ISSUES on, the board starts the agent itself."""
    github.add(1, "SLOW DESCRIBED", "ready-for-agent")
    github.add(2, "Other", "ready-for-agent")
    github.add(3, "Not mine", "ready-for-agent", mine=False)
    github.add(4, "New", "needs-triage")
    board.make()
    api = board.owui.client(board.ada)
    url = f"/api/v1/tasks/id/{board.cards()[1].id}/tags"
    api.post(url, json={"name": "owls"}).raise_for_status()
    board.sync()
    assert board.tags(1) == {"owls", "needs-you"} and filtered(board, "needs-you") == {1, 2}
    shown = board.needs()
    assert {n: (kind, link) for n, (kind, _, link) in shown.items()} == {
        n: ("start", f"/c/{board.chat_of(n).id}") for n in (1, 2)
    }

    # The tag is the board's: one that a person sets or removes does not stay.
    other = f"/api/v1/tasks/id/{board.cards()[4].id}/tags"
    api.post(other, json={"name": "needs-you"}).raise_for_status()
    api.request("DELETE", url, json={"name": "needs-you"}).raise_for_status()
    board.step("sync_board")
    assert filtered(board, "needs-you") == {1, 2} and board.tags(4) == set()

    reply = board.send_in(1, "start")
    board.until_tagged(1, False)
    assert board.cards()[1].status == "in-progress" and board.tags(1) == {"owls"}
    board.move(2, "needs-info", wait=False)
    board.until_tagged(2, False)
    assert board.needs() == {}
    board.go_on()
    board.finish_answer(1, reply)
    board.settle()
    [pull] = github.pulls
    github.check(pull, "test")
    board.step("follow_pull_requests")
    assert board.cards()[1].status == "in-review" and board.tags(1) == {"owls", "needs-you"}

    github.add(5, "HANG", "ready-for-agent")
    board.sync()
    assert "needs-you" in board.tags(5)
    github.issues[5]["labels"] = ["needs-info"]
    github.add(6, "Next", "ready-for-agent")
    board.step("sync_board")
    assert "needs-you" not in board.tags(5)
    board.sync(work=True)  # an agent starts, and the next issue waits for the board only
    assert board.tags(6) == set() and set(board.needs()) == {1}


def test_a_ticket_that_waits_in_the_chat_that_made_it_needs_the_user(board, github):
    """With WORK_ISSUES off, the user starts such a ticket in its own chat. The tag says so."""
    board.make()
    chat = talk(board)
    arguments = {"title": "NOTHING", "column": "ready-for-agent", "confirmed": True}
    board.step("create_issue", chat_id=chat, **arguments)
    board.sync()
    assert "needs-you" in board.tags(1)
    kind, _, link = board.needs()[1]
    assert (kind, link) == ("start", f"/c/{chat}")


def test_an_agent_that_stopped_needs_the_user(board, github):
    """An issue whose agent failed has the tag. An answer in its chat takes it off while the agent works,
    and it comes back when the agent stops again. A move of the card takes it off, too. An issue that a
    person put in Ready for human has no agent to look at, and no tag."""
    github.add(1, "NOTHING", "ready-for-agent")
    github.add(2, "For a person", "ready-for-human")
    board.make()
    board.sync(work=True)
    board.until(1, "ready-for-human")
    board.settle()
    assert "needs-you" in board.tags(1) and board.tags(2) == set()
    found = board.needs()
    assert found.keys() == {1} and found[1][0] == "failure" and "no commits" in found[1][1]
    assert found[1][2] == f"/c/{board.chat_of(1).id}"

    reply = board.send_in(1, "SLOW: say NOTHING yet")
    board.until_tagged(1, False)
    assert board.needs() == {}
    board.go_on()
    board.finish_answer(1, reply)
    board.until_tagged(1)
    board.move(1, "needs-info")
    assert board.tags(1) == set() and board.needs() == {}


def test_a_failure_without_a_chat_needs_the_user(board, github):
    """The work failed before the agent had a chat. The status links to the card then."""
    (board.checkout.parent / "owls-worktrees").write_text("not a folder")
    board.work("Work")
    card = board.until(1, "ready-for-human")
    board.settle()
    kind, what, link = board.needs()[1]
    assert "needs-you" in board.tags(1)
    assert (kind, link) == ("failure", f"/tasks/{card.id}")
    assert what == card.data["banjo"]["error"]
    [said] = calls(board, 1)
    assert what in said and "It has no chat" in said and len(inbox(board)) == 1


def test_a_talk_that_the_user_started_needs_an_answer(board, github, monkeypatch):
    """The user asked something in a prepared chat, and the agent answered. The issue is in progress, and
    nothing happens before the user goes on. A reply that Open-WebUI did not finish needs them, too."""
    from open_webui.models.chats import Chats

    github.add(1, "NOTHING yet", "ready-for-agent")
    board.make()
    board.sync()
    board.answer_in(1, "What will you do?")
    board.settle()
    assert "needs-you" in board.tags(1) and board.needs()[1][0] == "question"

    # As a restart leaves it: the reply is open, and no run works on it.
    chat = board.chat_of(1)
    change = Chats.upsert_message_to_chat_by_id_and_message_id
    board.owui.run(change(chat.id, chat.chat["history"]["currentId"], {"done": False}))
    clock = type(board.owui.tool("banjo").instance).start_issue.__globals__
    monkeypatch.setitem(clock, "now", lambda: int(time.time()) + 600)
    board.tick()
    kind, what, _ = board.needs()[1]
    assert kind == "failure" and "before the agent was done" in what


def test_the_one_that_waits_longest_is_first(board, github):
    """The status lists the oldest wait first, with its minutes. A board from an older version gets the
    tags at its first sync, and its cards count from when they came to their column. The legend of its
    diagram changes with it."""
    from open_webui.internal.db import get_async_db_context
    from open_webui.models.tags import Tags
    from open_webui.models.tasks import Task

    github.add(1, "DESCRIBED", "ready-for-agent")
    github.add(2, "NOTHING", "ready-for-agent")
    board.make()
    by_hand(board, {"action": "update", "id": "legend", "changes": {"text": "✋ needs a person"}})
    for number, column in ((1, "in-review"), (2, "ready-for-human")):
        board.start(issue=number) if number == 1 else None
        board.sync(work=True)
        board.until(number, column)
        board.settle()

    async def older(number, minutes):
        async with get_async_db_context() as db:
            card = await db.get(Task, cards[number].id)
            new = ("needs", "look")
            kept = {k: v for k, v in card.data["banjo"].items() if k not in new}
            card.data = {**card.data, "banjo": kept}
            card.status_at = int(time.time()) - minutes * 60
            await db.commit()
        await Tags.remove_tag_from_resource("task", cards[number].id, "needs-you", board.ada.id)

    cards = board.cards()
    board.owui.run(older(1, 10))
    board.owui.run(older(2, 90))
    assert board.tags(1) == board.tags(2) == set()
    board.step("sync_board")
    assert "needs-you" in board.tags(1) & board.tags(2)
    listed = board.status()[0]["needs_you"]
    assert [(e["issue"], e["kind"], e["minutes"]) for e in listed] == [
        (2, "failure", 90),
        (1, "review", 10),
    ]
    legend = board.drawing()[0]["legend"]["text"]
    assert "✋ needs you" in legend and "a person" not in legend


def test_the_calls_come_from_an_account_that_nobody_can_use(board, github):
    """The comments and the entries are from one archived account with the name Banjo. Nobody can sign in
    with it, mention it or find it among the active users. If an admin deletes it, the next call makes it
    again."""
    from open_webui.models.auths import Auths
    from open_webui.models.users import Users

    def accounts() -> list:
        found = board.owui.run(Users.get_users(filter={"query": "banjo"}))["users"]
        return [u for u in found if u.name == "Banjo"]

    def stop(number) -> None:
        github.add(number, "NOTHING", "ready-for-agent")
        board.tick()
        board.until(number, "ready-for-human")
        board.settle()

    active = board.owui.run(Users.get_num_users())
    board.make()
    board.sync(work=True)
    assert accounts() == []  # nothing called yet
    stop(1)
    stop(2)
    [account] = accounts()
    assert account.archived_at and account.role == "pending"
    assert board.owui.run(Users.get_num_users()) == active
    query = {"resource_type": "task", "resource_id": board.cards()[1].id, "query": "banjo"}
    found = board.owui.client(board.ada).get("/api/v1/comments/mentions", params=query)
    assert found.raise_for_status().json() == []

    async def any_password(_):
        return True

    assert board.owui.run(Auths.authenticate_user(account.email, any_password)) is None
    assert [e["actor"]["id"] for e in inbox(board)] == [account.id] * 2

    board.owui.run(Users.delete_user_by_id(account.id))
    stop(3)
    assert len(accounts()) == 1
    assert [e["actor"] and e["actor"]["name"] for e in inbox(board)] == ["Banjo", None, None]


def test_an_agent_that_stopped_calls_the_user(board, github):
    """The card gets the question that an agent ended its work with, or the reason of a failure, and the
    issue does not. After the user went on in the chat, or deleted the comment, it does not come back."""
    github.add(1, "NOTHING QUESTION", "ready-for-agent")
    github.add(2, "For a person", "ready-for-human")
    board.make()
    board.sync(work=True)
    board.until(1, "ready-for-human")
    board.settle()
    board.tick()
    [asked] = calls(board, 1)
    assert "- barn owls (I recommend these)" in asked and len(inbox(board)) == 1
    assert [n for n, _ in github.said] == [1] and "owls" not in github.said[0][1]
    assert calls(board, 2) == []

    [made] = [c for c in board.comments(1) if c["content"] == asked]
    api = board.owui.client(board.ada)
    api.delete(f"/api/v1/comments/{made['id']}", params={"etag": made["etag"]}).raise_for_status()
    board.tick()
    assert calls(board, 1) == [] and inbox(board) == []

    board.commit(1, "feat: barn owls")
    board.later_turn(1, FINISHED)
    board.tick()  # it looks at the card first, and opens the pull request after that
    assert board.cards()[1].status == "in-review" and len(github.pulls) == 1
    assert calls(board, 1) == [] and inbox(board) == []

    github.add(3, "NOTHING", "ready-for-agent")
    board.tick()
    board.until(3, "ready-for-human")
    board.settle()
    board.tick()
    [why] = calls(board, 3)
    assert "no commits" in why and len(inbox(board)) == 1
    assert [n for n, _ in github.said] == [1, 3] and "no commits" not in github.said[1][1]
    # Another try that fails in the same way is another call.
    board.move(3, "ready-for-agent")
    board.tick()
    board.until(3, "ready-for-human")
    board.settle()
    assert len(calls(board, 3)) == len(inbox(board)) == 2


def test_a_talk_in_the_chat_calls_the_user_once(board, github):
    """The user talks with the agent in a prepared chat. The card has the tag after each reply, but only
    the first one writes a comment."""
    github.add(1, "NOTHING yet", "ready-for-agent")
    board.make()
    board.sync()
    assert calls(board, 1) == [] and inbox(board) == []  # a start is no question
    for text in ("NOTHING yet: what will you do?", "NOTHING yet: and then?"):
        reply = board.send_in(1, text)
        board.finish_answer(1, reply)
        board.settle()
        assert board.needs()[1][0] == "question"
    [said] = calls(board, 1)
    assert "waits for you" in said and len(inbox(board)) == 1


def test_no_call_without_comments_or_notifications(board, github):
    """Without comments there is no call, and without notifications there is only the comment. The tag and
    the status work all the same."""
    board.owui.config["comments.enable"] = board.owui.config["notifications.enable"] = False
    board.work("ASKS")
    board.until_it_waits(1)
    board.until_tagged(1)
    board.tick()
    assert board.needs()[1][0] == "question"
    board.owui.config["comments.enable"] = True
    assert calls(board, 1) == []
    board.tick()
    assert len(calls(board, 1)) == 1
    board.owui.config["notifications.enable"] = True
    assert inbox(board) == [] and github.said == []


def test_a_stopped_card_from_an_older_version_calls_once(board, github):
    """A card that stopped before the update gets one call. A later reply in its chat, or the end of the
    chat, does not bring the old reason again."""
    from open_webui.models.chats import Chats

    github.add(1, "NOTHING", "ready-for-agent")
    github.add(2, "NOTHING QUESTION", "ready-for-agent")
    board.make()
    board.owui.config["comments.enable"] = False
    board.sync(work=True)
    board.until(1, "ready-for-human")
    board.settle()
    board.tick()
    board.until(2, "ready-for-human")
    board.settle()
    board.keep(1, without=("needs", "stopped_at", "called"))
    board.owui.config["comments.enable"] = True
    board.tick()
    board.tick()
    assert len(calls(board, 1)) == len(calls(board, 2)) == 1

    board.later_turn(1, "Which owls do you mean?")
    board.owui.run(Chats.delete_chat_by_id(board.chat_of(2).id))
    board.tick()
    assert ["no commits" in text for text in calls(board, 1)] == [True, False]
    assert len(calls(board, 2)) == 1 and board.needs()[2][0] == "failure"


def test_a_call_that_failed_comes_with_the_next_sync(board, github, monkeypatch):
    """When the inbox does not take the entry, the tag still comes, and the next sync adds the entry without
    a second comment. A card that a person moved to Ready for human has no reason to call for."""
    from open_webui.models import notifications

    async def broken(**_):
        raise RuntimeError("no inbox")

    github.add(1, "NOTHING", "ready-for-agent")
    board.make()
    with monkeypatch.context() as patch:
        patch.setattr(notifications, "insert_notifications", broken)
        board.sync(work=True)
        board.until(1, "ready-for-human")
        board.settle()
        assert "needs-you" in board.tags(1) and inbox(board) == []
    board.tick()
    assert len(calls(board, 1)) == len(inbox(board)) == 1

    board.move(1, "needs-info")
    board.move(1, "ready-for-human")
    assert board.needs()[1][1] == "It needs a person."
    assert len(calls(board, 1)) == len(inbox(board)) == 1
