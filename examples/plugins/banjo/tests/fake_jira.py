"""Jira Cloud, as far as Banjo uses it: a server that the real `curl` of the machine talks to. The paths
and the fields are those of version 2 of its REST API."""

import base64
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlsplit

LOGIN, TOKEN = "ada@example.com", "a-jira-token"
ADA = {"accountId": "5b-ada", "displayName": "Ada", "accountType": "atlassian"}
BOB = {"accountId": "5b-bob", "displayName": "Bob", "accountType": "atlassian"}
CUSTOMER = {"accountId": "qm:mallory", "displayName": "Mallory", "accountType": "customer"}
CATEGORIES = {"new": "To Do", "indeterminate": "In Progress", "done": "Done"}
STATUSES = {
    "To Do": "new",
    "In Progress": "indeterminate",
    "In Review": "indeterminate",
    "Done": "done",
}
BLOCKS = {"name": "Blocks", "inward": "is blocked by", "outward": "blocks"}


class Refused(Exception):
    pass


class FakeJira:
    def __init__(self):
        jira = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def answer(self):
                jira.handle(self)

            do_GET = do_POST = do_PUT = answer

            def log_message(self, *_):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.site = f"http://127.0.0.1:{self.server.server_port}"
        self.lock = threading.Lock()
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.reset()

    def reset(self):
        self.issues: dict[str, dict] = {}
        self.statuses = dict(STATUSES)
        self.steps: dict[str, list[str]] = {}  # where a status leads to. Without it: anywhere
        self.calls: list[tuple[str, str]] = []
        self.resolution = False  # the workflow wants one at the end
        self.index: dict[str, str] | None = None  # the statuses that an old search knows
        self.clock = 0

    def add(self, number, title="An issue", *labels, status="To Do", mine=True, **fields) -> str:
        key = f"OWL-{number}"
        self.issues[key] = {
            "summary": title,
            "description": "Do it",
            "status": status,
            "labels": list(labels),
            "assignee": ADA if mine else None,
            "creator": BOB,
            "parent": None,
            "by": [],
            "comments": [],
            **fields,
        }
        self.touch(key)
        return key

    def touch(self, key):
        self.clock += 1
        self.issues[key]["updated"] = f"2026-01-31T09:00:{self.clock % 60:02}.{self.clock:03}+0000"

    def say(self, key, body, author=BOB, **fields) -> dict:
        comments = self.issues[key]["comments"]
        id = str(10_000 + sum(len(issue["comments"]) for issue in self.issues.values()))
        created = "2026-01-31T09:00:00.000+0000"
        comments.append({"id": id, "body": body, "author": author, "created": created, **fields})
        self.touch(key)
        return comments[-1]

    def status(self, name) -> dict:
        kind = self.statuses[name]
        return {"name": name, "statusCategory": {"key": kind, "name": CATEGORIES[kind]}}

    def show(self, key) -> dict:
        issue = self.issues[key]
        fields = {k: v for k, v in issue.items() if k not in ("by", "comments", "resolution")}
        links = [{"type": BLOCKS, "inwardIssue": self.linked(other)} for other in issue["by"]] + [
            {"type": BLOCKS, "outwardIssue": self.linked(k)}
            for k, other in self.issues.items()
            if key in other["by"]
        ]
        fields |= {"status": self.status(issue["status"]), "issuelinks": links}
        fields["parent"] = {"key": issue["parent"]} if issue["parent"] else None
        return {"key": key, "fields": fields}

    def linked(self, key) -> dict:
        return {"key": key, "fields": {"status": self.status(self.issues[key]["status"])}}

    def handle(self, request):
        size = int(request.headers.get("Content-Length") or 0)
        body = json.loads(request.rfile.read(size) or "null")
        at = urlsplit(request.path)
        path, query = at.path.removeprefix("/rest/api/2/"), dict(parse_qsl(at.query))
        wanted = "Basic " + base64.b64encode(f"{LOGIN}:{TOKEN}".encode()).decode()
        known = request.headers.get("Authorization") == wanted
        with self.lock:
            self.calls.append((request.command, path))
            try:
                status, answer = 200, self.answer(request.command, path, query, body, known)
            except PermissionError:
                status, answer = 401, None
            except KeyError as e:
                status, answer = 404, {"errorMessages": [f"Issue does not exist: {e}"]}
            except Refused as e:
                status, answer = 400, {"errorMessages": [], "errors": {"field": str(e)}}
        data = b"" if answer is None else json.dumps(answer).encode()
        request.send_response(204 if status == 200 and not data else status)
        request.send_header("Content-Length", str(len(data)))
        request.end_headers()
        request.wfile.write(data)

    def answer(self, method, path, query, body, known):
        if path == "myself":
            if not known:
                raise PermissionError
            return ADA
        if path == "search/jql":  # somebody unknown gets an empty answer, and no error
            keys = self.search(query["jql"]) if known else []
            start = int(query.get("nextPageToken") or 0)  # two on a page
            more = {"nextPageToken": str(start + 2)} if len(keys) > start + 2 else {}
            return {"issues": [{"key": key} for key in keys[start : start + 2]], **more}
        if not known:
            raise KeyError(path)
        if path == "issue/bulkfetch":
            assert len(body["issueIdsOrKeys"]) <= 100
            return {"issues": [self.show(k) for k in body["issueIdsOrKeys"] if k in self.issues]}
        if path == "project/search":
            return {"values": [{"key": "OWL", "name": "Owls"}], "isLast": True}
        if path == "project/OWL":
            kinds = [("1", "Epic", 1, False), ("2", "Bug", 0, False), ("3", "Task", 0, False)]
            return {
                "issueTypes": [
                    {"id": i, "name": n, "hierarchyLevel": h, "subtask": s} for i, n, h, s in kinds
                ]
            }
        if path == "project/OWL/statuses":
            shown = [self.status(name) for name in self.statuses]
            return [{"name": "Bug", "statuses": shown[:1]}, {"name": "Task", "statuses": shown}]
        if path == "issueLinkType":
            return {"issueLinkTypes": [{"name": "Relates", "inward": "relates to"}, BLOCKS]}
        if path == "issueLink":
            self.issues[body["outwardIssue"]["key"]]["by"].append(body["inwardIssue"]["key"])
            return None
        if (method, path) == ("POST", "issue"):
            fields = body["fields"]
            assert fields["project"] == {"key": "OWL"} and fields["issuetype"] == {"id": "3"}
            key = self.add(len(self.issues) + 100, fields["summary"], *fields["labels"], mine=False)
            self.issues[key] |= {"description": fields["description"], "creator": ADA}
            return {"key": key}
        _, key, *rest = path.split("/")
        issue = self.issues[key]
        if method == "GET" and not rest:
            return self.show(key)
        if method == "GET" and rest == ["comment"]:
            start = int(query["startAt"])
            found = issue["comments"][start : start + 2]
            return {"comments": found, "total": len(issue["comments"]), "startAt": start}
        if method == "GET" and rest == ["transitions"]:
            return {"transitions": [self.step(name) for name in self.leads(issue)]}
        answer = None
        if rest == ["comment"]:
            return {"id": self.say(key, body["body"], ADA)["id"]}
        if rest == ["transitions"]:
            name = body["transition"]["id"].removeprefix("to ")
            said = (body.get("fields") or {}).get("resolution")
            if name not in self.leads(issue) or (self.resolution and name == "Done" and not said):
                raise Refused("This step is not valid.")
            issue |= {"status": name, "resolution": said}
        elif rest == ["assignee"]:
            issue["assignee"] = ADA if body["accountId"] == ADA["accountId"] else None
        else:
            for change in body["update"]["labels"]:
                if "remove" in change:
                    issue["labels"].remove(change["remove"])
                else:
                    assert " " not in change["add"]
                    issue["labels"].append(change["add"])
        self.touch(key)
        return answer

    def leads(self, issue) -> list[str]:
        return self.steps.get(issue["status"], list(self.statuses))

    def step(self, name) -> dict:
        options = [{"id": "7", "name": "Fixed"}, {"id": "8", "name": "Won't Do"}]
        fields = {"resolution": {"required": True, "allowedValues": options}}
        wants = self.resolution and name == "Done"
        return {"id": f"to {name}", "to": self.status(name), "fields": fields if wants else {}}

    def search(self, jql) -> list[str]:
        """Understands the one search of the board, and refuses a status that is not there, as Jira does."""
        found = re.fullmatch(
            r'project = "OWL" AND \(status in \((.+?)\) OR \(status not in \((.+?)\) AND '
            r"statusCategory != Done\)\) ORDER BY created ASC",
            jql,
        )
        still, every = (json.loads(f"[{part}]") for part in found.groups())
        if strange := {*still, *every} - self.statuses.keys():
            raise Refused(f"The value {strange} does not exist for the field 'status'.")

        def fits(status):
            return status in still or (status not in every and self.statuses[status] != "done")

        now = {key: issue["status"] for key, issue in self.issues.items()}
        return [
            k for k, status in (now if self.index is None else self.index).items() if fits(status)
        ]
