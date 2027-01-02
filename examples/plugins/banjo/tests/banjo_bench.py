"""What the tests of Banjo share. They run on the test harness, with a real Open Terminal (which `uvx`
runs), real git repositories and the real GitHub CLI, which talks to a stand-in for GitHub
(fake_github.py). A scripted agent stands in for Claude Code."""

import asyncio
import hashlib
import hmac
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from uuid import uuid4

import pytest
from fake_github import (
    FakeGitHub,
    Server,
    configure_gh,
    gh_script,
    installed_gh,
)
from fake_portal import FakePortal

OPEN_TERMINAL = "open-terminal==0.19.4"

PLUGIN = Path(__file__).parent.parent

REPO = "ada/owls"

KEY = "terminal-key"

# An agent that speaks ACP. What it does with an issue is in the issue's title.
AGENT = r"""
import json, os, subprocess, sys, time
cwd = "."
def send(m): print(json.dumps({"jsonrpc": "2.0", **m}), flush=True)
def git(*a): subprocess.run(["git", "-C", cwd, "-c", "user.name=Agent", "-c", "user.email=a@example.com", *a], check=True, capture_output=True)
def ask(method, params):  # and wait for the answer, as an agent does
    send({"id": method, "method": method, "params": {"sessionId": "s1", **params}})
    while True:
        answer = json.loads(sys.stdin.readline())
        if answer.get("id") == method and "method" not in answer: return json.dumps(answer.get("result"))
MODELS = {"availableModels": [{"modelId": "scripted", "name": "Scripted"}], "currentModelId": "scripted"}
for line in sys.stdin:
    m = json.loads(line)
    if "id" not in m or "method" not in m: continue
    method, params, result = m["method"], m.get("params") or {}, {}
    if method == "initialize": result = {"protocolVersion": 1, "agentCapabilities": {}}
    elif method == "session/new":
        cwd = params["cwd"]; result = {"sessionId": "s1", "models": MODELS}
    elif method == "session/prompt":
        text = "".join(p.get("text", "") for p in params["prompt"])
        if "ASKS" in text: text += ask("elicitation/create", {"mode": "form", "message": "Before I start:", "requestedSchema": {"required": ["owl"], "properties": {"owl": {"type": "string", "description": "Which owls?", "enum": ["barn", "snowy"]}}}})
        if "PERMIT" in text: text += ask("session/request_permission", {"toolCall": {"toolCallId": "t1", "title": "Run make"}, "options": [{"optionId": "yes", "kind": "allow_once", "name": "Yes"}, {"optionId": "no", "kind": "reject_once", "name": "No"}]})
        resolve = "Your commits conflict with" in text
        if ("LIMITED" in text or "Your usage limit stopped you" in text) and not os.path.exists(cwd + "/../../window"):
            # Its account has no usage left, until Setup.open_window(). Some agents fail, and some say it.
            with open(cwd + "/../../limited", "a") as log: log.write(text.replace("\n", " ") + "\n")
            limit = open(cwd + "/../../limit").read()
            if "TOLD" in text:
                send({"method": "session/update", "params": {"sessionId": "s1", "update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "I read the code.\n\n" + limit}}}})
                send({"id": m["id"], "result": {"stopReason": "end_turn"}})
            else: send({"id": m["id"], "error": {"code": -32603, "message": limit}})
            continue
        if "HANG" in text and not resolve: time.sleep(600)
        for _ in range(3000 if "SLOW" in text else 0):  # until Setup.go_on(), a minute at most
            if os.path.exists(cwd + "/../../go-on"): break
            time.sleep(0.02)
        if resolve:
            if not any(word in open(cwd + "/work.txt").read() for word in ("STUBBORN", "UNSURE")):
                git("fetch", "origin"); git("rebase", "-X", "theirs", *text.split("and `git rebase ")[1].split("`")[0].split())
        elif "NOTHING" not in text:
            open(cwd + "/work.txt", "w").write(text)
            if "DIRTY" not in text: git("add", "."); git("commit", "-m", "feat: the work")
        said = "Worked in " + cwd
        if "QUESTION" in text: said += '\n\n<details type="question">\n<summary>A question for you</summary>\n\nWhich owls?\n\n- barn owls (I recommend these)\n- snowy owls\n\n</details>\n'
        if "CLEAR" in text: said += '\n\n<details type="ready">\n<summary>Ready for an agent</summary>\n\nIt teaches the owls.\n\n</details>\n'
        hands = "HANDS" in text and ("FOREVER" in text or "**Chat 3 for" not in text)
        if "HUGE" in text: said += '\n\n<details type="too_large">\n<summary>Too large for one issue</summary>\n\nSplit it: barn owls first, then snowy owls.\n\n</details>\n'
        if resolve and "UNSURE" in open(cwd + "/work.txt").read(): said += "\n\nWhich side do you want?"
        elif hands: said += '\n\n<details type="handoff">\n<summary>Handoff: teach the snowy owls</summary>\n\nThe barn owls hoot.\n\n</details>\n'
        elif "DESCRIBED" in text or resolve: said += '\n\n<details type="pull_request">\n<summary>Pull request: feat: say "hoot"</summary>\n\n## Summary\n\nOwls <b>hoot</b>.\n\n<details>\n<summary>Log</summary>\n\nhoot\n\n</details>\n\n```sh\nmake test\n```\n' + ("\nFixes #12\n" if "FIXES" in text else "") + "\n</details>\n"
        if "ARCHITECT" in text:
            new = {"parts": [{"id": "work", "name": "Work log", "paths": ["work.txt"]}], "connections": [{"from": "nest", "to": "work", "label": "writes"}]}
            if "WRONG" in text: new["parts"][0]["paths"] = ["nowhere/"]
            said += '\n\n<details type="architecture">\n<summary>Changes to the architecture diagram</summary>\n\n```json\n' + json.dumps(new) + "\n```\n\n</details>\n"
        send({"method": "session/update", "params": {"sessionId": "s1", "update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": said}}}})
        result = {"stopReason": "end_turn"}
    send({"id": m["id"], "result": result})
"""

# `docker`, as far as the board uses it: objects carry labels, and only labelled ones go.
DOCKER = r"""#!{python}
import json, sys, urllib.request
data = json.dumps({{"arguments": sys.argv[1:]}}).encode()
answer = json.load(urllib.request.build_opener(urllib.request.ProxyHandler({{}})).open("{url}", data))
print(answer["output"])
sys.exit(answer["code"])
"""


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_for(url: str, headers: dict | None = None):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.monotonic() + 60
    while True:
        try:
            return opener.open(
                urllib.request.Request(url, headers=headers or {}), timeout=2
            ).close()
        except urllib.error.HTTPError:
            return None  # it answers
        except OSError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.05)


class GitHub(FakeGitHub):
    """The stand-in, with the shorthands of these tests. Its `gh` is signed in, until `sign_out`."""

    def __init__(self, home: Path):
        self.home, self.gh = home, installed_gh()
        super().__init__(REPO)
        server = Server(self, home / "socket")
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.close = server.shutdown

    def reset(self):
        super().reset()
        self.labels = {"bug": "Something is broken", "Owls": None, "needs-triage": "Look at it"}
        self.first_pull = 100
        configure_gh(self.home / "gh", self.home / "socket")
        self.command()

    def command(self, *, cut=False):
        """The `gh` on the machine's PATH. With `cut`, the end of what it prints gets lost."""
        path = self.home / "bin/gh"
        path.parent.mkdir(exist_ok=True)
        real = gh_script(self.gh, self.home / "gh")
        if cut:
            (self.home / "real-gh").write_text(real)
            (self.home / "real-gh").chmod(0o755)
            real = f"#!/bin/sh\n{self.home}/real-gh \"$@\" | sed '$d'\n"
        path.write_text(real)
        path.chmod(0o755)

    def sign_out(self):
        (self.home / "gh/hosts.yml").unlink()

    def add(
        self, number, title="An issue", *labels, reason=None, mine=True, body="Do it", **fields
    ):
        fields = {"assignees": ["ada"] if mine else [], "state": "OPEN", **fields}
        super().add(number, title, *labels, body=body, state_reason=reason, **fields)


class Docker:
    """Docker, as far as the board uses it: a store of labelled objects, and no shared prune."""

    def __init__(self):
        import uvicorn
        from starlette.applications import Starlette
        from starlette.responses import JSONResponse
        from starlette.routing import Route

        self.reset()

        async def run(request):
            asked = await request.json()
            output, code = self.run(asked["arguments"])
            return JSONResponse({"output": output, "code": code})

        port = free_port()
        self.url = f"http://127.0.0.1:{port}/docker"
        app = Starlette(routes=[Route("/docker", run, methods=["POST"])])
        self.server = uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
        )
        threading.Thread(target=self.server.run, daemon=True).start()
        wait_for(self.url)

    def reset(self):
        self.objects = {}
        self.seen = []
        self.fail = False
        self.in_use_images = set()
        self.add("image", "pre-existing", {})

    def add(self, kind, id, labels):
        self.objects.setdefault(kind, {})[id] = dict(labels)

    def run(self, args) -> tuple[str, int]:
        self.seen.append(args)
        labels = []
        i = 0
        while i < len(args):
            if args[i] == "--filter":
                labels.append(args[i + 1])
                i += 2
            elif args[i].startswith("--filter="):
                labels.append(args[i].split("=", 1)[1])
                i += 1
            else:
                i += 1
        filters = [f.split("=", 1) for f in labels if f.startswith("label=")]
        filters = [f[1].split("=", 1) for f in filters]

        def matching(kind):
            return [
                id
                for id, has in self.objects.get(kind, {}).items()
                if all(has.get(key) == value for key, value in filters)
            ]

        if self.fail:
            return "Cannot connect to the Docker daemon", 1
        if args[0] == "ps" and "-aq" in args:
            return "\n".join(matching("container")), 0
        if args[0] == "images" and "-q" in args:
            return "\n".join(matching("image")), 0
        if args[:2] == ["volume", "ls"] and "-q" in args:
            return "\n".join(matching("volume")), 0
        if args[:2] == ["network", "ls"] and "-q" in args:
            return "\n".join(matching("network")), 0
        if args[:2] == ["buildx", "inspect"]:
            return args[2], 0 if args[2] in self.objects.get("builder", {}) else 1
        if args[:2] == ["buildx", "rm"]:
            del self.objects["builder"][args[2]]
            return args[2], 0
        if args[:2] == ["image", "rm"]:
            ids = [a for a in args[2:] if not a.startswith("-")]
            used = [id for id in ids if id in self.in_use_images]
            if used:
                return f"conflict: image is being used by {', '.join(used)}", 1
            for id in ids:
                self.objects.get("image", {}).pop(id, None)
            return "\n".join(ids), 0
        if args[0] == "rm":
            ids = [a for a in args[1:] if not a.startswith("-")]
            for id in ids:
                self.objects.get("container", {}).pop(id, None)
            return "\n".join(ids), 0
        if args[:2] in (["volume", "rm"], ["network", "rm"]):
            kind = args[0]
            ids = [a for a in args[2:] if not a.startswith("-")]
            for id in ids:
                self.objects.get(kind, {}).pop(id, None)
            return "\n".join(ids), 0
        return f"docker: unsupported command {' '.join(args)}", 1


@pytest.fixture(scope="session")
def docker_server():
    server = Docker()
    yield server
    server.server.should_exit = True


@pytest.fixture
def docker(docker_server):
    docker_server.reset()
    return docker_server


@pytest.fixture(scope="session")
def github_server():
    # Not in pytest's folder: the path of a socket must be short.
    with tempfile.TemporaryDirectory(prefix="gh-", dir="/tmp") as home:
        server = GitHub(Path(home))
        yield server
        server.close()


@pytest.fixture
def github(github_server):
    github_server.reset()
    return github_server


# Runs a command until its own input closes. The system closes it when the test process ends, also
# when something kills that process and no fixture can clean up.
WHILE_WE_RUN = ["/bin/sh", "-c", '"$@" & read -r _; kill $!; wait $!', "sh"]


@pytest.fixture(scope="session")
def terminal(tmp_path_factory, github_server, docker_server):
    uvx = shutil.which("uvx")
    if not uvx:
        pytest.fail(
            "these tests run Open Terminal with uvx: install uv (https://docs.astral.sh/uv/)"
        )
    home = tmp_path_factory.mktemp("terminal")
    (home / "agent.py").write_text(AGENT)
    (home / "bin").mkdir()
    (home / "bin/docker").write_text(DOCKER.format(python=sys.executable, url=docker_server.url))
    (home / "bin/docker").chmod(0o755)
    port = free_port()
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "OPEN_TERMINAL"))}
    env |= {
        "HOME": str(home),
        # Both stand-ins come first: the board must never reach the Docker of this machine.
        "PATH": os.pathsep.join(
            [str(home / "bin"), str(github_server.home / "bin"), os.environ["PATH"]]
        ),
        "UV_CACHE_DIR": subprocess.run(
            ["uv", "cache", "dir"], check=True, capture_output=True, text=True
        ).stdout.strip(),
        "OPEN_TERMINAL_ACP_AGENTS": json.dumps(
            {"scripted": {"name": "Scripted", "command": f"{sys.executable} {home / 'agent.py'}"}}
        ),
    }
    log = (home / "log").open("w")
    process = subprocess.Popen(
        [*WHILE_WE_RUN, uvx, "--from", OPEN_TERMINAL, "open-terminal", "run", "--isolated"]
        + ["--host", "127.0.0.1", "--port", str(port), "--api-key", KEY, "--cwd", str(home)],
        env=env,
        stdin=subprocess.PIPE,
        stdout=log,
        stderr=log,
    )
    url = f"http://127.0.0.1:{port}"
    wait_for(f"{url}/openapi.json")
    yield url
    process.stdin.close()
    process.wait(timeout=10)


def git(cwd, *arguments) -> str:
    who = ["-c", "user.name=Ada", "-c", "user.email=ada@example.com"]
    return subprocess.run(
        ["git", "-C", str(cwd), *who, *arguments], check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture(scope="session")
def prepared_checkout(tmp_path_factory) -> Path:
    """The repositories of `checkout`. Each test gets a copy, which is faster than to make them."""
    home = tmp_path_factory.mktemp("prepared")
    origin, work, other = home / "ada/owls.git", home / "owls", home / "other"
    origin.mkdir(parents=True)
    git(origin, "init", "--bare", "-b", "develop", "--template=")
    git(home, "clone", "--template=", str(origin), str(work))
    git(work, "checkout", "-B", "develop")
    git(work, "commit", "--allow-empty", "-m", "first")
    git(work, "push", "-u", "origin", "develop")
    git(home, "clone", "--template=", str(origin), str(other))
    git(other, "commit", "--allow-empty", "-m", "latest")
    git(other, "push")
    return home


@pytest.fixture
def checkout(prepared_checkout, tmp_path) -> Path:
    """A checkout whose origin is <tmp>/ada/owls.git, with a `develop` branch that is one commit
    ahead of what the checkout has seen."""
    shutil.copytree(prepared_checkout, tmp_path, dirs_exist_ok=True, symlinks=True)
    for clone in ("owls", "other"):
        config = tmp_path / clone / ".git/config"
        config.write_text(config.read_text().replace(str(prepared_checkout), str(tmp_path)))
    return tmp_path / "owls"


class Setup:
    def __init__(self, owui, github, terminal, checkout):
        self.owui, self.github, self.checkout = owui, github, checkout
        anyone = [{"principal_type": "user", "principal_id": "*", "permission": "read"}]
        owui.config["machines.connections"] = [
            {
                "id": "box",
                "name": "Box",
                "enabled": True,
                "url": terminal,
                "path": "/openapi.json",
                "key": KEY,
                "auth_type": "bearer",
                "config": {"access_grants": anyone},
            }
        ]
        owui.config["tasks.enable"] = owui.config["comments.enable"] = True
        self.ada = owui.add_user("Ada", role="admin")
        self.plugin = owui.load(PLUGIN)

    def make(self) -> str:
        """The board. Returns its folder's id."""
        made = self.create()
        assert "folder" in made, made
        return made["folder"].split("/")[-1]

    def create(self, user=None, **arguments) -> dict:
        arguments = {
            "repo": REPO,
            "directory": str(self.checkout),
            "base": "develop",
            "agent_model": "agent:box:acp-scripted:scripted",
            "parts": [{"id": "all", "name": "Everything"}],
            "connections": [],
        } | arguments
        tool = self.owui.tool("banjo")
        return json.loads(tool.call("create_board", user=user or self.ada, **arguments))

    def find(self, **arguments):
        tool = self.owui.tool("banjo")
        return json.loads(tool.call("find_repos", user=self.ada, **arguments))

    def step(self, name, **arguments) -> dict:
        """The answer of one of the workflow's tools."""
        return json.loads(self.owui.tool("banjo").call(name, user=self.ada, **arguments))

    def start(self, **arguments) -> dict:
        return self.step("start_issue", **arguments)

    @property
    def runs(self) -> set:
        """The runs that go on in the background."""
        return self.owui.app.state.banjo_runs

    def status(self, **arguments) -> list:
        tool = self.owui.tool("banjo")
        return json.loads(tool.call("board_status", user=self.ada, **arguments))

    def sync(self, work=False, minutes=5):
        self.owui.set_valves("banjo", WORK_ISSUES=work, MAX_RUN_MINUTES=minutes)

    def cards(self) -> dict:
        """{issue number: card}, for every folder's tasks that have an issue."""
        from open_webui.internal.db import get_async_db_context
        from open_webui.models.tasks import Task, TaskModel
        from sqlalchemy import select

        async def read():
            async with get_async_db_context() as db:
                rows = (await db.scalars(select(Task))).all()
                return [TaskModel.model_validate(row) for row in rows]

        kept = [(t, (t.data or {}).get("banjo") or {}) for t in self.owui.run(read())]
        return {data["issue"]: task for task, data in kept if data.get("issue")}

    def go_on(self):
        """The agent of a SLOW issue finishes its work. Until then it waits."""
        (self.checkout.parent / "go-on").touch()

    def open_window(self):
        """The account of a LIMITED agent has usage again."""
        (self.checkout.parent / "window").touch()

    @property
    def refused(self) -> list[str]:
        """What a LIMITED agent was asked, and did not do because of its usage limit."""
        log = self.checkout.parent / "limited"
        return log.read_text().splitlines() if log.exists() else []

    def until(self, number, *columns, seconds=45):
        """Let Open-WebUI run until the issue has one of these labels, and its card shows it."""

        def there():
            card = self.cards()[number]
            return card.status in columns and card.data["banjo"].get("alive") is None and card

        return self.wait(there, seconds)

    def wait(self, true, seconds=30):
        """Let Open-WebUI run until `true()`, and return what it gives."""
        deadline = time.monotonic() + seconds
        while not (found := true()):
            if time.monotonic() > deadline:
                shown = {n: (card.status, card.data["banjo"]) for n, card in self.cards().items()}
                pytest.fail(f"It did not happen in {seconds} seconds. The cards: {shown}")
            self.owui.run(asyncio.sleep(0.05))
        return found


@pytest.fixture
def quick_looks(monkeypatch):
    """The plugin looks at a chat once a second until its turn ends. Here it looks more often. Only
    these sleeps of the plugin are shorter, and none of Open-WebUI's. They stay well above the time
    without news (0.05 s) after which the harness stops waiting for the background."""
    sleep = asyncio.sleep

    def shorter(delay, result=None):
        caller = sys._getframe(1).f_globals.get("__name__") or ""
        ours = caller.startswith(("function_banjo", "tool_banjo"))
        return sleep(0.2 if ours and delay == 1 else delay, result)

    monkeypatch.setattr(asyncio, "sleep", shorter)


@pytest.fixture
def board(owui, github, terminal, checkout, quick_looks, monkeypatch):
    origin = checkout.parent / "ada/owls.git"
    monkeypatch.setattr(github, "commit", lambda branch: git(origin, "rev-parse", branch))
    yield Setup(owui, github, terminal, checkout)
    # The board makes an issue's temporary folder in /tmp, outside this test's own folder.
    name = hashlib.sha256(str(checkout).encode()).hexdigest()[:8]
    for folder in Path("/tmp").glob(f"banjo-{name}-*"):
        shutil.rmtree(folder, ignore_errors=True)


def move(board, number, column, user=None, wait=True):
    """Drag a card to a column, as the browser does, and let the plugin follow."""
    api = board.owui.client(user or board.ada)
    url = f"/api/v1/tasks/id/{board.cards()[number].id}/update"
    api.post(url, json={"status": column}).raise_for_status()
    if wait:  # a run that waits for an answer does not end
        settle(board)


def settle(board):
    """Wait for what the plugin does in the background."""

    async def wait():
        while runs := getattr(board.owui.app.state, "banjo_runs", None):
            await asyncio.wait(set(runs), timeout=20)

    board.owui.run(asyncio.wait_for(wait(), 30))


def add_card(board, title, user=None, **form) -> str:
    """Add a card on the board, as the browser does. Returns its id."""
    folder = board.owui.run(folder_of(board))
    made = board.owui.client(user or board.ada).post(
        "/api/v1/tasks/create", json={"folder_id": folder, "title": title, **form}
    )
    made.raise_for_status()
    settle(board)
    return made.json()["id"]


def add_writer(board, name="Bob"):
    """Another user, who can open the folder of the board, and change its cards."""
    from open_webui.models.access_grants import AccessGrants

    bob = board.owui.add_user(name)
    folder = board.owui.run(folder_of(board))
    who = {"principal_type": "user", "principal_id": bob.id}
    grants = [{**who, "permission": permission} for permission in ("read", "write")]
    board.owui.run(AccessGrants.set_access_grants("folder", folder, grants))
    return bob


def assign(board, number, person, user=None):
    """Choose the assignee of a card, as the browser does, and let the plugin follow."""
    api = board.owui.client(user or board.ada)
    url = f"/api/v1/tasks/id/{board.cards()[number].id}/update"
    api.post(url, json={"assignee_id": person.id if person else None}).raise_for_status()
    settle(board)


def chat_of(board, number):
    from open_webui.models.chats import Chats

    return board.owui.run(Chats.get_chat_by_id(board.cards()[number].data["banjo"]["chat"]))


def answer_in(board, number, text) -> None:
    """The user writes in the chat of a card, and the agent finishes."""
    finish_answer(board, number, send_in(board, number, text))


def send_in(board, number, text, **form) -> str:
    """The user writes in the chat of a card, as the chat page sends it. Returns the reply's id."""
    chat = chat_of(board, number)
    last, new = chat.chat["history"]["currentId"], str(uuid4())
    question = {"id": str(uuid4()), "parentId": last, "role": "user", "content": text}
    sent = board.owui.client(board.ada).post(
        "/api/chat/completions",
        json={
            "model": chat.chat["models"][0],
            "messages": [{"role": "user", "content": text}],
            "stream": True,
            "chat_id": chat.id,
            "id": new,
            "parent_id": last,
            "user_message": question,
            "session_id": "a-browser",
            "machine_id": "box",
            "background_tasks": {},
            **form,
        },
    )
    sent.raise_for_status()
    return new


def finish_answer(board, number, new) -> None:

    def done():
        messages = chat_of(board, number).chat["history"]["messages"]
        return (messages.get(new) or {}).get("done")

    board.wait(done)


def talk(board, model="agent:box:acp-scripted:scripted", machine="box", done=True) -> str:
    """A chat outside the board's folder, in which the user and an agent in the checkout talked."""
    from open_webui.models.chats import ChatForm, Chats
    from open_webui.utils.auth import create_token

    id = str(uuid4())
    session = {"typ": "agent_session", "user": board.ada.id, "chat": id, "session_id": "old"}
    session |= {"machine_id": "box", "provider": "acp-scripted", "model": "scripted"}
    session |= {"cwd": str(board.checkout)}
    messages = {
        "q": {"id": "q", "parentId": None, "childrenIds": ["a"], "role": "user"}
        | {"content": "Do barn owls hoot?", "timestamp": 1},
        "a": {"id": "a", "parentId": "q", "childrenIds": [], "role": "assistant"}
        | {"content": "They screech.", "timestamp": 2, "done": done}
        | {"meta": {"agent": create_token(session)}},
    }
    chat = {"title": "Owls", "models": [model], "machine_id": machine, "messages": []}
    chat["history"] = {"currentId": "a", "messages": messages}
    board.owui.run(Chats.insert_new_chat(id, board.ada.id, ChatForm(chat=chat)))
    return id


async def folder_of(board) -> str:
    from open_webui.models.folders import Folders

    [folder] = await Folders.get_folders_by_user_id(board.ada.id)
    return folder.id


def comment(board, number, text, user=None, wait=True) -> str:
    """Write a comment on a card, as the browser does. Returns its id."""
    form = {"resource_type": "task", "resource_id": board.cards()[number].id, "content": text}
    made = board.owui.client(user or board.ada).post("/api/v1/comments/", json=form)
    made.raise_for_status()
    if wait:  # a run that waits for an answer does not end
        settle(board)
    return made.json()["id"]


def comments(board, number) -> list[dict]:
    query = {"resource_type": "task", "resource_id": board.cards()[number].id}
    found = board.owui.client(board.ada).get("/api/v1/comments/", params=query)
    return [c for c in found.raise_for_status().json()["items"] if not c["deleted_at"]]


LABEL = "com.open-webui.banjo"

COMPOSE = "com.docker.compose.project"


def worked(board, github, docker, *numbers) -> dict:
    """Issues that an agent worked to a pull request, with what such work leaves behind. Returns,
    by number, the card's data, the worktree, the issue's own folders and its Docker name."""
    for number in numbers:
        github.add(number, "Work", "ready-for-agent")
    board.make()
    left = {}
    for number in numbers:
        board.sync(work=True)
        kept = board.until(number, "in-review").data["banjo"]
        tree = tree_of(board, number)
        prompt = (tree / "work.txt").read_text()
        temp = Path(prompt.split("TMPDIR=")[1].split("`")[0])
        project = prompt.split("COMPOSE_PROJECT_NAME=")[1].split("`")[0]
        caches = board.checkout.parent / f"owls-caches/issue-{number}"
        assert f"UV_CACHE_DIR={caches.resolve()}/uv" in prompt or f"{caches}/uv" in prompt
        for folder in (caches / "uv", temp):
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "downloaded").write_text("x")
        for kind in ("container", "network", "volume", "image"):
            docker.add(kind, f"{kind}-{number}", {LABEL: project})
        docker.add("volume", f"compose-{number}", {COMPOSE: project})
        docker.add("builder", project, {})
        left[number] = {"kept": kept, "tree": tree, "folders": (caches, temp), "project": project}
    return left


def close_pull(board, github, work, number, merged):
    pull = github.pulls[work["kept"]["pull"]]
    pull |= {"state": "closed", "merged": merged}
    origin = board.checkout.parent / "ada/owls.git"
    pull["head"]["sha"] = git(origin, "rev-parse", f"agent/issue-{number}")


def low_stakes(board, github, title="Work") -> tuple[int, str]:
    """An issue with `low-stakes`, worked until its pull request is open. Returns the pull request's
    number and its commit."""
    github.add(12, title, "ready-for-agent", "low-stakes")
    board.make()
    board.sync(work=True)
    number = board.until(12, "in-review").data["banjo"]["pull"]
    return number, github.head(number)


def not_merged(board) -> str:
    """Why the board did not merge the low-stakes pull request, as the status says it."""
    return board.status()[0]["low_stakes_not_merged"]["12"]


def later(board, seconds=3600):
    """As if the board saw the pull request's commit that long ago."""
    from open_webui.models.tasks import Tasks

    card = board.cards()[12]
    data = dict(card.data["banjo"])
    sha, seen = data["head"]
    data["head"] = [sha, seen - seconds]
    form = {"data": {**card.data, "banjo": data}}
    board.owui.run(Tasks.update_task(card.id, board.ada.id, form, []))


def follow(board, seconds=3600) -> dict:
    """Look at the pull request twice: the second time, its commit is that old."""
    board.step("follow_pull_requests")
    if "head" in board.cards()[12].data["banjo"]:
        later(board, seconds)
    return board.step("follow_pull_requests")


def check_run(name="test", conclusion="success", id=1):
    """A check run, or a run of a workflow."""
    status = "completed" if conclusion else "in_progress"
    run = {"id": id, "workflow_id": name, "event": "pull_request"}
    return {"name": name, "status": status, "conclusion": conclusion, **run}


def said(github) -> list[str]:
    return [body.split("\n\n", 1)[1] for _, body in github.said]


QUESTION = "Which owls?\n\n- barn owls (I recommend these)\n- snowy owls"


def until_chat(board, number, count) -> None:
    """Let the board run until so many chats handed over the work."""
    board.wait(lambda: len(board.cards()[number].data["banjo"].get("handoffs") or []) >= count)


HANDOFF = '<details type="handoff">\n<summary>Handoff: the rest</summary>\n\nHalf.\n\n</details>'


def until_it_works(board, number) -> None:
    """Let the board run until the agent is asked: its worktree is there, from the base as it is now."""
    board.wait(lambda: board.cards()[number].data["banjo"].get("chat"))


def land(board, file, text="theirs"):
    """Another pull request lands on the base."""
    other = board.checkout.parent / "other"
    git(other, "pull")
    (other / file).write_text(text)
    git(other, "add", ".")
    git(other, "commit", "-m", f"landed: {file}")
    git(other, "push")


def tree_of(board, number) -> Path:
    return board.checkout.parent / f"owls-worktrees/issue-{number}"


def subjects(board, number) -> list[str]:
    """The commits of the issue's branch on GitHub, the newest first."""
    origin = board.checkout.parent / "ada/owls.git"
    return git(origin, "log", "--format=%s", f"agent/issue-{number}").splitlines()


def requests_to(board, number) -> list[str]:
    """What the agent was asked in the chat of the issue, the oldest first. It follows the links of the
    messages: Open-WebUI sorts those of the same second by their random ids."""
    from open_webui.models.chats import Chats

    kept = board.cards()[number].data["banjo"]
    history = board.owui.run(Chats.get_chat_by_id(kept["chat"])).chat["history"]
    found, at = [], history["currentId"]
    while at:
        message = history["messages"][at]
        if message["role"] == "user":
            found.insert(0, message["content"])
        at = message["parentId"]
    return found


PARTS = [
    {"id": "app", "name": "App", "paths": ["src/", "work.txt"], "area": "Browser"},
    {"id": "nest", "name": "Nest", "paths": ["src/nest/"], "area": "Browser"},
    {"id": "store", "name": "Scores", "paths": ["src/store.ts"], "shape": "cylinder"},
]


def add_files(board, *files):
    """Commit these files to the base branch of the repository."""
    for file in files:
        path = board.checkout / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x")
    git(board.checkout, "pull", "--ff-only")
    git(board.checkout, "add", ".")
    git(board.checkout, "commit", "-m", "files")
    git(board.checkout, "push")


def drawing(board) -> tuple[dict, dict]:
    """The nodes and the edges of the board's diagram."""
    from open_webui.models.canvases import Canvases

    found = board.owui.run(Canvases.search_canvases(board.ada.id, {}))
    data = board.owui.run(Canvases.get_canvas_by_id(found.items[0].id)).data
    return data["nodes"], data["edges"]


def by_hand(board, *changes):
    """Changes that a person makes on the board's canvas."""
    from open_webui.models.canvases import Canvases
    from open_webui.utils.canvases import write_canvas

    [canvas] = board.owui.run(Canvases.search_canvases(board.ada.id, {})).items
    board.owui.run(write_canvas(canvas.id, list(changes), board.ada.id))


async def owner(board):
    from open_webui.models.users import Users

    return await Users.get_user_by_id(board.ada.id)


def later_turn(board, number, text):
    """The user writes to the agent in the card's chat, and the agent answers with `text`."""
    from open_webui.models.chats import Chats

    async def add():
        chat = await Chats.get_chat_by_id(cards[number].data["banjo"]["chat"])
        history = chat.chat["history"]
        last = history["currentId"]
        ids = [f"{last}-asked", f"{last}-answer"]
        history["messages"] |= {
            ids[0]: {"id": ids[0], "parentId": last, "role": "user", "content": "Go on."},
            ids[1]: {"id": ids[1], "parentId": ids[0], "role": "assistant", "content": text}
            | {"done": True},
        }
        history["currentId"] = ids[1]
        await Chats.update_chat_by_id(chat.id, {**chat.chat, "history": history})

    cards = board.cards()
    board.owui.run(add())


def commit(board, number, message) -> str:
    """What the agent does in the worktree in such a turn. Returns the commit."""
    tree = tree_of(board, number)
    git(tree, "commit", "--allow-empty", "-m", message)
    return git(tree, "rev-parse", "HEAD")


FINISHED = """Done.

<details type="pull_request">
<summary>Pull request: feat: owls</summary>

They hoot.

</details>
"""


def folded(text) -> tuple[str, str]:
    """The fold that the text starts with, and the rest, as Open-WebUI's page finds the end of a fold:
    it counts each `<details` and `</details>`, also in code."""
    assert text.startswith("<details type=")
    depth = 0
    for tag in re.finditer(r"<details|</details>", text):
        depth += 1 if tag[0] == "<details" else -1
        if not depth:
            return text[: tag.end()], text[tag.end() :]
    raise AssertionError("the fold has no end")


def asked(board, number) -> str:
    """The first message of an issue's chat, as the page has it."""
    messages = chat_of(board, number).chat["history"]["messages"]
    return next(m["content"] for m in messages.values() if m["parentId"] is None)


def check_first_message(prompt, ticket) -> str:
    """One closed fold with all instructions, and then the ticket. Returns the fold."""
    instructions, rest = folded(prompt)
    assert instructions.startswith(
        '<details type="instructions">\n<summary>Instructions for the agent</summary>\n\n'
    )
    assert rest == ticket
    return instructions


def lose(board, number):
    """End the run as a restart of Open-WebUI does, a while ago."""
    from open_webui.models.tasks import Tasks

    for run in list(board.runs):
        run.cancel()
    board.owui.run(asyncio.sleep(0.1))
    card = board.cards()[number]
    data = {"banjo": {**card.data["banjo"], "alive": int(time.time()) - 3600}}
    board.owui.run(Tasks.update_task(card.id, board.ada.id, {"data": data}, []))


ASKED = f"""I cannot do this.

<details type="question">
<summary>A question for you</summary>

{QUESTION}

</details>
"""


def until_it_waits(board, number) -> dict:
    """Let the agent work until it asks something. Returns what the card says of that."""
    return board.wait(lambda: board.cards()[number].data["banjo"].get("waiting"))


def waited(board, number, minutes) -> None:
    """The agent waits since so many minutes."""
    from open_webui.models.tasks import Tasks

    card = board.cards()[number]
    kept = card.data["banjo"]
    since = {**kept["waiting"], "since": int(time.time()) - minutes * 60}
    data = {"banjo": {**kept, "waiting": since}}
    board.owui.run(Tasks.update_task(card.id, board.ada.id, {"data": data}, []))


ADDRESS = "https://chat.example"


def deliver(board, hook, event="issues", signature=None, body=b'{"action": "labeled"}'):
    """What GitHub sends to the address of its webhook. Nobody is signed in."""
    if signature is None:
        key = hook["config"]["secret"].encode()
        signature = "sha256=" + hmac.new(key, body, hashlib.sha256).hexdigest()
    headers = {"X-GitHub-Event": event, "Content-Type": "application/json"}
    headers |= {"X-Hub-Signature-256": signature} if signature else {}
    path = hook["config"]["url"].removeprefix(ADDRESS)
    return board.owui.client().post(path, content=body, headers=headers)


def tick(board):
    """The schedule's next turn."""
    board.owui.run(board.plugin.instance.sync())


@pytest.fixture
def reads(github, monkeypatch):
    """How often the board read the list of the issues from GitHub: `len(reads)`."""
    seen, read = [], github.read
    github.one_answer = threading.Event()  # a test clears it, to let the board wait
    github.one_answer.set()

    def counted(path, query):
        github.one_answer.wait(20)
        if path.endswith("/issues"):
            seen.append(path)
        return read(path, query)

    monkeypatch.setattr(github, "read", counted)
    return seen


def tags(board, number) -> set:
    """The tags of a card in Open-WebUI."""
    from open_webui.models.tags import Tags

    card = board.cards()[number].id
    return {tag.name for tag in board.owui.run(Tags.get_tags_by_resource("task", card))}


def filtered(board, tag) -> set:
    """The cards that the filter of Open-WebUI's Tasks page finds by a tag."""
    found = board.owui.client(board.ada).get("/api/v1/tasks/", params={"tag": tag})
    found.raise_for_status()
    ids = {task["id"] for task in found.json()["tasks"]}
    return {number for number, card in board.cards().items() if card.id in ids}


def needs(board) -> dict:
    """What the status says of the cards that need the user, without the time."""
    listed = board.status()[0]["needs_you"]
    assert all(entry["minutes"] == 0 for entry in listed), listed
    return {e["issue"]: (e["kind"], e["what"], e["link"]) for e in listed}


def until_tagged(board, number, tagged=True) -> None:
    """Let Open-WebUI run until the card has the tag, or does not have it any more."""
    board.wait(lambda: ("needs-you" in tags(board, number)) == tagged)


def in_review(board, github, title="DESCRIBED") -> int:
    """Work the issue #1 until its pull request is open. Returns the number of the pull request."""
    github.add(1, title, "ready-for-agent")
    board.make()
    board.sync(work=True)
    board.until(1, "in-review")
    settle(board)
    board.sync()
    return max(github.pulls)


def messages(board, number) -> list[dict]:
    """The messages of the chat of a card, from the first one to the current one."""
    history = chat_of(board, number).chat["history"]
    found, at = [], history["currentId"]
    while at:
        found.insert(0, history["messages"][at])
        at = found[0].get("parentId")
    return found


def inbox(board) -> list[dict]:
    """What the owner's inbox in Open-WebUI shows, the newest first."""
    found = board.owui.client(board.ada).get("/api/v1/notifications/inbox")
    return found.raise_for_status().json()["items"]


def calls(board, number) -> list[str]:
    """The comments on a card with which the board calls the owner."""
    return [c["content"] for c in comments(board, number) if "also published" in c["content"]]


def by_itself(board, work=True, **valves) -> None:
    """Set WORK_ISSUES, without the sync that follows a change of the schedule's own valves."""
    board.owui.set_valves("banjo", WORK_ISSUES=work, **valves)


def commit_of(board, number) -> str:
    return git(tree_of(board, number), "rev-parse", "HEAD")


@pytest.fixture
def triage(board, github):
    """A board whose Open-WebUI has tool permissions, as the triage needs, and a triage of an issue that
    waits for its end. Returns what the tool answered."""
    board.owui.config["chat.tool_permissions.enable"] = True

    def run(number=1) -> dict:
        answer = board.step("triage_issue", issue=str(number))
        settle(board)
        return answer

    return run


def triage_chats(board, number=1) -> list:
    """The ids of the card's chats."""
    from open_webui.internal.db import get_async_db_context
    from open_webui.models.chats import Chat
    from sqlalchemy import select

    card = board.cards()[number].id

    async def read():
        async with get_async_db_context() as db:
            here = select(Chat.id).where(Chat.task_id == card)
            return list((await db.scalars(here)).all())

    return board.owui.run(read())


def stopped_with_a_question(board, github, work=True) -> str:
    """The agent of the issue #1 ended its work with a question. Returns its chat. The answer needs no
    WORK_ISSUES, so without `work` it is off by then."""
    github.add(1, "NOTHING QUESTION", "ready-for-agent")
    board.make()
    board.sync(work=True)
    board.until(1, "ready-for-human")
    settle(board)
    board.sync(work=work)
    commit(board, 1, "feat: owls")  # the scripted agent still reads NOTHING in the title
    github.moves.clear()
    github.said.clear()
    return chat_of(board, 1).id


def feature(board, name="feat/night", file="night.txt") -> None:
    """A branch on GitHub for a larger feature, with a commit of its own. Later commits come the same
    way."""
    other = board.checkout.parent / "other"
    git(other, "fetch")
    there = git(other, "branch", "--list", name)
    git(other, "checkout", *([name] if there else ["-b", name, "origin/develop"]))
    (other / file).write_text("theirs")
    git(other, "add", ".")
    git(other, "commit", "-m", f"{name}: {file}")
    git(other, "push", "origin", name)
    git(other, "checkout", "develop")


PULL_REF = (
    "refs/pull/{}/head"  # where the site of the repository keeps the commits of a pull request
)


def ask_review(board, github, number=50, body="Closes #1", association="COLLABORATOR") -> str:
    """Bram opens a pull request, and asks Ada to review it. Returns its commit."""
    other, branch = board.checkout.parent / "other", f"bram-{number}"
    git(other, "checkout", "-B", branch, "origin/develop")
    (other / "owl.txt").write_text("hoot")
    git(other, "add", ".")
    git(other, "commit", "-m", "feat: hoot")
    github.pulls[number] = {
        "number": number,
        "title": "feat: hoot\nat <night>",
        "body": body,
        "state": "open",
        "merged": False,
        "draft": False,
        "user": {"login": "bram"},
        "author_association": association,
        "requested_reviewers": [{"login": "Ada"}],  # a login has no case
        "head": {"ref": branch, "sha": ""},
        "base": {"ref": "develop"},
        "html_url": f"https://github.com/{REPO}/pull/{number}",
    }
    return push_review(board, github, number)


def push_review(board, github, number=50) -> str:
    """The commit of Bram's branch goes to GitHub, which also keeps it for the pull request."""
    other, branch = board.checkout.parent / "other", f"bram-{number}"
    git(other, "push", "-f", "origin", branch, f"{branch}:{PULL_REF.format(number)}")
    return github.head(number)


def look_again(board, seconds=90) -> None:
    """A later look at the pull requests: the commits are `seconds` older then."""
    from open_webui.models.tasks import Tasks

    for card in board.cards().values():
        reviews = card.data["banjo"].get("reviews") or {}
        aged = {n: {**r, "seen": r["seen"] - seconds} for n, r in reviews.items() if "seen" in r}
        kept = {**card.data["banjo"], "reviews": {**reviews, **aged}}
        data = {**card.data, "banjo": kept}
        board.owui.run(Tasks.update_task(card.id, board.ada.id, {"data": data}, []))
    answer = board.step("follow_pull_requests")
    assert "error" not in answer, answer


def review_chats(board, number=1) -> list:
    """The chats of the card that are for a review."""
    from open_webui.models.chats import Chats

    chats = [board.owui.run(Chats.get_chat_by_id(id)) for id in triage_chats(board, number)]
    return [chat for chat in chats if chat.chat["title"].startswith("Review: ")]


def waits_for(board, issue=1) -> str:
    """Why the status says that there is no review chat yet."""
    return board.status()[0]["reviews_asked_of_you"][str(issue)][0].get("waits", "")


def last_of(chat) -> str:
    history = chat.chat["history"]
    return history["messages"][history["currentId"]]["content"]


@pytest.fixture
def reviewing(board, github):
    """A board with the issue #1, on which Bram works. No agent starts by itself."""
    github.add(1, "Teach the owls", "in-review", mine=False, body="They must hoot.")
    board.make()
    return board


def send_to(board, chat, text) -> None:
    """The user writes in this chat, and its agent finishes."""
    from open_webui.models.chats import Chats

    last, new = chat.chat["history"]["currentId"], str(uuid4())
    form = {
        "model": chat.chat["models"][0],
        "messages": [{"role": "user", "content": text}],
        "stream": True,
        "chat_id": chat.id,
        "id": new,
        "parent_id": last,
        "user_message": {"id": str(uuid4()), "parentId": last, "role": "user", "content": text},
        "session_id": "a-browser",
        "machine_id": "box",
        "background_tasks": {},
    }
    board.owui.client(board.ada).post("/api/chat/completions", json=form).raise_for_status()
    for _ in range(150):
        board.owui.run(asyncio.sleep(0.2))
        now = board.owui.run(Chats.get_chat_by_id(chat.id))
        if (now.chat["history"]["messages"].get(new) or {}).get("done"):
            return settle(board)
    pytest.fail("The agent did not answer.")


@pytest.fixture(scope="session")
def portal_server():
    port = free_port()
    server = FakePortal(port)
    wait_for(server.url)
    yield server
    server.server.should_exit = True


@pytest.fixture
def portal(portal_server, board):
    """A Portal that Open-WebUI has as an MCP server, next to one that is something else."""
    portal_server.reset()
    add_mcp(board, "screens", portal_server.url)
    return portal_server


def add_mcp(board, id, url, grants=None):
    everyone = [{"principal_type": "user", "principal_id": "*", "permission": "read"}]
    connections = board.owui.config.get("tool_server.connections") or []
    board.owui.config["tool_server.connections"] = [
        *connections,
        {
            "type": "mcp",
            "url": url,
            "auth_type": "none",
            "info": {"id": id, "name": id},
            "config": {"enable": True, "access_grants": everyone if grants is None else grants},
        },
    ]
