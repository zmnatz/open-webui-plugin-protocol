# Jira Cloud, through its REST API, with `curl` on the board's machine. The sign-in is a line in ~/.netrc
# there, which curl reads itself: Banjo never sees the token. What the answers mean for a board is in
# shared/tracker.py.

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import quote, urlencode

from owpp.lib import PLUGIN_ID, plugin_stored_valves

from shared.boards import BoardError, WorkSettings
from shared.forge import Asking

JIRA_FIELDS = (
    "summary",
    "description",
    "status",
    "labels",
    "assignee",
    "creator",
    "updated",
    "issuelinks",
    "parent",
)
RECONCILED = 50  # the most issues that one search can look at anew
ISSUES_AT_ONCE = 100  # the most issues that Jira gives with their fields in one answer
# What a resolution is called, for a workflow that wants one at the end.
RESOLUTIONS = {
    "done": ("done", "fixed", "resolved"),
    "wontfix": ("won't do", "won't fix", "wontfix", "declined"),
}


def finished(status: dict) -> bool:
    return (status.get("statusCategory") or {}).get("key") == "done"


def is_member(person: dict | None) -> bool:
    """Whether this is a user of the site. A customer of a service desk and an app are not."""
    return (person or {}).get("accountType") == "atlassian"


def blocks(kind: dict) -> bool:
    """Whether a type of link says that one issue waits for the other."""
    return "blocked" in (kind.get("inward") or "").lower()


class Jira(Asking):
    def __init__(self, user, machine_id: str, site: str):
        super().__init__(user, machine_id)
        self.site = site if "://" in site else f"https://{site}"
        self._me = ""
        self._on = False

    def sign_in(self) -> str:
        name = re.sub(r"^\w+://|:\d+$", "", self.site)
        return (
            f"Jira does not accept the sign-in of the board's machine. Put this line in the file "
            f"~/.netrc there: `machine {name} login <your email> password <your API token>`. Make the "
            "token at https://id.atlassian.com/manage-profile/security/api-tokens, without scopes. "
            "Then run `chmod 600 ~/.netrc`."
        )

    def not_installed(self) -> BoardError:
        return BoardError("Jira needs `curl`, which is not on the board's machine.")

    async def call(self, method: str, path: str, body: Any = None, **query: Any) -> Any:
        """What the API answers. In version 2, texts are in Jira's own markup, and not in a tree."""
        if not self._on:
            if not (await plugin_stored_valves(WorkSettings, PLUGIN_ID)).JIRA_ISSUES:
                raise BoardError(
                    "Jira is off. An admin turns on the valve JIRA_ISSUES of the function Banjo."
                )
            self._on = True
        url = f"{self.site}/rest/api/2/{path}" + (f"?{urlencode(query)}" if query else "")
        command = ["curl", "--silent", "--show-error", "--netrc", "--globoff", "--max-time", "60"]
        command += ["--request", method, "--header", "Accept: application/json"]
        command += ["--write-out", r"\n%{http_code}"]
        if body is not None:
            command += ["--header", "Content-Type: application/json", "--data-binary", "@-"]
        [answer] = await self.ask([*command, url], body=body)
        if answer.code == 26 and "netrc" in answer.said:  # a newer curl: the file is not there
            raise BoardError(self.sign_in())
        if answer.code:
            raise BoardError(f"Jira cannot be reached: {answer.said[-300:]}")
        text, _, status = answer.out.rpartition("\n")
        if status == "401":
            raise BoardError(self.sign_in())
        try:
            found = json.loads(text) if text.strip() else None
        except ValueError:
            found = None
            if status.startswith("2"):
                raise BoardError("Jira gave a strange answer.") from None
        if not status.startswith("2"):
            said = found if isinstance(found, dict) else {}
            why = [*(said.get("errorMessages") or [])]
            why += [f"{field}: {text}" for field, text in (said.get("errors") or {}).items()]
            raise BoardError(f"Jira refused ({status}): {' '.join(why)[:500] or 'no reason given'}")
        return found

    async def me(self) -> str:
        """The id of the board's owner. Jira answers a search without a sign-in too, with nothing in
        it, so this comes before each look at the issues."""
        if not self._me:
            self._me = (await self.call("GET", "myself"))["accountId"]
        return self._me

    async def projects(self) -> list[dict[str, str]]:
        found, last = [], False
        await self.me()
        while not last:
            page = await self.call("GET", "project/search", startAt=len(found), maxResults=50)
            found += [{"key": x["key"], "name": x["name"]} for x in page["values"]]
            last = page.get("isLast", True) or not page["values"]
        return found

    async def statuses(self, project: str) -> list[dict[str, Any]]:
        """Each status that an issue of the project can have. Each type of issue has its own list."""
        await self.me()
        found: dict[str, dict] = {}
        for kind in await self.call("GET", f"project/{quote(project)}/statuses"):
            for status in kind["statuses"]:
                category = (status.get("statusCategory") or {}).get("name") or ""
                entry = {"status": status["name"], "category": category, "types": []}
                found.setdefault(status["name"].lower(), entry)["types"].append(kind["name"])
        return list(found.values())

    async def issue(self, key: str) -> dict:
        return await self.call("GET", f"issue/{quote(key)}", fields=",".join(JIRA_FIELDS))

    async def read(self, keys: list[str]) -> list[dict]:
        found = []
        for at in range(0, len(keys), ISSUES_AT_ONCE):
            form = {"issueIdsOrKeys": keys[at : at + ISSUES_AT_ONCE], "fields": [*JIRA_FIELDS]}
            found += (await self.call("POST", "issue/bulkfetch", form))["issues"]
        return found

    async def search(self, jql: str, ids: list[int] | None = None) -> list[str]:
        """The keys of the issues. The search can be some seconds old, except for the issues with these
        ids, at most RECONCILED. So read the issues themselves by key: an agent would start again on one
        that the board moved a moment ago."""
        await self.me()
        form = {"jql": jql, "fields": ["key"], "maxResults": 1000}
        form |= {"reconcileIssues": ids} if ids else {}
        keys, token = [], ""
        while token is not None:
            more = {"nextPageToken": token} if token else {}
            page = await self.call("POST", "search/jql", form | more)
            keys += [issue["key"] for issue in page["issues"]]
            token = page.get("nextPageToken")
        return keys

    async def sample(self, jql: str) -> dict[str, Any]:
        """About how many issues a query finds, and some of them."""
        await self.me()
        count = await self.call("POST", "search/approximate-count", {"jql": jql})
        form = {"jql": jql, "fields": ["summary"], "maxResults": 5}
        page = await self.call("POST", "search/jql", form)
        shown = [f"{x['key']} {x['fields']['summary']}" for x in page["issues"][:5]]
        return {"open_issues": count["count"], "some_of_them": shown}

    async def comments(self, key: str) -> list[dict]:
        found: list[dict] = []
        while True:
            at = f"issue/{quote(key)}/comment"
            page = await self.call("GET", at, startAt=len(found), maxResults=100, orderBy="created")
            found += page["comments"]
            if not page["comments"] or len(found) >= page["total"]:
                return found

    async def say(self, key: str, text: str) -> str | None:
        made = await self.call("POST", f"issue/{quote(key)}/comment", {"body": to_wiki(text)})
        return (made or {}).get("id")

    async def relabel(self, key: str, old: list[str], new: list[str]) -> None:
        """Only what differs, so that a label that somebody adds at this moment stays."""
        change = [{"remove": label} for label in old if label not in new]
        change += [{"add": label} for label in new if label not in old]
        if change:
            await self.call("PUT", f"issue/{quote(key)}", {"update": {"labels": change}})

    async def go_to(self, key: str, statuses: list[str], column: str) -> None:
        """Take the step of the workflow that leads to the first of these statuses that has one."""
        at = f"issue/{quote(key)}/transitions"
        steps = (await self.call("GET", at, expand="transitions.fields"))["transitions"]
        there = {step["to"]["name"].lower(): step for step in reversed(steps)}
        step = next((there[s.lower()] for s in statuses if s.lower() in there), None)
        if step is None:
            leads = ", ".join(dict.fromkeys(step["to"]["name"] for step in steps)) or "nowhere"
            raise BoardError(
                f"The workflow in Jira has no step that takes {key} to {' or '.join(statuses)}. From "
                f"its status, it leads to: {leads}."
            )
        form: dict[str, Any] = {"transition": {"id": step["id"]}}
        if options := ((step.get("fields") or {}).get("resolution") or {}).get("allowedValues"):
            names = {option["name"].lower(): option for option in options}
            fits = [names[name] for name in RESOLUTIONS.get(column, ()) if name in names]
            form["fields"] = {"resolution": {"id": [*fits, options[0]][0]["id"]}}
        await self.call("POST", at, form)

    async def assign(self, key: str, account: str | None) -> None:
        await self.call("PUT", f"issue/{quote(key)}/assignee", {"accountId": account})

    async def create(self, project: str, title: str, body: str, labels: list[str]) -> str:
        """A new issue. Returns its key."""
        kinds = (await self.call("GET", f"project/{quote(project)}"))["issueTypes"]
        usual = [k for k in kinds if not k.get("subtask") and not k.get("hierarchyLevel")]
        if not usual:
            raise BoardError(f"The project {project} in Jira has no type for a new issue.")
        kind = next((k for k in usual if k["name"].lower() == "task"), usual[0])
        fields = {
            "project": {"key": project},
            "issuetype": {"id": kind["id"]},
            "summary": " ".join(title.split()),
            "description": to_wiki(body),
            "labels": labels,
        }
        made = await self.call("POST", "issue", {"fields": fields})
        if not (made or {}).get("key"):
            raise BoardError("Jira did not say which issue it made.")
        return made["key"]

    async def block(self, key: str, by: str) -> None:
        kinds = (await self.call("GET", "issueLinkType"))["issueLinkTypes"]
        kind = next((kind for kind in kinds if blocks(kind)), None)
        if kind is None:
            raise BoardError("Jira has no type of link that says that one issue blocks another.")
        form = {"type": {"name": kind["name"]}}
        form |= {"inwardIssue": {"key": by}, "outwardIssue": {"key": key}}
        await self.call("POST", "issueLink", form)


# Texts: Markdown here and for the agents, Jira's own markup there. Only what people use in an issue.

MARKDOWN_CODE = re.compile(r"(`[^`\n]+`)")
WIKI_CODE = re.compile(r"(\{\{.+?\}\}(?!\}))")


def to_wiki(text: str) -> str:
    lines, code = [], False
    for line in text.replace("\r\n", "\n").split("\n"):
        if fence := re.fullmatch(r"\s*```+\s*([\w+#-]*).*", line):
            code = not code
            lines.append(f"{{code:{fence[1]}}}" if code and fence[1] else "{code}")
        elif code:
            lines.append(line)
        else:
            lines.append(line_to_wiki(line))
    return "\n".join([*lines, "{code}"] if code else lines)


def line_to_wiki(line: str) -> str:
    start = ""
    if found := re.match(r"(#{1,6}) +", line):
        start = f"h{len(found[1])}. "
    elif found := re.match(r"> ?", line):
        start = "bq. "
    elif found := re.match(r"( *)([-*+]|\d+[.)]) +", line):
        start = ("#" if found[2][0].isdigit() else "*") * (len(found[1]) // 2 + 1) + " "
    parts = MARKDOWN_CODE.split(line[found.end() :] if found else line)
    for at, part in enumerate(parts):
        if at % 2:
            parts[at] = "{{" + re.sub(r"([{}])", r"\\\1", part[1:-1]) + "}}"
            continue
        links: list[str] = []

        def keep(link: re.Match, links: list[str] = links) -> str:
            links.append(f"!{link[3]}!" if link[1] else f"[{link[2]}|{link[3]}]")
            return f"\0{len(links) - 1}\0"

        part = re.sub(r"(!?)\[([^\]|\n]*)\]\(([^)\s|]+)\)", keep, part)
        part = re.sub(r"([{}\[\]])", r"\\\1", part)
        part = re.sub(r"(?<![\w*])\*([^\s*](?:[^*]*[^\s*])?)\*(?![\w*])", r"_\1_", part)
        part = re.sub(r"\*\*(\S(?:.*?\S)?)\*\*", r"*\1*", part)
        parts[at] = re.sub(r"\0(\d+)\0", lambda m, links=links: links[int(m[1])], part)
    return start + "".join(parts)


def to_markdown(text: str) -> str:
    lines, code = [], False
    for line in text.replace("\r\n", "\n").split("\n"):
        if fence := re.fullmatch(r"\s*\{(?:code|noformat)(?::([\w+#-]*)[^}]*)?\}\s*", line):
            code = not code
            lines.append(f"```{fence[1] or ''}" if code else "```")
        elif code:
            lines.append(line)
        else:
            lines.append(line_to_markdown(line))
    return "\n".join([*lines, "```"] if code else lines)


def line_to_markdown(line: str) -> str:
    start = ""
    if found := re.match(r"h([1-6])\. +", line):
        start = "#" * int(found[1]) + " "
    elif found := re.match(r"bq\. ?", line):
        start = "> "
    elif found := re.match(r"([*#-]+) +", line):
        start = "  " * (len(found[1]) - 1) + ("1. " if found[1][-1] == "#" else "- ")
    parts = WIKI_CODE.split(line[found.end() :] if found else line)
    for at, part in enumerate(parts):
        if at % 2:
            parts[at] = f"`{re.sub(r'\\([{}])', r'\1', part[2:-2])}`"
            continue
        part = re.sub(r"(?<![\w*])\*([^\s*](?:[^*]*[^\s*])?)\*(?![\w*])", r"**\1**", part)
        part = re.sub(r"(?<![\w_])_([^\s_](?:[^_]*[^\s_])?)_(?![\w_])", r"*\1*", part)
        part = re.sub(r"(?<!\\)\[([^|\]\n]+)\|([^|\]\s]+)(?:\|[^\]]*)?\]", r"[\1](\2)", part)
        part = re.sub(r"(?<![\w!])!(https?://[^!\s|]+)(?:\|[^!]*)?!", r"![](\1)", part)
        parts[at] = re.sub(r"\\([{}\[\]])", r"\1", part)
    return start + "".join(parts)
