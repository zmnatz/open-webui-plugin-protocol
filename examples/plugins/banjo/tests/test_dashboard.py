"""The lists for Home, and the dashboard on a Portal."""

import json
import re

import pytest
from banjo_bench import PLUGIN, REPO, add_mcp, finish_answer, free_port, send_in, settle

LISTS = ("in_work", "needs_you", "triage")


def page_finds(board, user, name, **question) -> dict:
    """{title: task} of what a list's page gets from Open-WebUI's own tool, for the one who looks."""
    from owpp.lib import plugin_artifact_id

    call = {"name": "builtin.search_tasks", "arguments": {**question, "count": 50}}
    url = f"/api/v1/artifacts/{plugin_artifact_id(name, 'banjo')}/call"
    answer = board.owui.client(user).post(url, json=call)
    answer.raise_for_status()
    return {task["title"]: task for task in answer.json()["result"]}


def test_the_lists_are_installed_with_a_widget_for_home(board):
    """Banjo comes with three artifacts: needs you, in work, and triage. Each has a Home widget, and may
    call one tool of Open-WebUI, which only reads. A user who is not an admin cannot open them. The
    script is the same file in each folder.

    By hand: open Library > Artifacts as an admin. The three lists are there. In the menu of one, choose
    Add to Home. Look again as a user who is not an admin: they are not there."""
    from owpp.lib import plugin_artifact_id

    bob = board.owui.add_user("Bob")
    for name in LISTS:
        id = plugin_artifact_id(name, "banjo")
        kept = board.owui.artifacts[id]
        files = [file["path"] for file in kept.data["files"]]
        assert files == ["index.html", "tasks.js", "widget.html"]
        shown = board.owui.client(board.ada).get(f"/api/v1/artifacts/{id}").json()
        assert shown["data"]["tools"] == [{"name": "builtin.search_tasks", "read_only": True}]
        assert board.owui.client(bob).get(f"/api/v1/artifacts/{id}").status_code == 403
    scripts = {(PLUGIN / f"artifacts/{name}/tasks.js").read_text() for name in LISTS}
    assert len(scripts) == 1


def test_the_lists_find_the_tasks_of_the_one_who_looks(board, github):
    """A page asks for the tasks that are assigned to the viewer, and for those of nobody. The names of
    the columns and the tag in its script are the ones that the board gives its tasks. Another admin does
    not get the tasks of a folder that they cannot open.

    By hand: put issues in Needs triage, Needs info and In review, and one in Ready for agent with
    WORK_ISSUES off. Open each list. It shows the issues of its columns, and Needs you shows the one that
    you can start. Open the lists as another admin: they are empty."""
    github.add(1, "New", "needs-triage")
    github.add(2, "Nobody's", "needs-triage", mine=False)
    github.add(3, "Unclear", "needs-info")
    github.add(4, "Start me", "ready-for-agent")
    github.add(5, "Look", "in-review")
    folder = board.make()
    board.sync()
    triage = page_finds(board, board.ada, "triage", status="todo", assignee="me")
    assert triage["#1 New"]["status"] == "Needs triage" and "#2 Nobody's" not in triage
    assert "#2 Nobody's" in page_finds(board, board.ada, "triage", status="todo", assignee="none")
    waiting = page_finds(board, board.ada, "triage", status="waiting", assignee="me")
    assert waiting["#3 Unclear"]["status"] == "Needs info"
    work = page_finds(board, board.ada, "in_work", status="in_progress", assignee="me")
    assert work["#5 Look"]["status"] == "In review"
    mine = page_finds(board, board.ada, "needs_you", tag="needs-you", assignee="me")
    assert list(mine) == ["#4 Start me"] and mine["#4 Start me"]["tags"] == ["needs-you"]

    other = board.owui.add_user("Eve", role="admin")
    for assignee in ("me", "none"):
        assert page_finds(board, other, "triage", status="todo", assignee=assignee) == {}

    script = (PLUGIN / "artifacts/triage/tasks.js").read_text()
    named = re.findall(r"columns: \[(.*)\]", script)
    names = {name.strip("' ") for line in named for name in line.split(",")}
    assert names == {"Needs triage", "Needs info", "In progress", "In review"}
    columns = (
        board.owui.client(board.ada).get(f"/api/v1/folders/{folder}").json()["meta"]["statuses"]
    )
    assert names <= {column["name"] for column in columns}
    assert "NEEDS_YOU = 'needs-you'" in script


def test_a_dashboard_on_a_portal_follows_the_board(board, github, portal):
    """The owner chooses a screen of their Portal, and it shows a dashboard of the board. To ask which
    screens there are changes nothing. Later changes go to the store that the page reads, and the page
    stays. The status says on which screens it is.

    By hand: with a Portal as an MCP server in Open-WebUI, ask Banjo in a chat to show the board on a
    screen. Change a label on GitHub, and sync. The screen shows it without a reload."""
    github.add(1, "Hoot", "needs-triage")
    github.add(2, "Fly", "ready-for-human")
    github.add(3, "Nest", "in-progress")
    github.add(4, "Sleep", "ready-for-agent")
    github.blocked_by[4] = [1]
    board.make()
    settle(board)
    assert not portal.stores and "portal" not in board.status()[0]

    listed = board.step("show_on_portal")
    assert [screen["name"] for screen in listed["screens"]] == ["Office", "Hall"]
    assert portal.named("Office")["content"] == "<h1>Dinner</h1>" and not portal.stores

    assert board.step("show_on_portal", screen="office")["shown_on"] == "Office"
    page, [store] = portal.named("Office"), portal.stores
    assert board.ada.id in page["content"] and "portal.stores.board" in page["content"]
    assert "Hoot" not in page["content"]  # what changes is only in the store
    assert page["stores"] == {"board": {"id": store, "access": "read"}}
    assert 'id="banjo"' in page["content"] and 'id="pasture"' in page["content"]
    assert portal.named("Hall")["content"] is None
    assert board.status()[0]["portal"] == {"screens": ["Office"]}
    assert [shown["repo"] for shown in portal.data["boards"]] == [REPO]  # no list to choose from
    assert portal.rows("work") == [
        {"title": "#3 Nest", "column": "in-progress", "says": "In progress"}
    ]
    incoming = [(row["title"], row["says"]) for row in portal.rows("incoming")]
    assert incoming == [
        ("#4 Sleep", "Blocked"),
        ("#2 Fly", "Ready for human"),
        ("#1 Hoot", "Needs triage"),
    ]

    shown = page["content"]
    github.issues[1]["labels"] = ["in-review"]
    board.step("sync_board")
    settle(board)
    assert [row["title"] for row in portal.rows("work")] == ["#1 Hoot", "#3 Nest"]
    counts = {column["id"]: column["count"] for column in portal.data["boards"][0]["columns"]}
    assert counts["in-review"] == 1 and counts["needs-triage"] == 0
    assert portal.named("Office")["content"] == shown

    # A new issue from a chat does not wait for the next sync. The newest is the first one.
    made = {"title": "Molt", "this_chat": False, "confirmed": True}
    board.step("create_issue", **made)
    settle(board)
    assert portal.rows("incoming")[0] == {
        "title": "#5 Molt",
        "column": "needs-triage",
        "says": "Needs triage",
    }


def add_bats(board, *issues) -> str:
    """A second board, ada/bats, with these issues (number, title, column). The stand-in for GitHub has
    only one repository, so the schedule does not know this one. Returns the folder's id."""
    from open_webui.models.folders import FolderForm, Folders

    module = board.owui.tool("banjo").module

    async def add():
        folder = await Folders.insert_new_folder(board.ada.id, FolderForm(name="bats"))
        [owls] = await module.load_boards(board.ada.id)
        bats = owls.model_copy(update={"folder_id": folder.id, "repo": "ada/bats"})
        await module.save_boards(board.ada.id, lambda boards: [*boards, bats])
        for number, title, column in issues:
            issue = module.Issue(number=number, title=title, labels=[column])
            await module.show_issue(board.ada, bats, issue)
        return folder.id

    return board.owui.run(add())


def test_a_dashboard_shows_all_projects_together_and_each_one(board, github, portal):
    """With more than one board, the dashboard opens with all projects together, and has each one too, so
    that the list on the screen can go to it. In the first view, each task says its project, the numbers
    count all, and a project with many tasks does not hide the others. A change of one board keeps the
    others there. No board has to be named.

    By hand: make two boards, and ask Banjo for the dashboard. Choose a project in the list on the
    screen, and then All projects again."""
    for number in range(1, 34):
        github.add(number, "Hoot", "needs-triage")
    owls = board.make()
    bats = add_bats(board, (1, "Hang", "needs-triage"), (2, "Flap", "in-progress"))
    settle(board)
    shown = board.step("show_on_portal", screen="Hall")
    assert shown["opens_with"] == "all projects"
    assert '<meta name="banjo-first"' not in portal.named("Hall")["content"]
    views = [(view["id"], view["repo"]) for view in portal.data["boards"]]
    assert views == [("all", "All projects"), (bats, "ada/bats"), (owls, REPO)]
    rows = portal.rows("incoming")
    assert [(row["project"], row["title"]) for row in rows[:3]] == [
        ("bats", "#1 Hang"),
        ("owls", "#33 Hoot"),
        ("owls", "#32 Hoot"),
    ]
    together = portal.data["boards"][0]
    assert together["incoming"]["count"] == 34 and len(rows) == 30
    counts = {column["id"]: column["count"] for column in together["columns"]}
    assert counts["needs-triage"] == 34 and counts["in-progress"] == 1
    assert [row["title"] for row in portal.rows("incoming", 1)] == ["#1 Hang"]
    assert "project" not in portal.rows("incoming", 1)[0]
    assert [status["portal"] for status in board.status()] == [{"screens": ["Hall"]}] * 2

    github.issues[1]["labels"] = ["in-review"]
    board.step("sync_board", repo=REPO)
    settle(board)
    assert [row["title"] for row in portal.rows("work")] == ["#2 Flap", "#1 Hoot"]


def test_all_projects_show_the_longest_wait_first(board, github):
    """What needs the owner is in the order of the wait, whichever project it is in. Two repositories with
    the same name show their owners, too. A repository in a subgroup shows its own name.

    By hand: none, it needs two repositories with the same name."""
    module = board.owui.tool("banjo").module

    def shown(repo, *waits):
        needs = [{"title": f"#{since}", "since": since} for since in waits]
        none = {"count": 0, "rows": []}
        lists = {"needs": {"count": len(needs), "rows": needs}}
        return {
            "repo": repo,
            "columns": [],
            "work": none,
            "incoming": none,
            "reviews": none,
            **lists,
        }

    merged = module.together(
        [
            shown("ada/owls", 3, 4),
            shown("bob/owls", 1),
            shown("ada/bats", 2),
            shown("birds/night/jays", 5),
        ]
    )
    assert [(row["title"], row["project"]) for row in merged["needs"]["rows"]] == [
        ("#1", "bob/owls"),
        ("#2", "bats"),
        ("#3", "ada/owls"),
        ("#4", "ada/owls"),
        ("#5", "jays"),
    ]


def test_a_dashboard_can_open_with_one_project(board, github, portal):
    """A screen that nobody can touch opens with the project that the owner names. The others stay in its
    list. A project without a board is refused.

    By hand: with two boards, ask Banjo to show one of them on a screen."""
    board.make()
    bats = add_bats(board)
    assert (
        "Say which board" in board.step("show_on_portal", screen="Hall", repo="ada/cats")["error"]
    )
    assert portal.named("Hall")["content"] is None
    shown = board.step("show_on_portal", screen="Hall", repo="Ada/Bats")
    assert shown["opens_with"] == "ada/bats" and len(portal.data["boards"]) == 3
    assert f'<meta name="banjo-first" content="{bats}">' in portal.named("Hall")["content"]


def test_a_deleted_board_leaves_the_dashboard(board, github, portal):
    """When the owner deletes the folder of a board, its titles leave the screen at the next turn of the
    schedule, also when it was the last board. A new board comes to it by itself. Without a board, there is
    no dashboard to show, and one that is there can still be removed.

    By hand: delete the folder of a board that is on a screen, and wait for the schedule."""
    from open_webui.models.folders import Folders

    assert "no board" in board.step("show_on_portal", screen="Hall")["error"]
    owls = board.make()
    bats = add_bats(board, (1, "Hang", "needs-triage"))
    board.step("show_on_portal", screen="Hall")

    def delete(folder):
        board.owui.run(Folders.delete_folder_by_id_and_user_id(folder, board.ada.id))
        board.owui.run(board.plugin.instance.sync())
        settle(board)

    delete(bats)
    assert [shown["repo"] for shown in portal.data["boards"]] == [REPO]
    delete(owls)
    assert portal.data["boards"] == []
    owls = board.make()  # a new board comes to the screen by itself
    settle(board)
    assert [shown["repo"] for shown in portal.data["boards"]] == [REPO]
    delete(owls)
    assert board.step("show_on_portal", remove=True)["dashboard"] == "removed"
    assert portal.data == {} and portal.named("Hall")["content"] is None


def test_a_dashboard_shows_what_needs_the_owner_and_not_the_question(board, github, portal):
    """An agent that asks something, and a review, show on the dashboard with the title of the issue.
    The text of the question does not: anybody near the screen can read it.

    By hand: give an agent an issue that leaves a decision open, and look at the screen."""
    github.add(1, "QUESTION", "ready-for-agent")
    board.make()
    board.step("show_on_portal", screen="Hall")
    board.sync(work=True)
    board.until(1, "ready-for-human")
    settle(board)
    [row] = portal.rows("needs")
    assert row.pop("since") > 0
    assert row == {"title": "#1 QUESTION", "column": "ready-for-human", "says": "has a question"}
    assert portal.rows("incoming") == []  # it is in one list only
    assert "barn" not in json.dumps(portal.data)


def test_a_dashboard_shows_an_agent_at_work(board, github, portal):
    """While an agent works, its issue says so, also when the owner started it in the prepared chat. After
    it, the pull request waits for the owner, or for its checks.

    By hand: answer start in the chat of a ready issue, and look at the screen."""
    github.add(1, "SLOW DESCRIBED", "ready-for-agent")
    board.make()
    board.step("show_on_portal", screen="Hall")
    board.step("start_issue")
    reply = send_in(board, 1, "start")
    at_work = [
        {
            "title": "#1 SLOW DESCRIBED",
            "column": "in-progress",
            "state": "busy",
            "says": "Agent at work",
        }
    ]
    board.wait(lambda: portal.rows("work") == at_work)
    board.go_on()
    finish_answer(board, 1, reply)
    settle(board)
    module = board.owui.tool("banjo").module
    for look, needs, says, state in (
        ("running", None, "In review, checks run", "checks"),
        ("ready", {"kind": "review", "since": 1}, "In review, needs you", None),
    ):
        card = board.cards()[1].id
        board.owui.run(
            module.note(board.ada, card, look={"state": look}, needs=needs, column="in-review")
        )
        shown = board.owui.run(module.dashboard(board_of_ada(board)))
        assert shown["work"]["rows"][0]["says"] == says
        assert shown["work"]["rows"][0]["column"] == "in-review"
        assert shown["work"]["rows"][0].get("state") == state


def board_of_ada(board):
    [found] = board.owui.run(board.owui.tool("banjo").module.load_boards(board.ada.id))
    return found


def test_a_dashboard_shows_the_reviews_asked_of_the_owner(board, github, portal):
    """A pull request of another person that the owner has to review is in a list of its own. It says
    whether the owner can begin. Why not is in the status: it can be more than the checks.

    By hand: let another person ask you to review a pull request of an issue, and look at the screen."""
    github.add(1, "Hoot", "in-progress")
    board.make()
    module = board.owui.tool("banjo").module
    for waits, says in (("It is a draft.", "not ready yet"), (None, "ready for you")):
        review = {"asked": True, "chat": None, "waits": waits, "at": 1}
        board.owui.run(module.note(board.ada, board.cards()[1].id, reviews={"50": review}))
        shown = board.owui.run(module.dashboard(board_of_ada(board)))
        assert shown["reviews"]["rows"] == [{"title": "Pull request #50 for #1 Hoot", "says": says}]


def test_a_dashboard_counts_all_tasks_and_shows_the_first(board, github):
    """A list has at most 30 entries, and the number over it counts all.

    By hand: look at the dashboard of a repository with more than 30 open issues."""
    for number in range(1, 34):
        github.add(number, "Hoot", "needs-triage")
    board.make()
    shown = board.owui.run(board.owui.tool("banjo").module.dashboard(board_of_ada(board)))
    assert shown["incoming"]["count"] == 33 and len(shown["incoming"]["rows"]) == 30
    assert shown["incoming"]["rows"][0]["title"] == "#33 Hoot"


def test_a_portal_that_is_down_stops_nothing(board, github, portal):
    """The board goes on without its dashboard, and the status says why. The dashboard cannot be removed
    then, so the board still knows it. The next sync after the Portal is back brings it up to date.

    By hand: stop the Portal, sync, and ask for the status. Start it again, and sync."""
    github.add(1, "Hoot", "needs-triage")
    board.make()
    board.step("show_on_portal", screen="Hall")
    portal.down = True
    github.issues[1]["labels"] = ["needs-info"]
    assert "error" not in board.step("sync_board")
    settle(board)
    assert board.cards()[1].status == "needs-info"
    assert "Portal is down" in board.status()[0]["portal"]["problem"]
    assert portal.rows("incoming")[0]["says"] == "Needs triage"
    assert "Portal is down" in board.step("show_on_portal", remove=True)["error"]
    portal.down = False
    board.step("sync_board")
    settle(board)
    assert portal.rows("incoming")[0]["says"] == "Needs info"
    assert board.status()[0]["portal"] == {"screens": ["Hall"]}


def test_a_dashboard_is_removed_only_where_it_still_shows(board, github, portal):
    """To remove the dashboard clears its screens, and empties its store. A screen that shows something
    else by now keeps that. The same store is used when the dashboard comes back.

    By hand: show the dashboard on two screens, show something else on one of them, and ask Banjo to
    remove the dashboard."""
    board.make()
    assert "no dashboard" in board.step("show_on_portal", remove=True)["error"]
    for screen in ("Office", "Hall"):
        board.step("show_on_portal", screen=screen)
    assert len(portal.stores) == 1
    portal.named("Office")["content"] = "<h1>Dinner</h1>"
    assert board.step("show_on_portal", remove=True)["dashboard"] == "removed"
    assert portal.named("Office")["content"] == "<h1>Dinner</h1>"
    assert portal.named("Hall")["content"] is None
    assert portal.data == {} and "portal" not in board.status()[0]
    board.step("sync_board")
    settle(board)
    assert portal.data == {}
    board.step("show_on_portal", screen="Hall")
    assert len(portal.stores) == 1 and portal.data["boards"][0]["repo"] == REPO


def test_a_dashboard_can_be_removed_after_its_screen_or_portal_is_gone(board, github, portal):
    """A screen, a store or a Portal that is no longer there does not hold the board to its dashboard. The
    answer says what was not cleared.

    By hand: remove the screen in the admin page of the Portal, then ask Banjo to remove the dashboard."""
    board.make()
    board.step("show_on_portal", screen="Hall")
    hall = portal.screens.pop("b" * 24)
    [why] = board.step("show_on_portal", remove=True)["not_cleared"]
    assert why.startswith("Hall: ") and portal.data == {}
    portal.screens["b" * 24] = hall
    board.step("show_on_portal", screen="Hall")
    portal.stores.clear()
    assert "not_cleared" not in board.step("show_on_portal", remove=True)
    board.step("show_on_portal", screen="Hall")
    board.owui.config["tool_server.connections"] = []
    assert "no longer" in board.step("show_on_portal", remove=True)["not_cleared"][0]
    assert "portal" not in board.status()[0]


def test_a_lost_answer_of_the_portal_does_not_lose_the_page(board, github, portal):
    """The Portal shows the page, and its answer does not arrive. The board knows the dashboard all the
    same. When the Portal refused the page, the board has no dashboard.

    By hand: none, it is a matter of the connection."""
    board.make()
    portal.refuses = True
    assert "refused" in board.step("show_on_portal", screen="Hall")["error"]
    assert "portal" not in board.status()[0]
    portal.refuses, portal.loses = False, True
    assert board.step("show_on_portal", screen="Hall")["shown_on"] == "Hall"
    assert board.status()[0]["portal"] == {"screens": ["Hall"]}


def test_a_screen_that_cannot_be_used_is_refused(board, github, portal):
    """Without a Portal, for a screen that is not on, and for a name that two screens have, Banjo says what
    is wrong, and shows nothing. A Portal that is not shared with the user does not count, and neither
    does another MCP server that does not answer.

    By hand: ask for a screen with a name that there is not."""
    board.make()
    add_mcp(board, "broken", f"http://127.0.0.1:{free_port()}/mcp")
    assert "Office (" in board.step("show_on_portal", screen="Kitchen")["error"]
    assert "No screen Button" in board.step("show_on_portal", screen="Button")["error"]
    portal.named("Hall")["name"] = "Office"
    assert "Use an id" in board.step("show_on_portal", screen="Office")["error"]
    assert board.step("show_on_portal", screen="b" * 24)["shown_on"] == "Office"
    module = board.owui.tool("banjo").module
    elsewhere = module.Dashboard(server="other")
    board.owui.run(module.keep_dashboard(board.ada.id, elsewhere))
    assert "another Portal" in board.step("show_on_portal", screen="b" * 24)["error"]
    portal.screens = {}
    assert "No screen is on" in board.step("show_on_portal")["next"]
    board.owui.config["tool_server.connections"] = []
    add_mcp(board, "private", portal.url, grants=[])
    bob = board.owui.add_user("Bob")  # Open-WebUI gives an admin all servers
    with pytest.raises(module.BoardError, match="No Portal"):
        board.owui.run(module.find_screens(bob))
    board.owui.config["tool_server.connections"] = []
    assert "No Portal" in board.step("show_on_portal")["error"]
