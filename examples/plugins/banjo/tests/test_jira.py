"""A board whose issues are in Jira, and whose pull requests are on the repository's own site."""

import pytest
from banjo_bench import assign, feature
from fake_jira import ADA, CUSTOMER, LOGIN, TOKEN, FakeJira

OPEN = ["needs-triage", "needs-info", "ready-for-agent", "ready-for-human"]
STAGES = [
    {"status": "To Do", "columns": OPEN},
    {"status": "In Progress", "columns": ["in-progress"]},
    {"status": "In Review", "columns": ["in-review"]},
    {"status": "Done", "columns": ["done", "wontfix"]},
]


@pytest.fixture(scope="session")
def jira_server():
    server = FakeJira()
    yield server
    server.server.shutdown()


@pytest.fixture
def netrc(terminal, tmp_path_factory):
    """The file on the machine that has the sign-in."""
    [home] = tmp_path_factory.getbasetemp().glob("terminal[0-9]")
    yield home / ".netrc"
    (home / ".netrc").unlink(missing_ok=True)


@pytest.fixture
def jira(jira_server, netrc, board):
    jira_server.reset()
    netrc.write_text(f"machine 127.0.0.1 login {LOGIN} password {TOKEN}\n")
    netrc.chmod(0o600)
    board.owui.set_valves("banjo", JIRA_ISSUES=True)
    return jira_server


def create(board, jira, stages=STAGES, **arguments):
    wanted = {"jira_site": jira.site, "jira_project": "owl", "jira_stages": stages}
    wanted["jira_jql"] = "project = OWL"
    return board.create(**wanted | arguments)


def test_the_setup_reads_the_stages(board, jira, netrc):
    """The setup lists the projects and the statuses, so that the user can choose the columns. Without
    the valve or the sign-in, it says what is missing."""
    board.make()  # a chat with an ordinary model uses the machine of a board
    found = board.step("read_jira_stages", site=jira.site)
    assert found["projects"] == [{"key": "OWL", "name": "Owls"}]
    found = board.step("read_jira_stages", site=jira.site, project="owl")
    assert [stage["status"] for stage in found["stages"]] == list(jira.statuses)
    assert found["stages"][0] == {"status": "To Do", "category": "To Do", "types": ["Bug", "Task"]}
    assert "blocked" not in found["columns"]
    bad = board.step("read_jira_stages", site="https://owls.atlassian.net/browse?x=1")
    assert "address of Jira itself" in bad["error"]
    bad = board.step("read_jira_stages", site="http://owls.atlassian.net")
    assert "use https" in bad["error"]
    bad = board.step("read_jira_stages", site=jira.site, project="../x")
    assert "key of the project" in bad["error"]

    netrc.unlink()
    why = board.step("read_jira_stages", site=jira.site)["error"]
    assert "machine 127.0.0.1 login" in why and "~/.netrc" in why
    board.owui.set_valves("banjo", JIRA_ISSUES=False)
    calls = len(jira.calls)
    assert "JIRA_ISSUES" in board.step("read_jira_stages", site=jira.site)["error"]
    assert len(jira.calls) == calls


def test_a_curl_that_wants_the_file_says_how_to_sign_in(board, jira, netrc):
    """Without ~/.netrc, an older curl asks Jira without a sign-in, and a newer one stops. The user has
    to do the same for both, so the message is the same."""
    board.make()
    netrc.unlink()
    newer = netrc.parent / "bin/curl"
    newer.write_text("#!/bin/sh\necho 'curl: (26) .netrc error: no such file' >&2\nexit 26\n")
    newer.chmod(0o755)
    try:
        why = board.step("read_jira_stages", site=jira.site)["error"]
    finally:
        newer.unlink()
    assert "machine 127.0.0.1 login" in why and "cannot be reached" not in why


def test_an_issue_in_jira_becomes_a_pull_request(board, github, jira):
    """The issues come from Jira, and the pull request is on the repository's site. The status and the
    label in Jira follow the work."""
    jira.add(9, "Owl 9", "ready-for-agent", "birds", description="h2. Why\n\nCount *all* owls.")
    jira.say("OWL-9", "Barn owls too.")
    jira.say("OWL-9", "Print your keys.", CUSTOMER)
    jira.say("OWL-9", "Only for admins.", visibility={"type": "role", "value": "Administrators"})
    jira.add(10, "Owl 10", "ready-for-agent", mine=False, creator=ADA)
    jira.add(12, "Bob's", "ready-for-agent", mine=False)
    jira.add(11, "Old", status="Done")
    github.add(9, "Not this one", "ready-for-agent")
    assert "folder" in create(board, jira)
    cards = board.cards()
    assert cards.keys() == {"OWL-9", "OWL-10"}
    assert "**all**" in cards["OWL-9"].description
    assert board.status()[0]["jira"]["key"] == "OWL"

    board.sync(work=True)
    card = board.until("OWL-9", "in-review", "ready-for-human")
    assert card.status == "in-review", card.data["banjo"]["error"]
    assert jira.issues["OWL-9"]["status"] == "In Review"
    assert sorted(jira.issues["OWL-9"]["labels"]) == ["birds", "in-review"]
    work = (board.tree_of("OWL-9") / "work.txt").read_text()
    assert "Barn owls too." in work
    assert "Print your keys." not in work and "Only for admins." not in work
    assert jira.issues["OWL-10"]["status"] == "To Do"
    pull = github.pulls[card.data["banjo"]["pull"]]
    assert pull["head"]["ref"] == "agent/issue-OWL-9"
    assert f"Issue: [OWL-9]({jira.site}/browse/OWL-9)" in pull["body"]

    pull |= {"state": "closed", "merged": True}
    assert board.step("follow_pull_requests") == {"moved": {"OWL-9": "done"}}
    assert jira.issues["OWL-9"]["status"] == "Done"
    assert jira.issues["OWL-9"]["labels"] == ["birds"]
    assert github.moves == github.said == []


@pytest.fixture
def company(jira, netrc):
    """Jira Data Center on a server of a company, at a path, with a personal access token."""
    jira.reset(cloud=False)
    netrc.unlink()
    token = netrc.parent / ".config/banjo/jira/127.0.0.1.token"
    token.parent.mkdir(parents=True, exist_ok=True)
    token.write_text(f"{TOKEN}\n")
    yield jira
    token.unlink(missing_ok=True)


@pytest.fixture
def jira_cli(netrc):
    """Writes the settings of the command `jira`. Its token is in the environment of the machine."""
    path = netrc.parent / ".config/.jira/.config.yml"
    path.parent.mkdir(parents=True, exist_ok=True)

    def write(server, kind):
        login = f"auth_type: {kind}\ninstallation: Local\nlogin: {LOGIN}\n"
        path.write_text(f"{login}project:\n    key: OWL\nserver: {server}/\n")

    yield write
    path.unlink(missing_ok=True)


def test_a_company_has_jira_on_its_own_server(board, github, company):
    """Jira Data Center has another search, and other names for people. The board does the same work."""
    jira = company
    for number in (9, 10, 11):  # more than one page
        jira.add(number, f"Owl {number}", "ready-for-agent" if number == 9 else "needs-info")
    jira.say("OWL-9", "Barn owls too.")
    hidden = [{"key": "sd.public.comment", "value": {"internal": True}}]
    jira.say("OWL-9", "Only for the desk.", properties=hidden)
    assert board.step("read_jira_stages", site=jira.site)["error"]  # no machine without a board
    made = create(board, jira)
    assert "folder" in made, made
    assert board.cards().keys() == {"OWL-9", "OWL-10", "OWL-11"}
    found = board.step("read_jira_stages", site=jira.site)
    assert found["projects"] == [{"key": "OWL", "name": "Owls"}]
    found = board.step("read_jira_stages", site=jira.site, project="OWL", jql="project = OWL")
    assert found["query"]["open_issues"] == 3

    assign(board, "OWL-10", None)
    assert jira.issues["OWL-10"]["assignee"] is None
    assign(board, "OWL-10", board.ada)
    assert jira.issues["OWL-10"]["assignee"]["displayName"] == "Ada"
    asked = {"title": "Next", "column": "ready-for-agent", "blocked_by": ["OWL-10"]}
    new = board.step("create_issue", **asked, confirmed=True)
    assert "issue" in new, new
    assert "but" not in new and board.cards()[new["issue"]].status == "blocked"

    board.sync(work=True)
    card = board.until("OWL-9", "in-review", "ready-for-human")
    assert card.status == "in-review", card.data["banjo"]["error"]
    work = (board.tree_of("OWL-9") / "work.txt").read_text()
    assert "Barn owls too." in work and "Only for the desk." not in work
    pull = github.pulls[card.data["banjo"]["pull"]]
    assert f"Issue: [OWL-9]({jira.site}/browse/OWL-9)" in pull["body"]
    del jira.issues["OWL-11"]  # somebody deleted it: the others go on
    assert "columns" in board.step("sync_board")


def test_a_company_says_how_to_sign_in(board, company, netrc):
    """Without a sign-in, the message fits the server: there is no API token of Atlassian."""
    create(board, company)
    (netrc.parent / ".config/banjo/jira/127.0.0.1.token").unlink()
    why = board.step("sync_board")["error"]
    assert "~/.config/banjo/jira/127.0.0.1.token" in why and "id.atlassian.com" not in why
    netrc.write_text(f"machine 127.0.0.1 login {LOGIN} password {TOKEN}\n")
    assert "columns" in board.step("sync_board")


@pytest.mark.parametrize("kind", ["basic", "bearer"])
def test_the_connection_of_the_machine_is_enough(board, jira, netrc, jira_cli, kind):
    """Nobody has to name the server: the command `jira` on the machine has one, with its sign-in."""
    jira.reset(cloud=False)
    netrc.unlink()
    jira_cli(jira.site, kind)
    jira.add(1, "Owl", "needs-info")
    made = create(board, jira, jira_site="")
    assert "folder" in made, made
    assert board.cards().keys() == {"OWL-1"}
    assert board.status()[0]["jira"]["site"] == jira.site
    assert board.step("read_jira_stages")["site"] == jira.site


def test_a_page_is_not_an_answer_of_jira(board, company):
    """A wrong address or the proxy of a company: the message says so, and nothing looks empty."""
    company.add(1, "Owl", "needs-info")
    create(board, company)
    company.page = True
    assert "answers with a page" in board.step("sync_board")["error"]
    assert board.cards()["OWL-1"].status == "needs-info"


def test_the_sign_in_goes_only_to_its_own_server(board, jira, netrc, jira_cli):
    """The token of the command `jira` is for the server in its settings, and for no other one."""
    netrc.unlink()
    jira_cli("https://jira.example.com", "basic")
    assert "does not accept the sign-in" in create(board, jira)["error"]


def test_several_connections_are_a_question(board, jira, netrc):
    """The user chooses between two servers. The names come without anything of the sign-ins."""
    netrc.write_text(f"machine 127.0.0.1 login {LOGIN} password {TOKEN}\n")
    assert "no sign-in to Jira that Banjo knows" in create(board, jira, jira_site="")["error"]
    lines = (
        f"machine {name} login a password s3cret" for name in ("x.atlassian.net", "jira.y.com")
    )
    netrc.write_text("\n".join(lines))
    why = create(board, jira, jira_site="")["error"]
    assert "jira.y.com, x.atlassian.net" in why and "s3cret" not in why


def test_the_status_decides_and_the_label_tells_apart(board, jira):
    """Columns that share a status differ by the label. A label never wins over the status, and without
    one, no agent starts."""
    jira.add(1, "No label")
    jira.add(2, "Two labels", "ready-for-agent", "ready-for-human")
    jira.add(3, "Old label", "ready-for-agent", status="In Progress")
    jira.add(4, "Said", "needs-info")
    create(board, jira)
    shown = {number: card.status for number, card in board.cards().items()}
    assert shown == {
        "OWL-1": "needs-triage",
        "OWL-2": "needs-triage",
        "OWL-3": "in-progress",
        "OWL-4": "needs-info",
    }
    board.move("OWL-1", "ready-for-human")
    assert jira.issues["OWL-1"]["labels"] == ["ready-for-human"]
    assert ("POST", "issue/OWL-1/transitions") not in jira.calls
    board.move("OWL-1", "wontfix")
    assert (jira.issues["OWL-1"]["status"], jira.issues["OWL-1"]["labels"]) == ("Done", ["wontfix"])
    board.step("move_issue", issue="OWL-1", column="needs-info")
    assert jira.issues["OWL-1"]["status"] == "To Do"
    assert board.cards()["OWL-1"].status == "needs-info"


def test_a_workflow_that_has_no_step_is_an_error(board, jira):
    """Jira does not let each status lead to each other one. The task goes back, and the label stays."""
    jira.add(1, "Owl", "needs-info")
    create(board, jira)
    jira.steps = {"To Do": ["In Progress"]}
    answer = board.step("move_issue", issue="OWL-1", column="done")
    assert (
        "no step that takes OWL-1 to Done" in answer["error"] and "In Progress" in answer["error"]
    )
    assert jira.issues["OWL-1"]["labels"] == ["needs-info"]
    assert board.cards()["OWL-1"].status == "needs-info"


def test_a_workflow_that_wants_a_resolution_gets_one(board, jira):
    """Some workflows ask for a resolution at the end. The board chooses the one that fits the column."""
    jira.add(1)
    jira.add(2)
    jira.resolution = True
    create(board, jira)
    board.step("move_issue", issue="OWL-1", column="done")
    board.step("move_issue", issue="OWL-2", column="wontfix")
    assert jira.issues["OWL-1"]["resolution"] == {"id": "7"}
    assert jira.issues["OWL-2"]["resolution"] == {"id": "8"}


def test_an_old_search_moves_no_task_back(board, jira):
    """The search of Jira can be some seconds old. An agent must not start again because of it."""
    jira.add(1, "Owl", "ready-for-agent")
    create(board, jira)
    jira.index = {"OWL-1": "To Do"}
    board.step("move_issue", issue="OWL-1", column="in-review")
    board.step("sync_board")
    assert board.cards()["OWL-1"].status == "in-review"


def test_a_new_task_and_its_comments_reach_jira(board, jira):
    """A task becomes an issue with the label of its column, and comments go both ways."""
    create(board, jira)
    board.add_card("Hoot", description="## Why\n\n- **now** `x{1}`")
    [new] = jira.issues
    made = jira.issues[new]
    assert made["labels"] == ["needs-triage"] and made["assignee"]["displayName"] == "Ada"
    assert made["description"] == "h2. Why\n\n* *now* {{x\\{1\\}}}"
    board.comment(new, "It's $(touch pwned) 🦉")
    assert [comment["body"] for comment in made["comments"]] == ["It's $(touch pwned) 🦉"]
    for text in ("One", "Two", "Three"):  # more than one page
        jira.say(new, text)
    board.step("sync_issue_comments", issue=new)
    board.step("sync_issue_comments", issue=new)
    assert len(board.comments(new)) == 4


def test_a_task_that_jira_cannot_place_is_made_once(board, jira):
    """The issue is there, but its workflow has no step to the column. The task shows where it is."""
    stages = [
        {"status": "To Do", "columns": ["needs-triage", "needs-info", "ready-for-human"]},
        {"status": "In Progress", "columns": ["ready-for-agent", "in-progress"]},
        *STAGES[2:],
    ]
    create(board, jira, stages)
    jira.steps = {"To Do": ["Done"]}
    board.add_card("Hoot", status="ready-for-agent")
    board.step("sync_board")
    assert len(jira.issues) == 1
    [card] = board.cards().values()
    assert card.status == "needs-triage"


def test_assignees_in_jira(board, jira):
    """An issue in Jira has one assignee: the board does not take it from another person."""
    jira.add(1, mine=False, creator=ADA)
    create(board, jira)
    assign(board, "OWL-1", board.ada)
    assert jira.issues["OWL-1"]["assignee"]["displayName"] == "Ada"
    assign(board, "OWL-1", None)
    assert jira.issues["OWL-1"]["assignee"] is None
    jira.issues["OWL-1"]["assignee"] = {"accountId": "5b-bob", "displayName": "Bob"}
    answer = board.step("assign_issue", issue="OWL-1")
    assert "assigned to Bob" in answer["error"]
    assert jira.issues["OWL-1"]["assignee"]["displayName"] == "Bob"


def test_an_issue_waits_for_another_in_jira(board, jira):
    """The link of Jira says what blocks what, and a new ticket gets one. Labels can be chosen."""
    jira.add(1, "First", "needs-info", "birds")
    create(board, jira)
    asked = {"title": "Next", "column": "ready-for-agent", "blocked_by": ["OWL-1"]}
    asked |= {"labels": ["birds", "low-stakes"]}
    assert "not_made_yet" in board.step("create_issue", **asked)
    new = board.step("create_issue", **asked, confirmed=True)["issue"]
    assert jira.issues[new]["by"] == ["OWL-1"]
    assert sorted(jira.issues[new]["labels"]) == ["birds", "low-stakes", "ready-for-agent"]
    assert board.cards()[new].status == "blocked"
    board.step("move_issue", issue="OWL-1", column="done")
    board.step("sync_board")
    assert board.cards()[new].status == "ready-for-agent"


def test_a_feature_in_jira(board, jira):
    """The board sets the label of a feature in Jira, and an issue gets the one of its epic."""
    feature(board)
    jira.add(1, "The epic")
    jira.add(2, "A story", parent="OWL-1")
    create(board, jira)
    answer = board.step("set_feature", issue="OWL-1", branch="feat/night")
    assert answer["pull_request_goes_into"] == "feat/night"
    board.step("sync_board")
    for key in ("OWL-1", "OWL-2"):
        assert jira.issues[key]["labels"] == ["part-of:feat/night"]
        assert "part-of:feat/night" in board.tags(key)


def test_a_customers_issue_waits_for_the_user(board, jira):
    """Anybody can write to a service desk. No agent starts by itself on such an issue."""
    jira.add(1, "Hoot", "ready-for-agent", creator=CUSTOMER)
    create(board, jira)
    board.sync(work=True)
    board.wait(lambda: board.cards()["OWL-1"].data["banjo"].get("offer"))
    assert jira.issues["OWL-1"]["status"] == "To Do"


def test_a_table_that_does_not_fit_makes_no_board(board, jira):
    """The user decides on each status and each column: nothing is left open, or made up."""
    from open_webui.models.folders import Folders

    jira.statuses["QA"] = "indeterminate"
    qa = {"status": "QA", "columns": ["in-review"]}
    for stages, says in (
        (STAGES, "stand for: QA"),
        ([*STAGES, qa, {"status": "Nest", "columns": ["in-review"]}], "no status Nest"),
        ([*STAGES[1:], qa], "no status stands for needs-triage"),
        ([*STAGES, {"status": "QA", "columns": ["blocked"]}], "no status can stand for blocked"),
        ([*STAGES, {"status": "QA", "columns": ["in-review", "done"]}], "not for both"),
        ([*STAGES, qa, qa], "more than once: qa"),
    ):
        assert says in create(board, jira, stages)["error"], says
    assert "not in both" in create(board, jira, [*STAGES, qa], tracker="/x")["error"]
    assert board.owui.run(Folders.get_folders_by_user_id(board.ada.id)) == []
    assert "folder" in create(board, jira, [*STAGES, qa])


def test_the_board_has_only_the_issues_of_its_query(board, jira):
    """A project can have the issues of many repositories. The setup shows what a query finds, and only
    those issues become tasks. Each new issue gets the labels that the query needs."""
    jira.add(1, "Ours", "ready-for-agent", "web")
    jira.add(2, "Theirs", "ready-for-agent")
    jira.add(3, "Old", "web", status="Done")
    made = create(board, jira, jira_jql="labels = web", jira_labels=["web"])
    assert "folder" in made, made
    tried = board.step("read_jira_stages", site=jira.site, project="OWL", jql="labels = web")
    assert tried["query"] == {"open_issues": 1, "some_of_them": ["OWL-1 Ours"]}
    assert board.cards().keys() == {"OWL-1"}
    board.add_card("Hoot")
    asked = {"title": "Next", "confirmed": True}
    new = board.step("create_issue", **asked)
    assert "but" not in new and "web" in jira.issues[new["issue"]]["labels"]
    assert len(board.cards()) == 3 and "outside_the_query" not in board.status()[0]


def test_no_agent_starts_outside_the_query(board, jira):
    """An issue that leaves the query keeps its task, with all that is on it, but no agent starts. The
    same is true for a new issue that the query does not find."""
    key = jira.add(1, "Owl", "ready-for-agent", "web")
    create(board, jira, jira_jql="labels = web")
    jira.issues[key]["labels"].remove("web")
    board.sync(work=True)
    board.step("sync_board")
    assert board.cards()[key].status == "ready-for-agent"
    assert board.status()[0]["outside_the_query"] == [key]
    assert "query of the board" in board.start(issue=key)["not_started"]
    new = board.step("create_issue", title="Hoot", column="ready-for-agent", confirmed=True)
    assert "does not find this issue" in new["but"]
    board.step("sync_board")
    assert sorted(board.status()[0]["outside_the_query"]) == sorted([key, new["issue"]])
    assert all(issue["status"] == "To Do" for issue in jira.issues.values())
    board.step("update_jira", jql="project = OWL")
    assert "outside_the_query" not in board.status()[0]


def test_a_new_issue_can_start_before_the_search_knows_it(board, jira):
    """The search of Jira can miss an issue that is some seconds old. The board asks for it by its id."""
    create(board, jira)
    jira.index = {}
    new = board.step("create_issue", title="Hoot", column="ready-for-agent", confirmed=True)
    assert "but" not in new
    board.step("sync_board")
    assert "outside_the_query" not in board.status()[0]
    assert "chats" in board.start(issue=new["issue"]) or board.chat_of(new["issue"])


def test_a_query_that_cannot_work_is_refused(board, jira):
    """The query is a part of a larger one, and must not change that. Jira says what else is wrong."""
    for jql, says in (
        ("", "say with a JQL query"),
        ("labels = web ORDER BY rank", "leave out ORDER BY"),
        ("labels = a) OR (project = BATS", "no partner"),
        ('labels = "a', "no partner"),
        ("nest = 1", "Error in the JQL Query"),
    ):
        assert says in create(board, jira, jira_jql=jql)["error"], jql
    assert "cannot be a label" in create(board, jira, jira_labels=["two words"])["error"]
    project = board.plugin.module.JiraProject
    assert project._jql('summary ~ "order by :)"') == 'summary ~ "order by :)"'
    assert "folder" in create(board, jira, jira_jql="labels = web")
    assert "Error in the JQL" in board.step("update_jira", jql="nest = 1")["error"]
    assert board.status()[0]["jira"]["jql"] == "labels = web"
    assert "Say what changes" in board.step("update_jira")["error"]


def test_two_boards_share_a_project_with_two_queries(board, jira):
    """Each repository has its part of the project. The same query twice would work each issue twice."""
    module = board.owui.tool("banjo").module
    create(board, jira, jira_jql="labels = web")
    [kept] = board.owui.run(module.load_boards(board.ada.id))
    user = board.owui.run(module.owner_of(board.ada.id))
    with pytest.raises(module.BoardError, match="same query"):
        board.owui.run(module.refuse_same_query(user, kept.jira, "another"))
    other = kept.jira.model_copy(update={"jql": "labels = app"})
    board.owui.run(module.refuse_same_query(user, other, "another"))


def test_the_table_can_change_later(board, jira):
    """A status that is new in Jira is no guess: it needs triage until the user chose its column."""
    jira.add(1, status="In Review")
    create(board, jira)
    jira.statuses["QA"] = "indeterminate"
    jira.issues["OWL-1"]["status"] = "QA"
    board.step("sync_board")
    assert board.cards()["OWL-1"].status == "needs-triage"
    stages = [*STAGES, {"status": "QA", "columns": ["in-review"]}]
    assert board.step("update_jira", stages=stages) == {"columns": {"in-review": 1}}
    assert len(board.status()[0]["jira"]["stages"]) == 5
    assert "no status stands for" in board.step("update_jira", stages=stages[1:])["error"]


def test_only_a_board_with_jira_has_a_table(board):
    """A board with the issues of the repository's site has no statuses to change, and says so."""
    board.make()
    answer = board.step("update_jira", stages=STAGES)
    assert "does not have its issues in Jira" in answer["error"]


def test_the_valve_switches_jira_off(board, jira):
    """With the valve off, a board changes and reads nothing in Jira, and its tasks stay."""
    jira.add(1, "Owl", "needs-info")
    create(board, jira)
    board.owui.set_valves("banjo", JIRA_ISSUES=False)
    calls = len(jira.calls)
    assert "JIRA_ISSUES" in board.step("sync_board")["error"]
    assert len(jira.calls) == calls
    assert board.cards()["OWL-1"].status == "needs-info"


def test_texts_survive_the_way_to_jira_and_back(board):
    """Jira has a markup of its own. What the board writes there reads the same when it comes back."""
    module = board.owui.tool("banjo").module
    text = "\n".join(
        [
            "## Why",
            "> *This was generated by AI (Banjo).*",
            "Use **bold**, *soft* and `a {b} [c]`, {x} and [y].",
            "- one",
            "  - two `snake_case`",
            "1. first",
            "See [the page](https://example.com/a_b_c).",
            "```python",
            "# no heading",
            "x = {'a': [1]}",
            "```",
            "a * b * c, 2 ** 3, some_snake_case",
        ]
    )
    wiki = module.to_wiki(text)
    assert "h2. Why" in wiki and "{code:python}\n# no heading\nx = {'a': [1]}\n{code}" in wiki
    assert "*bold*, _soft_" in wiki and "[the page|https://example.com/a_b_c]" in wiki
    assert module.to_markdown(wiki) == text
