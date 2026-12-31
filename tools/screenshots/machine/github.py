"""GitHub, on the machine of the live suite and the screenshots of Banjo (docs/testing/live.md).
The machine has the real `gh`, and this is the server that it talks to: the one of the plugin's own
tests (fake_github.py, which compose.yaml puts in /fake_github), with a real git repository.

    python3 /machine/github.py reset                    # start it, or make all of it anew
    python3 /machine/github.py state                    # the issues, pull requests and comments
    python3 /machine/github.py say <issue> <login> <text>   # a comment of somebody else
    python3 /machine/github.py merge <pull request>     # what a person does on its page

The server lives as long as the machine. `reset` starts it, as the user who runs the commands."""

import json
import os
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from socket import AF_UNIX, socket

sys.path.insert(0, os.environ.get("FAKE_GITHUB", "/fake_github"))
from fake_github import FakeGitHub, Server, configure_gh  # noqa: E402

HOME = Path(os.environ.get("MACHINE_HOME", "/home/user"))
ORIGIN = HOME / "github.com/ada/owl-post.git"
CHECKOUT = HOME / "code/owl-post"
SAMPLE = Path(__file__).resolve().parent / "sample"
SOCKET, CONTROL = HOME / ".github.sock", HOME / ".github-control.sock"
LOG = HOME / ".github.log"


def git(where, *arguments):
    who = ["-c", "user.name=Ada", "-c", "user.email=ada@example.com"]
    done = subprocess.run(
        ["git", "-C", str(where), *who, *arguments], check=True, capture_output=True, text=True
    )
    return done.stdout.strip()


class OwlPost(FakeGitHub):
    def __init__(self):
        super().__init__("ada/owl-post", now=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"))

    def reset(self):
        """The sample repository with its first commit, a checkout of it, and the issues."""
        super().reset()
        for old in (HOME / "github.com", HOME / "code"):
            shutil.rmtree(old, ignore_errors=True)
        ORIGIN.mkdir(parents=True)
        git(ORIGIN, "init", "--bare", "--initial-branch=main")
        shutil.copytree(SAMPLE / "repo", CHECKOUT)
        git(CHECKOUT, "init", "--initial-branch=main")
        git(CHECKOUT, "remote", "add", "origin", str(ORIGIN))
        git(CHECKOUT, "add", ".")
        git(CHECKOUT, "commit", "-m", "feat: owl post")
        git(CHECKOUT, "push", "-u", "origin", "main")
        for number, issue in json.loads((SAMPLE / "issues.json").read_text()).items():
            self.add(int(number), issue["title"], *issue["labels"], body=issue["body"])
        about = {"full_name": self.repo, "description": "Where people saw an owl, on a map"}
        about |= {"default_branch": "main", "open_issues_count": len(self.issues)}
        self.repos = [about]

    def commit(self, branch):
        return git(ORIGIN, "rev-parse", branch)

    def checks_of(self, commit):
        """The checks of every commit pass at once, so a pull request waits for its review."""
        done = {"status": "completed", "conclusion": "success", "app": {"id": 1}}
        return [{"id": 1, "name": "test", "html_url": "https://github.com/ada/owl-post", **done}]

    def state(self):
        return {"issues": self.issues, "pulls": self.pulls, "comments": self.comments}

    def merge(self, number):
        pull = self.pulls[int(number)]
        git(CHECKOUT, "fetch", "origin")
        git(CHECKOUT, "merge", "--no-ff", "-m", f"Merge #{number}", f"origin/{pull['head']['ref']}")
        git(CHECKOUT, "push", "origin", "main")
        pull |= {"state": "closed", "merged": True, "merged_at": self.now}

    def control(self, do, *arguments):
        if do == "say":
            number, login, text = arguments
            return self.say(int(number), text, login, "OWNER" if login == self.login else "NONE")
        return {"reset": self.reset, "state": self.state, "merge": self.merge}[do](*arguments)


def serve():
    """`gh` asks at one socket. The other one is for the commands above."""
    import threading

    for path in (SOCKET, CONTROL):
        path.unlink(missing_ok=True)
    configure_gh(HOME / ".config/fake-gh", SOCKET)
    github = OwlPost()
    server = Server(github, SOCKET)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with socket(AF_UNIX) as listener:
        listener.bind(str(CONTROL))
        listener.listen()
        while True:
            connection, _ = listener.accept()
            with connection, connection.makefile("rw") as stream:
                try:
                    with server.one_at_a_time:
                        answer = {"answer": github.control(*json.loads(stream.readline()))}
                except Exception as e:
                    answer = {"error": f"{type(e).__name__}: {e}"}
                stream.write(json.dumps(answer) + "\n")


def ask(*arguments):
    with socket(AF_UNIX) as connection:
        connection.connect(str(CONTROL))
        with connection.makefile("rw") as stream:
            stream.write(json.dumps(arguments) + "\n")
            stream.flush()
            answer = json.loads(stream.readline())
    if "error" in answer:
        sys.exit(answer["error"])
    return answer["answer"]


def main(arguments):
    if arguments == ["serve"]:
        return serve()
    try:
        print(json.dumps(ask(*arguments)))
    except OSError:  # it does not run yet
        if arguments != ["reset"]:
            sys.exit("Start it first: python3 /machine/github.py reset")
        with LOG.open("w") as log:
            subprocess.Popen(
                [sys.executable, __file__, "serve"],
                stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
            )  # fmt: skip
        for _ in range(100):
            time.sleep(0.1)
            try:
                return print(json.dumps(ask("state")))
            except OSError:
                continue
        sys.exit(f"The stand-in for GitHub did not start: {LOG.read_text()}")


main(sys.argv[1:])
