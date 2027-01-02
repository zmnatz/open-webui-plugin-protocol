"""Making a board: what the setup refuses, the sign-in, the search for repositories, the folder, and what the
plugin installs."""

import asyncio
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

import pytest
from banjo_bench import KEY, PLUGIN, WHILE_WE_RUN


def test_what_the_tests_start_ends_with_them(tmp_path):
    """A test run that is killed leaves no server behind.

    By hand: kill a run of these tests with `kill -9`, and look for `open-terminal` in `ps`."""
    script = f"""
import os, signal, subprocess, time
subprocess.Popen({[*WHILE_WE_RUN, "sh", "-c", "echo $$ > pid; exec sleep 60"]!r}, stdin=subprocess.PIPE)
while not (os.path.exists("pid") and open("pid").read().strip()): time.sleep(0.01)
os.kill(os.getpid(), signal.SIGKILL)
"""
    subprocess.run([sys.executable, "-c", script], cwd=tmp_path, timeout=30)
    pid = int((tmp_path / "pid").read_text())
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        time.sleep(0.02)
    os.kill(pid, 9)
    pytest.fail("the command still runs")


def test_the_folder_has_the_label_columns_and_the_machine(board, github):
    """The board's folder has one status for each label, and is on the checkout's machine.

    By hand: open the folder's settings."""
    from open_webui.models.folders import Folders

    folder = board.owui.run(Folders.get_folder_by_id(board.make()))
    assert [s["id"] for s in folder.meta["statuses"]] == [
        "needs-triage",
        "needs-info",
        "blocked",
        "ready-for-agent",
        "ready-for-human",
        "in-progress",
        "in-review",
        "done",
        "wontfix",
    ]
    assert folder.user_id == board.ada.id
    data = dict(folder.data)
    assert "<banjo>" in data.pop("system_prompt")
    assert data == {"machine_id": "box", "working_directory": str(board.checkout)}


def test_a_folder_that_is_there_becomes_the_board(board, github):
    """Its chats, tasks and settings stay. Its columns become the labels, and what was in a column
    that is gone goes to the closest one.

    By hand: ask to make a board in a folder that you use already."""
    from open_webui.models.chats import ChatForm, Chats
    from open_webui.models.folders import FolderForm, Folders
    from open_webui.models.tasks import TaskForm, Tasks

    mine = [
        {"id": "later", "name": "Later", "glyph": "backlog"},
        {"id": "doing", "name": "Doing", "glyph": "in_progress"},
        {"id": "shipped", "name": "Shipped", "glyph": "done"},
    ]
    run, ada = board.owui.run, board.ada.id
    form = FolderForm(
        name="Owls", data={"system_prompt": "Hoot.", "files": []}, meta={"statuses": mine}
    )
    folder = run(Folders.insert_new_folder(ada, form))
    for status in ("later", "doing", "shipped"):
        task = TaskForm(folder_id=folder.id, title=status, status=status)
        run(Tasks.insert_new_task(ada, task, mine))
    chat = run(Chats.insert_new_chat("c1", ada, ChatForm(folder_id=folder.id, chat={"title": "x"})))
    run(Chats.update_chat_folder_status_by_id(chat.id, folder.id, ada, "doing"))
    github.add(1, "Work", "needs-info")

    assert "no folder Bats" in board.create(folder="Bats")["error"]
    assert "Owls" in board.create(folder="Bats")["error"]
    made = board.create(folder="owls")
    assert made["folder"] == f"/folders/{folder.id}", made
    after = run(Folders.get_folder_by_id(folder.id))
    assert after.name == "Owls" and after.data["system_prompt"].startswith("Hoot.\n\n<banjo>")
    assert after.data["working_directory"] == str(board.checkout)
    assert [s["id"] for s in after.meta["statuses"]][:2] == ["needs-triage", "needs-info"]
    tasks = run(all_tasks(folder.id))
    assert {t.title: t.status for t in tasks} == {
        "later": "needs-triage",
        "doing": "in-progress",
        "shipped": "done",
        "#1 Work": "needs-info",
    }
    assert run(Chats.get_chat_by_id(chat.id)).meta["folder_status"] == "in-progress"
    assert board.step("sync_board")["columns"] == {"needs-info": 1}

    second = board.create(repo="ada/bats", folder=folder.id)
    assert "is the board of ada/owls already" in second["error"]


def test_a_boards_folder_starts_in_the_checkout(board):
    """A folder without a directory, or with one that only holds the checkout, gets the checkout, when
    it becomes a board and at each sync. A directory or a machine that says more stays.

    By hand: give the board's folder a machine and no directory, and sync. New chats in it start in the
    checkout."""
    from open_webui.models.folders import FolderForm, Folders, FolderUpdateForm

    checkout = str(board.checkout)
    wanted = {"machine_id": "box", "working_directory": checkout}
    nowhere = {"machine_id": "box", "working_directory": None}  # the machine's default folder

    def chosen():
        return board.owui.run(Folders.get_folder_by_id(folder.id)).data

    form = FolderForm(name="Owls", data=nowhere)
    folder = board.owui.run(Folders.insert_new_folder(board.ada.id, form))
    assert "error" not in board.create(folder="owls")
    assert chosen() | wanted == chosen()

    form = FolderUpdateForm(data=nowhere)
    board.owui.run(Folders.update_folder_by_id_and_user_id(folder.id, board.ada.id, form))
    board.step("sync_board")
    assert chosen() | wanted == chosen()

    module = board.owui.tool("banjo").module
    [made] = board.owui.run(module.load_boards(board.ada.id))
    for machine, directory, change in (
        ("box", str(board.checkout.parent), wanted),
        ("box", checkout, {}),
        ("box", f"{checkout}/docs", {}),
        ("box", "/srv/other", {}),
        ("laptop", None, {}),
    ):
        data = {"machine_id": machine, "working_directory": directory}
        assert module.in_checkout(made, data) == change, data


async def all_tasks(folder_id):
    from open_webui.internal.db import get_async_db_context
    from open_webui.models.tasks import Task, TaskModel
    from sqlalchemy import select

    async with get_async_db_context() as db:
        rows = (await db.scalars(select(Task).where(Task.folder_id == folder_id))).all()
        return [TaskModel.model_validate(row) for row in rows]


def test_without_a_sign_in_no_board_is_made(board, github):
    """The board uses `gh` as the machine has it. Signed out, there is no board and no folder.

    By hand: run `gh auth logout` on the machine, and make a board."""
    from open_webui.models.folders import Folders

    github.sign_out()
    assert "not signed in" in (error := board.create()["error"]) and "Git accounts" in error
    assert board.owui.run(Folders.get_folders_by_user_id(board.ada.id)) == []


def test_the_sign_in_is_the_one_of_git_accounts(board, github, terminal):
    """What Open-WebUI shows under Git accounts is what the board uses, so a sign-in there is enough.
    The test only reads it: a real sign-in would go to the keychain of whoever runs the tests.

    By hand: sign out and in under Git accounts, and ask for a repository each time."""

    def account():
        url = f"{terminal}/git/account?host=github.com"
        request = urllib.request.Request(url, headers={"Authorization": f"Bearer {KEY}"})
        with urllib.request.urlopen(request, timeout=60) as answer:
            return json.load(answer)["account"]

    assert account() == github.login
    board.make()
    assert "error" not in board.find(query="owls")
    github.sign_out()
    assert account() is None
    assert "Git accounts" in board.find(query="owls")["error"]


def test_a_sign_in_that_is_gone_starts_no_agent(board, github):
    """`gh` was signed out later. Nothing starts, and the board says why.

    By hand: run `gh auth logout` on the machine of a board, and sync."""
    github.add(8, "Work", "ready-for-agent")
    board.make()
    github.sign_out()
    board.sync(work=True)
    assert board.cards()[8].status == "ready-for-agent"
    assert not (board.checkout.parent / "owls-worktrees").exists()
    assert "not signed in" in board.status()[0]["stopped"]["8"]


def test_a_sign_in_that_may_only_read_starts_no_agent(board, github):
    """The label cannot change, so no agent starts, and the board says why, until it works again.

    By hand: sign in to `gh` with a token that can only read, and label an issue."""
    github.read_only = True
    github.add(8, "HANG", "ready-for-agent")
    board.make()
    board.sync(work=True)
    assert board.cards()[8].status == "ready-for-agent"
    assert not (board.checkout.parent / "owls-worktrees").exists()
    assert "403" in board.status()[0]["stopped"]["8"]
    github.read_only = False
    board.sync(work=True)
    assert board.cards()[8].status == "in-progress"
    assert board.status()[0]["stopped"] == {}


def test_a_deploy_of_new_code_reaches_the_schedule(board):
    """The schedule goes on with the new code, and not with the code it started with.

    By hand: change the function's code, save it, and look at what the next sync does."""
    loops = sys.modules["_plugin_jobs_banjo"].loops
    before = loops["sync"]
    api, row = board.owui.client(board.owui.admin), board.plugin.row
    form = {"id": row.id, "name": row.name, "meta": row.meta.model_dump()}
    form["content"] = row.content + "\n# a new version\n"
    api.post("/api/v1/functions/id/banjo/update", json=form).raise_for_status()
    board.owui.run(asyncio.sleep(0))
    assert before.cancelled()
    assert loops["sync"] is not before


def test_a_board_that_cannot_work_is_refused(board):
    """The tool says what is wrong, and makes no folder.

    By hand: give the tool another repository's directory."""
    from open_webui.models.folders import Folders

    for arguments, says in (
        ({"tracker": "tracker.sh"}, "absolute path"),
        ({"repo": "ada/bats"}, "not a checkout of ada/bats"),
        ({"repo": "owls"}, "owner/name"),
        ({"base": "--upload-pack=x"}, "not a branch"),
        ({"directory": "owls"}, "absolute path"),
        ({"agent_model": "mock-model"}, "coding agent"),
    ):
        assert says in board.create(**arguments)["error"], arguments
    assert board.owui.run(Folders.get_folders_by_user_id(board.ada.id)) == []


def test_repositories_can_be_searched(board, github):
    """The search finds the user's own repositories, says which have a board, and leaves out the
    archived ones.

    By hand: ask "Which of my repositories have no board?"."""
    github.repos = [
        {"full_name": "ada/Owls", "default_branch": "develop", "open_issues_count": 3},
        {"full_name": "ada/bats", "description": "Bats", "private": True},
        {"full_name": "ada/old", "archived": True},
    ]
    board.make()
    assert board.find(query="birds") == [
        {
            "repo": "ada/Owls",
            "description": "",
            "default_branch": "develop",
            "private": False,
            "open_issues": 3,
            "forge": "github",
            "host": "github.com",
            "has_board": True,
        },
        {
            "repo": "ada/bats",
            "description": "Bats",
            "default_branch": "",
            "private": True,
            "open_issues": 0,
            "forge": "github",
            "host": "github.com",
            "has_board": False,
        },
    ]
    board.find()
    board.find(query="org:owls", everywhere=True)
    assert github.searches == [
        ("birds user:ada fork:true", ""),
        ("user:ada fork:true", "updated"),
        ("org:owls", ""),
    ]
    github.sign_out()
    assert "No repository could be searched" in board.find(query="owls")["error"]


def test_the_setup_prompt_is_installed(board):
    """The function installs /banjo, its other prompts and the banjo skill, for admins only.

    By hand: type /banjo in a message box, as an admin and as a user, and open Workspace > Skills."""
    from open_webui.models.prompts import Prompts

    prompts = {p.command.lstrip("/"): p for p in board.owui.run(Prompts.get_prompts())}
    assert "find_repos" in prompts["banjo"].content
    # Open-WebUI can lose the line break after a variable, so text must follow it on its line.
    assert '}}" with the Banjo tool' in prompts["banjo"].content
    assert "map_architecture" in prompts["banjo-map"].content
    assert "create_issue" in prompts["banjo-plan"].content
    assert not prompts["banjo"].access_grants + prompts["banjo-map"].access_grants
    skill = board.owui.skills["banjo"]
    assert "map_architecture" in skill.content and not skill.access_grants


def test_everything_has_the_name_banjo(board):
    """The function installs its tool and its skills under the name Banjo. Nothing that the plugin ships
    uses the name that it had before. Only the changelog gives it, for people who change to Banjo.

    By hand: open Workspace > Tools and Workspace > Skills. There are the tool `banjo` and the skills
    `banjo` and `banjo-help`, and nothing with the old name."""
    assert set(board.owui.tools) == {"banjo"}
    assert board.owui.tools["banjo"].name == "Banjo"
    assert set(board.owui.skills) == {"banjo", "banjo-help"}
    shipped = [
        file
        for file in PLUGIN.rglob("*")
        if file.suffix in (".py", ".md", ".yaml") and "tests" not in file.parts
    ]
    old = re.compile(r"repo[ _-]?board", re.IGNORECASE)
    named = [f.name for f in shipped if f.name != "CHANGELOG.md" and old.search(f.read_text())]
    assert shipped and not named


def builtin(board, name, user=None, **arguments) -> dict:
    """The answer of one of Open-WebUI's own tools, as a model gets it."""
    from open_webui.tools import builtin as tools

    user = user or board.ada
    call = getattr(tools, name)(
        **arguments,
        __request__=board.owui.request(user),
        __user__=user.model_dump(),
        __metadata__={},
    )
    return json.loads(board.owui.run(call))


def test_banjo_answers_questions_about_itself(board):
    """The skill banjo-help says how Banjo does things, and /banjo-help asks it. A model reads the skill
    and its pages with Open-WebUI's own tools, and needs no board for it. For what the pages do not say,
    it reads the installed code of the tool. Only admins have any of this, as with the rest of Banjo.

    By hand: as an admin, type /banjo-help and ask why no agent starts on your issue. The answer names the
    label, the assignee and WORK_ISSUES. As a user who is not an admin, type /banjo-help: it is not there."""
    from open_webui.models.prompts import Prompts

    prompts = {p.command.lstrip("/"): p for p in board.owui.run(Prompts.get_prompts())}
    assert "`banjo-help`" in prompts["banjo-help"].content
    assert not prompts["banjo-help"].access_grants
    skill = builtin(board, "view_skill", id="banjo-help")
    # All of it, and not only the preview that Open-WebUI gives of a long one.
    assert "zmnatz/open-webui-plugin-protocol" in skill["content"] and not skill.get("next_offset")
    for page in re.findall(r"\]\((references/[\w-]+\.md)\)", skill["content"]):
        read = builtin(board, "read_skill_file", id="banjo-help", path=page)
        assert read.get("content"), read
    code = builtin(board, "manage_tool", method="view", id="banjo")["tool"]["content"]
    assert "# ---- shared/work.py ----" in code and "# ---- events/schedule.py ----" not in code
    bob = board.owui.add_user("Bob")
    assert "error" in builtin(board, "view_skill", user=bob, id="banjo-help")
    assert "error" in builtin(board, "manage_tool", user=bob, method="view", id="banjo")


def test_the_help_skill_knows_all_that_banjo_does(board):
    """The help is written by hand, so a new capability must not be forgotten there. The skill names each
    method of the tool, each valve with its default, each column, each prompt, each site with its
    sign-in, and each file of the code. It names no file or method that is gone.

    By hand: type /banjo-help, and ask what each valve does, what Banjo's tool can do, and how to sign in
    to GitLab."""
    pages = sorted((PLUGIN / "skills/banjo-help").rglob("*.md"))
    text = "\n".join(page.read_text() for page in pages)
    methods = {spec["name"] for spec in board.owui.tool("banjo").specs}
    table = text.split("## The tool's methods")[1].split("\n## ")[0]
    assert set(re.findall(r"^\| `(\w+)`", table, re.MULTILINE)) == methods
    owpps = re.compile("INSTALL_|SHARE_WITH_|ACCESS_GROUPS|TOOL_VALVES")  # in each plugin
    valves = {
        name: ("on" if value else "off") if isinstance(value, bool) else f"`{value}`"
        for name, value in board.plugin.instance.Valves().model_dump().items()
        if not owpps.match(name)
    }
    table = text.split("## The valves")[1].split("\n## ")[0]
    assert dict(re.findall(r"^\| `(\w+)` \| ([^|]+) \|", table, re.MULTILINE)) == valves
    table = text.split("## The columns")[1].split("\n## ")[0]
    columns = [column["id"] for column in board.plugin.module.COLUMNS]
    assert re.findall(r"^\| `([\w-]+)`", table, re.MULTILINE) == columns
    for prompt in (PLUGIN / "prompts").glob("*.md"):
        assert f"`/{prompt.stem}`" in text
    table = text.split("## The sites")[1].split("\n## ")[0]
    rows = dict(re.findall(r"^\| `(\w+)` \| (.+)$", table, re.MULTILINE))
    kinds = board.owui.tool("banjo").module.KINDS
    assert set(rows) == set(kinds)
    for key, kind in kinds.items():
        site = board.plugin.module.FORGES[key]
        commands = re.findall(r"`[^`]+`", kind.sign_in) or ["**Git accounts**"]
        for said in (site.title, f"`{site.cli}`", f"`{site.home}`", *commands):
            assert said in rows[key], f"{key}: {said}"
    code = [PLUGIN / "function.py", PLUGIN / "tool.py"]
    code += [*(PLUGIN / "events").glob("*.py"), *(PLUGIN / "shared").glob("*.py")]
    table = text.split("## Where the code is")[1].split("\n## ")[0]
    named = set(re.findall(r"`((?:events/|shared/)?\w+\.py)`", table))
    assert named == {str(path.relative_to(PLUGIN)) for path in code}


def test_without_tasks_no_board_is_made(board):
    """Open-WebUI's tasks are off by default. A board without them would be a folder with nothing in
    it, so the tool says what to turn on, and makes no folder.

    By hand: turn off Tasks in the admin settings, and ask for a board."""
    from open_webui.models.folders import Folders

    board.owui.config["tasks.enable"] = False
    assert "Tasks are off" in board.create()["error"]
    assert board.owui.run(Folders.get_folders_by_user_id(board.ada.id)) == []


def test_a_second_board_for_the_repository_is_refused(board):
    """Two boards would work the same issue twice.

    By hand: ask for the same board again."""
    board.make()
    assert "already have a board" in board.create()["error"]


def test_a_user_without_automations_cannot_make_a_board(board):
    """A board works while its owner is away, so it needs the permission that automations need.

    By hand: turn off Automations in the default permissions, and ask as a user."""
    permissions = dict(board.owui.config["user.permissions"])
    permissions["features"] = {**permissions["features"], "automations": False}
    board.owui.config["user.permissions"] = permissions
    bob = board.owui.add_user("Bob")
    anyone = [{"principal_type": "user", "principal_id": "*", "permission": "read"}]
    board.owui.client(board.owui.admin).post(
        "/api/v1/tools/id/banjo/access/update", json={"access_grants": anyone}
    ).raise_for_status()
    assert "permission" in board.create(user=bob)["error"]


def test_the_readme_says_what_each_test_file_is_for():
    """The README has a table of the test files, and a new file must not be missing there.

    By hand: compare the table in "What the tests are for" with the folder `tests/`."""
    table = (PLUGIN / "README.md").read_text().split("### What the tests are for")[1]
    named = re.findall(r"^\| `(test_\w+\.py)` \|", table.split("\n### ")[0], re.MULTILINE)
    assert sorted(named) == sorted(path.name for path in (PLUGIN / "tests").glob("test_*.py"))
