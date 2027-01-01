"""GitLab and Forgejo, as far as Banjo uses them: servers that the real `glab` and `tea` talk to.

Both show the repository of fake_github.py in their own way, so a test changes the same issues and pull
requests for each site, and reads there what the board wrote. Only the answers are written here: the
paths and the fields are those of the REST APIs. Those of Forgejo were compared with Forgejo 14.0.5, and
the ones of GitLab that need no sign-in with gitlab.com."""

from __future__ import annotations

import hashlib
import io
import json
import os
import platform
import re
import shlex
import tarfile
import threading
import urllib.request
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit

from fake_github import TOKEN, FakeGitHub, Refused, architecture

GLAB, TEA = "1.141.0", "0.16.0"
GLAB_PAGE = f"https://gitlab.com/gitlab-org/cli/-/releases/v{GLAB}/downloads"
TEA_PAGE = f"https://gitea.com/gitea/tea/releases/download/v{TEA}"
RELEASES = {  # the files of each release, with their SHA-256 from its checksums.txt
    f"{GLAB_PAGE}/glab_{GLAB}_darwin_amd64.tar.gz": "d8b08fddac6a0e5b64af8a850fdc48bf02c770eb5ab2a1bbaea35e4b55735fb4",
    f"{GLAB_PAGE}/glab_{GLAB}_darwin_arm64.tar.gz": "e2329708f9879a893ade8c74f77c5ad016f3699d8a10832d6d2cfe368c276a01",
    f"{GLAB_PAGE}/glab_{GLAB}_linux_amd64.tar.gz": "0147da1669cc0833533cc31d444294a9cac14577637eb181a327383c7a063893",
    f"{GLAB_PAGE}/glab_{GLAB}_linux_arm64.tar.gz": "0ecd71faac5a744fbf0abd35224d2bda3a008f6211effd7190020c1f461d0e5e",
    f"{TEA_PAGE}/tea-{TEA}-darwin-amd64": "792fd7866a79ebb74d6cdbc01af0d8263e1814a0354911cf1e210fbec16f5bfb",
    f"{TEA_PAGE}/tea-{TEA}-darwin-arm64": "f7f70f57dac1616d17edc0d010469648222642bf3462e09c05bca26b38f3dfdb",
    f"{TEA_PAGE}/tea-{TEA}-linux-amd64": "9c142c8a0b31485eea2387031c1c404f12b7141075eb4ffbd7ced49441590636",
    f"{TEA_PAGE}/tea-{TEA}-linux-arm64": "0e14a036322eeb1fc55e266acafeb8490e523ed99f9232034ae74861e2339879",
}


def installed(tool: str) -> Path:
    """The pinned `glab` or `tea`, in a download that is kept."""
    system, arch = platform.system().lower(), architecture()
    folder = Path.home() / ".cache/banjo-tests"
    path = folder / f"{tool}-{GLAB if tool == 'glab' else TEA}-{system}-{arch}"
    if path.exists():
        return path
    ends = f"_{system}_{arch}.tar.gz" if tool == "glab" else f"-{system}-{arch}"
    url = next((x for x in RELEASES if f"/{tool}" in x and x.endswith(ends)), None)
    if url is None:
        raise RuntimeError(f"No {tool} is pinned for {system} {arch}")
    with urllib.request.urlopen(url, timeout=120) as answer:
        program = answer.read()
    if hashlib.sha256(program).hexdigest() != RELEASES[url]:
        raise RuntimeError(f"{url} is not the file that is pinned")
    if tool == "glab":
        with tarfile.open(fileobj=io.BytesIO(program)) as files:
            program = files.extractfile("bin/glab").read()
    folder.mkdir(parents=True, exist_ok=True)
    new = path.with_name(f"{path.name}.{os.getpid()}")  # another process can do this, too
    new.write_bytes(program)
    new.chmod(0o755)
    new.replace(path)
    return path


PEOPLE = ["ada", "bram", "mallory", "ghost", "cleo"]  # the id of a person is the place here, from 1


def person(login: str) -> dict:
    return {"id": PEOPLE.index(login) + 1, "username": login, "login": login}


class Site:
    """A server with one repository: the one of `hub`."""

    key = ""

    def __init__(self, hub: FakeGitHub):
        self.hub = hub
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.site, self.server.one_at_a_time = self, threading.Lock()
        self.server.daemon_threads = True
        self.host = f"127.0.0.1:{self.server.server_port}"
        self.url = f"http://{self.host}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.reset()

    def reset(self) -> None:
        self.asked: list[tuple[str, str]] = []  # every request
        self.hooks: dict[int, dict] = {}
        self.tests_of_hooks: list[int] = []
        self.pushed: dict[int, list[str]] = {}  # the commits that a pull request had
        self.no_blockers = self.hide_people = False
        self.branch = {"protected": True, "developers_can_merge": False}  # as GitLab makes it
        self.total: int | None = None  # of the last answer, when it is not a list of all

    def links_pages(self, path: str) -> bool:
        """Whether a list says which page is next."""
        return True

    # What both sites have

    def writers(self) -> set[str]:
        """Who can write to the repository, from what the test said of each comment and review."""
        said = [
            x for some in (self.hub.comments, self.hub.reviews) for y in some.values() for x in y
        ]
        trusted = [x for x in said if x["author_association"] != "NONE"]
        authors = [p for p in self.hub.pulls.values() if "author_association" in p]
        trusted += [pull for pull in authors if pull["author_association"] == "COLLABORATOR"]
        given = {who for who, what in self.hub.permissions.items() if what != "read"}
        return {self.hub.login} | given | {x["user"]["login"] for x in trusted}

    def waiting(self, pull: dict) -> list[str]:
        """Who was asked to review it and did not yet, as the test said it for GitHub."""
        return [who["login"].lower() for who in pull.get("requested_reviewers") or []]

    def author(self, pull: dict) -> str:
        return (pull.get("user") or {"login": self.hub.login})["login"]

    def reviewed(self, number: int) -> dict[str, str]:
        """The last review of each person."""
        return {r["user"]["login"]: r["state"] for r in self.hub.reviews.get(number, [])}

    def issue_of(self, number: str) -> dict:
        if int(number) not in self.hub.issues:
            raise Refused(404, "Not found")
        return self.hub.issues[int(number)]

    def pull_of(self, number: str) -> dict:
        if int(number) not in self.hub.pulls:
            raise Refused(404, "Not found")
        self.hub.head(int(number))
        return self.hub.pulls[int(number)]

    def open_blockers(self, number: int) -> list[int]:
        blockers = self.hub.blocked_by.get(number, [])
        return [n for n in blockers if self.hub.issues[n]["state"].lower() == "open"]

    def set_state(self, issue: dict, state: str) -> None:
        issue |= {"state": state, "state_reason": None}

    def new_number(self) -> int:
        return max([*self.hub.issues, *self.hub.pulls], default=0) + 1

    def open_pull(self, title: str, body: str, head: str, base: str) -> int:
        number = self.new_number()
        commit = self.hub.commit(head)
        self.hub.pulls[number] = {
            "number": number,
            "title": title,
            "body": body,
            "state": "open",
            "merged": False,
            "head": {"ref": head, "sha": commit},
            "base": {"ref": base},
        }
        return number

    def merge(self, pull: dict, sha: str, how: str) -> None:
        if sha != pull["head"]["sha"]:
            raise Refused(409, "SHA does not match HEAD of source branch")
        pull |= {"state": "closed", "merged": True, "merge_method": how}


class FakeGitLab(Site):
    key = "gitlab"
    passed = "success"  # what a pipeline is when its jobs are done
    START = datetime(2026, 12, 27, 15, 0, tzinfo=UTC)

    def configure(self, folder: Path) -> str:
        """The settings of a `glab` that is signed in here. Returns the command."""
        folder.mkdir(parents=True, exist_ok=True)
        host = {"token": TOKEN, "api_protocol": "http", "user": self.hub.login}
        settings = {"check_update": False, "telemetry": False, "hosts": {self.host: host}}
        (folder / "config.yml").write_text(json.dumps(settings))  # JSON is YAML
        (folder / "config.yml").chmod(0o600)
        mine = ("GITLAB_TOKEN", "GITLAB_ACCESS_TOKEN", "OAUTH_TOKEN")
        env = " ".join(f"-u {name}" for name in mine)
        real = shlex.quote(str(installed("glab")))
        return f'#!/bin/sh\nexec env {env} GLAB_CONFIG_DIR={shlex.quote(str(folder))} {real} "$@"\n'

    def answer(self, method: str, path: str, query: dict, body: Any) -> Any:
        if path == "api/graphql":
            return self.links(body)
        path = path.removeprefix("api/v4/")
        if path == "user":
            return person(self.hub.login)
        if path == "projects":
            self.hub.searches.append((query.get("search", ""), query.get("membership", "")))
            return [
                {
                    "path_with_namespace": repo["full_name"],
                    "description": repo["description"],
                    "default_branch": repo["default_branch"],
                    "visibility": "private" if repo["private"] else "public",
                    "open_issues_count": repo["open_issues_count"],
                }
                for repo in self.hub.repos
            ]
        parts = [unquote(part) for part in path.split("/")]
        if parts[:2] != ["projects", self.hub.repo]:
            raise Refused(404, "Project Not Found")
        return (self.read if method == "GET" else self.write)(method, parts[2:], query, body)

    def links(self, body: dict) -> dict:
        asked, query = body["variables"], body["query"]
        if self.no_blockers and "blockedByCount" in query:
            why = "Field 'blockedByCount' doesn't exist on type 'WorkItemWidgetLinkedItems'"
            return {"errors": [{"message": why}]}
        assert asked["path"] == self.hub.repo
        if asked["iids"] is None:
            assert "state: opened" in query
            found = [n for n, i in self.hub.issues.items() if i["state"].lower() == "open"]
        else:
            found = [int(iid) for iid in asked["iids"]]
        size, start = 2, int(asked["after"] or 0)  # small pages, so that there is more than one
        nodes = []
        for number in found[start : start + size]:
            above = self.hub.issues[number].get("parent")
            parent = {"iid": str(above), "namespace": {"fullPath": self.hub.repo}}
            linked = {"blockedByCount": len(self.open_blockers(number))}
            if "blockedByCount" not in query:
                linked = {"__typename": "WorkItemWidgetLinkedItems"}
            nodes.append(
                {"iid": str(number), "widgets": [{}, linked, {"parent": parent if above else None}]}
            )
        more = {"hasNextPage": start + size < len(found), "endCursor": str(start + size)}
        return {"data": {"project": {"workItems": {"pageInfo": more, "nodes": nodes}}}}

    def issue(self, number: int) -> dict:
        issue = self.hub.issues[number]
        return {
            "iid": number,
            "title": issue["title"],
            "description": issue["body"] or None,
            "state": "opened" if issue["state"].lower() == "open" else "closed",
            "web_url": f"{self.url}/{self.hub.repo}/-/issues/{number}",
            "labels": issue["labels"],
            "assignees": [person(login) for login in issue["assignees"]],
            "author": person(issue["user"]["login"]),
            "updated_at": issue["updated_at"],
        }

    def note(self, id: int, login: str, body: str, when: str, **fields: Any) -> dict:
        author = {**person(login), "web_url": f"{self.url}/{login}"}
        about = {"author": author, "created_at": when, "system": False, "internal": False}
        return {"id": id, "body": body, **about, **fields}

    def pushes(self, number: int) -> list[str]:
        """The commits that the merge request had, the oldest first."""
        found = self.pushed.setdefault(number, [])
        reviewed = [review["commit_id"] for review in self.hub.reviews.get(number, [])]
        for commit in [*reviewed, self.hub.head(number)]:
            if commit not in found:
                found.append(commit)
        return found

    def when(self, number: int, commit: str, seconds: int = 0) -> str:
        minutes = self.pushes(number).index(commit)
        return (self.START + timedelta(minutes=minutes, seconds=seconds)).isoformat()

    def merge_request(self, number: int) -> dict:
        pull = self.pull_of(str(number))
        state = "merged" if pull["merged"] else "opened" if pull["state"] == "open" else "closed"
        return {
            "iid": number,
            "title": pull["title"],
            "description": pull["body"],
            "author": person(self.author(pull)),
            "reviewers": [person(x) for x in {**self.reviewed(number), **self.states(number)}],
            "state": state,
            "draft": pull.get("draft", False),
            "source_branch": pull["head"]["ref"],
            "target_branch": pull["base"]["ref"],
            "source_project_id": 1,
            "target_project_id": 1,
            "sha": pull["head"]["sha"],
            "head_pipeline": self.pipeline(pull["head"]["sha"]),
        }

    def states(self, number: int) -> dict[str, str]:
        """A reviewer stays one after the review, with another state."""
        names = {"CHANGES_REQUESTED": "requested_changes", "APPROVED": "approved"}
        found = {who: names.get(x, "reviewed") for who, x in self.reviewed(number).items()}
        return found | dict.fromkeys(self.waiting(self.hub.pulls[number]), "unreviewed")

    def pipeline(self, commit: str) -> dict | None:
        runs = self.hub.checks_of(commit)
        if not runs:
            return None
        failed = any(run["conclusion"] == "failure" for run in runs)
        running = any(run["status"] != "completed" for run in runs)
        status = "running" if running else "failed" if failed else self.passed
        page = f"{self.url}/{self.hub.repo}/-/pipelines/77"
        return {"id": 77, "sha": commit, "status": status, "web_url": page, "commit": commit}

    def read(self, _: str, what: list[str], query: dict, body: Any) -> Any:
        hub = self.hub
        match what:
            case []:
                return {"squash_option": "default_off", "ci_config_path": "pipelines/main.yml"}
            case ["issues"]:
                assert query["state"] == "opened"
                found = [n for n, i in hub.issues.items() if i["state"].lower() == "open"]
                return [self.issue(n) for n in found]
            case ["issues", number]:
                self.issue_of(number)
                return self.issue(int(number))
            case ["issues", number, "notes"]:
                assert query["sort"] == "asc"
                notes = [
                    self.note(c["id"], c["user"]["login"], c["body"], c["created_at"])
                    for c in hub.comments.get(int(number), [])
                ]
                other = self.note(1, "bram", "changed the title", hub.now, system=True)
                secret = self.note(2, "bram", "SECRET", hub.now, internal=True)
                return [other, secret, *notes]
            case ["labels"]:
                return [{"name": name, "description": x} for name, x in hub.labels.items()]
            case ["members", "all"]:
                if self.hide_people:
                    raise Refused(403, "Forbidden")
                who = self.writers()
                levels = {x: 40 if hub.permissions.get(x) == "admin" else 30 for x in who}
                return [{**person(x), "access_level": levels.get(x, 10)} for x in PEOPLE]
            case ["repository", "branches", name]:
                return {"name": name, **self.branch}
            case ["hooks"]:
                return list(self.hooks.values())
            case ["merge_requests"]:
                found = [self.merge_request(n) for n in hub.pulls]
                found = [x for x in found if x["state"] == query["state"]]
                if "source_branch" not in query:
                    return found
                fork = {"iid": 999, "source_project_id": 2, "target_project_id": 1}
                return [fork, *(x for x in found if x["source_branch"] == query["source_branch"])]
            case ["merge_requests", number]:
                return self.merge_request(int(number))
            case ["merge_requests", number, "diffs"]:
                files = hub.files.get(int(number), [])
                return [{"new_path": name, "old_path": name} for name in files]
            case ["merge_requests", number, "versions"]:
                return [
                    {"id": i, "head_commit_sha": sha, "created_at": self.when(int(number), sha)}
                    for i, sha in reversed(list(enumerate(self.pushes(int(number)))))
                ]
            case ["merge_requests", number, "reviewers"]:
                found = self.states(int(number)).items()
                return [{"user": person(x), "state": state} for x, state in found]
            case ["merge_requests", number, "notes"]:
                return self.review_notes(int(number))
            case ["pipelines", "77", "jobs"]:
                assert query["scope[]"] == "failed"
                runs = [run for runs in hub.checks.values() for run in runs]
                return [
                    {"name": run["name"], "web_url": run["html_url"], "allow_failure": False}
                    for run in runs
                    if run["conclusion"] == "failure"
                ]
        raise Refused(404, "Not Found")

    def review_notes(self, number: int) -> list[dict]:
        notes = []
        for review in self.hub.reviews.get(number, []):
            login, id = review["user"]["login"], review["id"] * 10
            when = self.when(number, review["commit_id"], 30)
            if review["body"]:
                notes.append(self.note(id, login, review["body"], when))
            for place, line in enumerate(self.hub.review_comments.get(number, []), start=1):
                if line["pull_request_review_id"] == review["id"]:
                    position = {"new_path": line["path"], "new_line": line["line"]}
                    notes.append(
                        self.note(id + place, login, line["body"], when, position=position)
                    )
            if review["state"] == "CHANGES_REQUESTED":
                notes.append(self.note(id + 9, login, "requested changes", when, system=True))
        return notes

    def write(self, method: str, what: list[str], query: dict, body: Any) -> Any:
        hub = self.hub
        if hub.read_only:
            raise Refused(403, "insufficient_scope")
        match method, what:
            case "POST", ["issues"]:
                number = self.new_number()
                people = [PEOPLE[id - 1] for id in body.get("assignee_ids", [])]
                labels = [x for x in body["labels"].split(",") if x]
                hub.add(number, body["title"], *labels, body=body["description"], assignees=people)
                return self.issue(number)
            case "PUT", ["issues", number]:
                issue = self.issue_of(number)
                if "labels" in body:
                    issue["labels"] = [x for x in body["labels"].split(",") if x]
                    hub.moves.append((int(number), issue["labels"]))
                if "state_event" in body:
                    self.set_state(
                        issue, {"close": "closed", "reopen": "open"}[body["state_event"]]
                    )
                if "assignee_ids" in body:  # 0 is nobody, and the free plan has one
                    ids = [id for id in body["assignee_ids"] if id][:1]
                    issue["assignees"] = [PEOPLE[id - 1] for id in ids]
                return self.issue(int(number))
            case "POST", ["issues", number, "links"]:
                if hub.refuse_block:
                    raise Refused(403, "Blocked issues not available for current license")
                assert (body["link_type"], body["target_project_id"]) == ("is_blocked_by", hub.repo)
                hub.blocked_by.setdefault(int(number), []).append(int(body["target_issue_iid"]))
                return {}
            case "POST", ["issues", number, "notes"]:
                hub.said.append((int(number), body["body"]))
                return {"id": hub.say(int(number), body["body"])["id"]}
            case "POST", ["labels"]:
                assert re.fullmatch("#[0-9a-f]{6}", body["color"])
                hub.labels[body["name"]] = body["description"]
                return body
            case "POST", ["merge_requests"]:
                texts = (body["title"], body["description"])
                number = self.open_pull(*texts, body["source_branch"], body["target_branch"])
                return self.merge_request(number)
            case "PUT", ["merge_requests", number, "merge"]:
                how = "squash" if body["squash"] else "merge"
                self.merge(self.pull_of(number), body["sha"], how)
                return self.merge_request(int(number))
            case "POST", ["hooks"]:
                id = len(self.hooks) + 1
                self.hooks[id] = {"id": id, "alert_status": "executable", **body}
                return self.hooks[id]
            case "PUT", ["hooks", id]:
                assert body["url"] == self.hooks[int(id)]["url"]  # else the token would go
                self.hooks[int(id)] |= body
                return self.hooks[int(id)]
            case "POST", ["hooks", id, "test", "push_events"]:
                self.tests_of_hooks.append(int(id))
                return {"message": "201 Created"}
            case "DELETE", ["hooks", id]:
                del self.hooks[int(id)]
                return None
        raise Refused(404, "Not Found")


FORGEJO_WAYS = {  # to merge, with the setting of the repository
    "squash": "allow_squash_merge",
    "merge": "allow_merge_commits",
    "rebase": "allow_rebase",
    "rebase-merge": "allow_rebase_explicit",
    "fast-forward-only": "allow_fast_forward_only_merge",
}


class FakeForgejo(Site):
    key = "forgejo"

    def reset(self) -> None:
        super().reset()
        self.ids: dict[str, int] = {}  # of labels
        self.of_organization: list[str] = []  # labels, if the owner is an organization
        self.duplicate_labels: list[
            str
        ] = []  # made with a name that was there: the server allows it
        self.ways = ["squash", "merge"]  # the ways to merge that the repository allows
        self.refusals_left = 0  # how many more times it refuses a merge, after a change of the base

    def links_pages(self, path: str) -> bool:
        """The other lists have only a header with the number of all items."""
        return path.endswith(("/issues", "/pulls", "/files"))

    def configure(self, folder: Path) -> str:
        """The settings of a `tea` that is signed in here. Returns the command."""
        (folder / "tea").mkdir(parents=True, exist_ok=True)
        login = {"name": "owls", "url": self.url, "token": TOKEN, "user": self.hub.login}
        (folder / "tea/config.yml").write_text(json.dumps({"logins": [login]}))
        (folder / "tea/config.yml").chmod(0o600)
        env = "-u GITEA_TOKEN -u GITEA_SERVER_URL -u GITEA_SERVER_TOKEN"
        real = shlex.quote(str(installed("tea")))
        return f'#!/bin/sh\nexec env {env} XDG_CONFIG_HOME={shlex.quote(str(folder))} {real} "$@"\n'

    def answer(self, method: str, path: str, query: dict, body: Any) -> Any:
        path = path.removeprefix("api/v1/")
        if path == "version":
            return {"version": "14.0.5+gitea-1.22.0"}
        if path == "user":
            return person(self.hub.login)
        if path == "repos/search":
            self.hub.searches.append((query.get("q", ""), query.get("uid", "")))
            return {"ok": True, "data": self.hub.repos}
        if path == f"orgs/{self.hub.repo.split('/')[0]}/labels" and self.of_organization:
            return [self.label(name) for name in self.of_organization]
        start = f"repos/{self.hub.repo}"
        if path != start and not path.startswith(f"{start}/"):
            raise Refused(404, "The target couldn't be found.")
        what = [unquote(part) for part in path.removeprefix(start).split("/") if part]
        return (self.read if method == "GET" else self.write)(method, what, query, body)

    def label(self, name: str) -> dict:
        id = self.ids.setdefault(name, len(self.ids) + 1)
        return {"id": id, "name": name, "description": self.hub.labels.get(name) or ""}

    def issue(self, number: int) -> dict:
        issue = self.hub.issues[number]
        return {
            "number": number,
            "title": issue["title"],
            "body": issue["body"],
            "state": issue["state"].lower(),
            "html_url": f"{self.url}/{self.hub.repo}/issues/{number}",
            "labels": [self.label(name) for name in issue["labels"]],
            "assignees": [person(login) for login in issue["assignees"]] or None,
            "user": person(issue["user"]["login"]),
            "original_author": issue.get("original_author", ""),
            "updated_at": issue["updated_at"],
        }

    def user(self, login: str) -> dict:
        return {**person(login), "html_url": f"{self.url}/{login}"}

    def pull(self, number: int) -> dict:
        pull = self.pull_of(str(number))
        verdicts = ("APPROVED", "CHANGES_REQUESTED")
        gave = [who for who, state in self.reviewed(number).items() if state in verdicts]
        return {
            **pull,
            "user": person(self.author(pull)),
            # Also those who gave a verdict, as a real server has it.
            "requested_reviewers": [person(x) for x in {*gave, *self.waiting(pull)}],
            "head": {**pull["head"], "repo_id": 1},
            "base": {**pull["base"], "repo_id": 1},
        }

    def read(self, _: str, what: list[str], query: dict, body: Any) -> Any:
        hub = self.hub
        match what:
            case []:
                allowed = {setting: way in self.ways for way, setting in FORGEJO_WAYS.items()}
                tracker = {"enable_issue_dependencies": not self.no_blockers}
                return {**allowed, "internal_tracker": tracker}
            case ["issues"]:
                assert (query["type"], query["state"]) == ("issues", "open")
                found = [n for n, i in hub.issues.items() if i["state"].lower() == "open"]
                return [self.issue(n) for n in found]
            case ["issues", number]:
                self.issue_of(number)
                return self.issue(int(number))
            case ["issues", number, "dependencies"] if not self.no_blockers:
                # 30 at a time if the board does not ask for more, and nothing says that there are more.
                size, page = min(int(query.get("limit", 30)), 50), int(query.get("page", 1))
                some = hub.blocked_by.get(int(number), [])[(page - 1) * size : page * size]
                return tuple(self.issue(n) for n in some)
            case ["issues", number, "comments"]:
                return tuple(  # all at once
                    {**c, "user": self.user(c["user"]["login"])}
                    for c in hub.comments.get(int(number), [])
                )
            case ["labels"]:
                return [self.label(name) for name in hub.labels]
            case ["collaborators", login, "permission"]:
                if self.hide_people:
                    raise Refused(403, "Only admins can query all permissions")
                return {"permission": "write" if login in self.writers() else "read"}
            case ["hooks"]:
                return [
                    {**hook, "config": {k: v for k, v in hook["config"].items() if k != "secret"}}
                    for hook in self.hooks.values()
                ]
            case ["pulls"]:
                fork = {"number": 999, "state": "open", "base": {"ref": "develop", "repo_id": 1}}
                fork["head"] = {"ref": "agent/issue-1", "repo_id": 2, "sha": "0" * 40}
                return [
                    fork,
                    *(p for p in map(self.pull, hub.pulls) if p["state"] == query["state"]),
                ]
            case ["pulls", number]:
                return self.pull(int(number))
            case ["pulls", number, "files"]:
                return [{"filename": name} for name in hub.files.get(int(number), [])]
            case ["pulls", number, "reviews"]:
                states = {"CHANGES_REQUESTED": "REQUEST_CHANGES"}
                waiting = self.waiting(hub.pulls[int(number)])
                return tuple(  # all at once
                    {**r, "state": states.get(r["state"], r["state"]), "dismissed": False}
                    for r in hub.reviews.get(int(number), [])
                ) + tuple({"user": person(x), "state": "REQUEST_REVIEW"} for x in waiting)
            case ["pulls", number, "reviews", id, "comments"]:
                lines = hub.review_comments.get(int(number), [])
                return [
                    {"path": x["path"], "position": x["line"], "body": x["body"]}
                    for x in lines
                    if x["pull_request_review_id"] == int(id)
                ]
            case ["commits", commit, "status"]:
                found = [self.status(run) for run in hub.checks_of(commit)]
                size, page = min(int(query["limit"]), 2), int(query["page"])
                some = found[(page - 1) * size : page * size]
                self.total = len(found) if some else None  # the count in the answer is of this page
                return {"state": "pending", "total_count": len(some), "statuses": some or None}
        raise Refused(404, "The target couldn't be found.")

    def status(self, run: dict) -> dict:
        state, about = run["conclusion"] or "pending", ""
        if state == "skipped":  # Forgejo Actions says it only in words
            state, about = "success", "Has been skipped"
        page = urlsplit(run["html_url"]).path  # Forgejo Actions gives only the path
        return {
            "context": run["name"],
            "status": state,
            "description": about,
            "target_url": page,
        }

    def write(self, method: str, what: list[str], query: dict, body: Any) -> Any:
        hub = self.hub
        if hub.read_only:
            raise Refused(403, "token does not have at least one of required scope(s)")
        names = {id: name for name, id in self.ids.items()}
        match method, what:
            case "POST", ["issues"]:
                number = self.new_number()
                labels = [names[id] for id in body["labels"]]
                fields = {"body": body["body"], "assignees": body["assignees"]}
                hub.add(number, body["title"], *labels, **fields)
                return self.issue(number)
            case "PATCH", ["issues", number]:
                issue = self.issue_of(number)
                if body.get("state") == "closed" and self.open_blockers(int(number)):
                    raise Refused(
                        412, "cannot close this issue because it still has open dependencies"
                    )
                if "state" in body:
                    self.set_state(issue, body["state"])
                if "assignees" in body:
                    issue["assignees"] = body["assignees"]
                return self.issue(int(number))
            case "PUT", ["issues", number, "labels"]:
                known = [names[id] for id in body["labels"] if id in names]  # it drops the others
                self.issue_of(number)["labels"] = known
                hub.moves.append((int(number), hub.issues[int(number)]["labels"]))
                return [self.label(name) for name in hub.issues[int(number)]["labels"]]
            case "POST", ["issues", number, "dependencies"]:
                if hub.refuse_block:
                    raise Refused(403, "Forbidden")
                assert f"{body['owner']}/{body['repo']}" == hub.repo
                hub.blocked_by.setdefault(int(number), []).append(int(body["index"]))
                return self.issue(int(number))
            case "POST", ["issues", number, "comments"]:
                hub.said.append((int(number), body["body"]))
                return hub.say(int(number), body["body"])
            case "POST", ["labels"]:
                if body["name"] in hub.labels:
                    self.duplicate_labels.append(body["name"])
                hub.labels[body["name"]] = body["description"]
                return self.label(body["name"])
            case "POST", ["pulls"]:
                number = self.open_pull(body["title"], body["body"], body["head"], body["base"])
                return self.pull(number)
            case "POST", ["pulls", number, "merge"]:
                if body["Do"] not in self.ways:
                    raise Refused(405, f"{body['Do']} is not allowed an allowed merge style")
                if self.refusals_left:
                    self.refusals_left -= 1
                    raise Refused(405, "Please try again later")
                self.merge(self.pull_of(number), body["head_commit_id"], body["Do"])
                return None
            case "POST", ["hooks"]:
                id = len(self.hooks) + 1
                self.hooks[id] = {"id": id, **body}
                return self.hooks[id]
            case "POST", ["hooks", id, "tests"]:
                self.tests_of_hooks.append(int(id))
                return None
            case "DELETE", ["hooks", id]:
                del self.hooks[int(id)]
                return None
        raise Refused(404, "The target couldn't be found.")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def sent(self) -> bytes:
        if "chunked" not in self.headers.get("Transfer-Encoding", ""):
            return self.rfile.read(int(self.headers.get("Content-Length") or 0))
        parts = []
        while size := int(self.rfile.readline().split(b";")[0], 16):
            parts.append(self.rfile.read(size))
            self.rfile.readline()
        self.rfile.readline()
        return b"".join(parts)

    def signed_in(self) -> bool:
        name, _, token = (self.headers.get("Authorization") or "").partition(" ")
        return TOKEN in (self.headers.get("PRIVATE-TOKEN"), token if name else "")

    def respond(self) -> None:
        site, url = self.server.site, urlsplit(self.path)
        query, sent = dict(parse_qsl(url.query)), self.sent()
        status, link, total = (201 if self.command == "POST" else 200), "", None
        try:
            if not self.signed_in():
                raise Refused(401, "401 Unauthorized")
            path = url.path.strip("/")
            with self.server.one_at_a_time:
                site.asked.append((self.command, path))
                site.total = None
                answer = site.answer(self.command, path, query, json.loads(sent) if sent else None)
                total = site.total
            if isinstance(answer, list | tuple) and not path.endswith("/dependencies"):
                total = len(answer)
            if isinstance(answer, list):  # in pages of two at most, with a link to the next one
                asked = int(query.get("per_page") or query.get("limit") or 30)
                size, page = min(asked, 2), int(query.get("page", 1))
                if len(answer) > page * size and site.links_pages(path):
                    more = urlencode({**query, "page": page + 1})
                    link = f'<{site.url}{url.path}?{more}>; rel="next"'
                answer = answer[(page - 1) * size : page * size]
        except Refused as e:
            status, answer = e.status, {"message": str(e)}
        except Exception as e:  # what the board sent is not what this server knows
            status, answer = 500, {"message": f"The stand-in: {type(e).__name__}: {e}"}
        data = b"" if answer is None else json.dumps(answer).encode()
        self.send_response(status if answer is not None else 204)
        self.send_header("Content-Type", "application/json")
        if answer is not None:
            self.send_header("Content-Length", str(len(data)))
        if total is not None:
            self.send_header("X-Total-Count", str(total))
        if link:
            self.send_header("Link", link)
            self.send_header("X-Next-Page", str(int(query.get("page", 1)) + 1))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = respond

    def log_message(self, *_: Any) -> None:
        pass
