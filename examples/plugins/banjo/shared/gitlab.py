# A project on GitLab, on gitlab.com or on a server of its own, through `glab api` on the board's
# machine.

from __future__ import annotations

import json
import logging
import re
from contextlib import suppress
from datetime import datetime
from typing import Any
from urllib.parse import quote, urlencode

from shared.boards import BoardError, Issue, Ticket
from shared.forge import Forge, Hook, LineRemark, Pull, Remark, Review, check_entry

log = logging.getLogger(__name__)

DEVELOPER, MAINTAINER = 30, 40  # access levels: from the first one, a member can push
# What a pipeline says. One that is `manual` waits for a person, who can run its next job on GitLab.
PIPELINES = {"success": "passed", "failed": "failed", "canceled": "failed", "skipped": "skipped"}
# What a reviewer's state is until they gave their review. A new request sets it back.
NO_REVIEW_YET = ("unreviewed", "review_started", "unapproved")
GITLAB_EVENTS = ("issues", "confidential_issues", "note", "merge_requests", "pipeline")
# The REST API has neither the issues that block one nor its parent.
LINKS = """query($path: ID!, $iids: [String!], $after: String) {
  project(fullPath: $path) {
    workItems(%s iids: $iids, first: 100, after: $after) {
      pageInfo { hasNextPage endCursor }
      nodes { iid widgets {
        ... on WorkItemWidgetLinkedItems { %s }
        ... on WorkItemWidgetHierarchy { parent { iid namespace { fullPath } } }
      } }
    }
  }
}"""


# GitLab runs a line such as `/close` or `/approve` in a text, and then removes it: a quick action. Only one
# at the start of a line counts.
QUICK_ACTION = re.compile(r"(?<![^\r\n])/(?=\w+(?:\s|$))")


def only_text(text: str) -> str:
    """The text without quick actions. They would run as the board's owner, and an agent or another person
    can have written the text. With the backslash, the line still looks the same."""
    return QUICK_ACTION.sub(r"\\/", text)


def moment(when: str) -> datetime:
    return datetime.fromisoformat(when)


class GitLab(Forge):
    key = "gitlab"
    _access: dict[str, int] | None = None
    sign_in = "to GitLab with `glab auth login` there."

    async def glab(self, method: str, path: str, body: Any = None, pages: bool = False) -> Any:
        """What GitLab's API answers, or with `pages` the items of all pages."""
        # --hostname refuses a server with a port. This takes one.
        server = f"GITLAB_HOST={self.host.removeprefix('http://')}"
        command = ["env", server, "glab", "api", "-X", method, path]
        command += ["--input", "-"] if body is not None else []
        command += ["--paginate", "--output", "ndjson"] if pages else []
        [answer] = await self.ask(command, body=body)
        if answer.code != 0:
            if re.search(r"HTTP 401|401 Unauthorized", answer.said):  # not the number of an issue
                raise self.unusable("is not signed in")
            why = answer.said or answer.out
            raise BoardError(f"glab api {method} {path} failed: {why[-1000:] or answer.code}")
        try:
            if pages:
                return [json.loads(line) for line in answer.out.splitlines() if line.strip()]
            return json.loads(answer.out) if answer.out.strip() else None
        except ValueError as e:
            raise BoardError(f"glab api {path} gave no full answer: {answer.out[-200:]}") from e

    def at(self, rest: str = "", **query: Any) -> str:
        path = f"projects/{quote(self.repo, safe='')}" + (f"/{rest}" if rest else "")
        return f"{path}?{urlencode(query)}" if query else path

    async def listed(self, rest: str, **query: Any) -> list[dict]:
        return await self.glab("GET", self.at(rest, per_page=100, **query), pages=True)

    async def account(self) -> dict:
        return await self.glab("GET", "user")

    async def login(self) -> str:
        return (await self.account())["username"]

    async def hosts(self) -> list[str]:
        # The code is not 0 when one of several sign-ins is wrong.
        [answer] = await self.ask(["glab", "auth", "status", "--all", "--output", "json"])
        try:
            found = json.loads(answer.out)["hosts"]
        except (ValueError, KeyError) as e:
            raise BoardError(
                "The GitLab CLI on the board's machine is too old: update `glab`."
            ) from e
        return [
            f"http://{host['host']}" if host.get("api_protocol") == "http" else host["host"]
            for host in found
            if host.get("state") != "error"
        ]

    async def search(self, query: str, everywhere: bool) -> list[dict]:
        form = {"archived": "false", "order_by": "last_activity_at", "per_page": 30}
        if query.strip():
            form["search"] = query.strip()
        if not everywhere or not query.strip():
            form["membership"] = "true"
        return [
            {
                "repo": repo["path_with_namespace"],
                "description": repo.get("description") or "",
                "default_branch": repo.get("default_branch") or "",
                "private": repo.get("visibility") == "private",
                "open_issues": repo.get("open_issues_count", 0),
            }
            for repo in await self.glab("GET", f"projects?{urlencode(form)}")
        ]

    # Issues

    async def _issue(self, raw: dict, links: dict[int, tuple[int, int | None]]) -> Issue:
        if "iid" not in raw:
            raise self.not_an_issue()
        blocked, parent = links.get(raw["iid"], (0, None))
        return Issue(
            number=raw["iid"],
            title=raw["title"],
            body=raw["description"] or "",
            state="closed" if raw["state"] == "closed" else "open",
            url=raw["web_url"],
            labels=raw["labels"],
            mine=await self.me() in [person["username"].lower() for person in raw["assignees"]],
            updated=raw["updated_at"],
            blocked=blocked,
            parent=parent,
            # An import can show the person who did it as the author.
            author="" if raw.get("imported") else (raw.get("author") or {}).get("username") or "",
        )

    async def _links(self, number: Ticket | None = None) -> dict[int, tuple[int, int | None]]:
        """How many open issues block each one, and its parent in this project. A GitLab without
        blocking issues has no such count."""
        fields = "blockedByCount"
        try:
            return await self._read_links(fields, number)
        except BoardError as e:
            # Nothing else may pass: an agent would start on an issue that is blocked.
            if not re.search(r"blockedByCount.*doesn't exist", str(e), re.S):
                raise
        return await self._read_links("__typename", number)

    async def _read_links(self, fields: str, number: Ticket | None) -> dict:
        found, after = {}, None
        query = LINKS % ("state: opened," if number is None else "", fields)
        iids = None if number is None else [str(number)]
        while True:
            variables = {"path": self.repo, "iids": iids, "after": after}
            answer = await self.glab("POST", "graphql", {"query": query, "variables": variables})
            if answer.get("errors"):
                raise BoardError(f"glab api graphql failed: {json.dumps(answer['errors'])[:1000]}")
            items = ((answer.get("data") or {}).get("project") or {}).get("workItems")
            if items is None:
                raise BoardError("GitLab did not say which issues are blocked.")
            for node in items["nodes"]:
                blocked, parent = 0, None
                for widget in node["widgets"]:
                    blocked = widget.get("blockedByCount") or blocked
                    above = widget.get("parent") or {}
                    there = (above.get("namespace") or {}).get("fullPath") or ""
                    if there.lower() == self.repo.lower():
                        parent = int(above["iid"])
                found[int(node["iid"])] = blocked, parent
            if not items["pageInfo"]["hasNextPage"]:
                return found
            after = items["pageInfo"]["endCursor"]

    async def open_issues(self) -> list[Issue]:
        found = await self.listed("issues", state="opened")
        links = await self._links() if found else {}
        return [await self._issue(raw, links) for raw in found]

    async def issue(self, number: Ticket) -> Issue:
        raw = await self.glab("GET", self.at(f"issues/{number}"))
        return await self._issue(raw, await self._links(number))

    async def _members(self) -> dict[str, int]:
        """The access level of each member. When GitLab does not say it, nobody but the owner is
        trusted."""
        if self._access is None:
            try:
                members = await self.listed("members/all")
            except BoardError as e:
                log.warning("Banjo: the members of %s are not known: %s", self.repo, e)
                members = []
            found: dict[str, int] = {}
            for member in members:
                name = member["username"].lower()
                found[name] = max(member["access_level"], found.get(name, 0))
            self._access = found
        return self._access

    async def _writers(self) -> set[str]:
        """Who can push."""
        return {name for name, level in (await self._members()).items() if level >= DEVELOPER}

    async def can_merge(self, login: str, branch: str) -> bool:
        """A protected branch can take merges only from maintainers, which is the default."""
        level = (await self._members()).get(login.lower(), 0)
        if not DEVELOPER <= level < MAINTAINER:
            return level >= MAINTAINER
        try:
            path = self.at(f"repository/branches/{quote(branch, safe='')}")
            found = await self.glab("GET", path)
        except BoardError as e:
            log.info("Banjo: nobody knows who can merge into %s: %s", branch, e)
            return False
        return found.get("protected") is False or found.get("developers_can_merge") is True

    async def comments(self, number: Ticket) -> list[Remark]:
        """Without the internal notes: not everybody who sees the issue can read those."""
        me = await self.me()
        found = await self.listed(f"issues/{number}/notes", sort="asc", order_by="created_at")
        notes = [n for n in found if not (n["system"] or n.get("internal"))]
        others = any(note["author"]["username"].lower() != me for note in notes)
        writers = {me} | (await self._writers() if others else set())
        return [
            Remark(
                id=note["id"],
                body=note["body"] or "",
                author=f"[{note['author']['username']}]({note['author']['web_url']}) on GitLab",
                mine=note["author"]["username"].lower() == me,
                trusted=note["author"]["username"].lower() in writers,
                created=note["created_at"],
                reply_to=note.get("in_reply_to_id"),
            )
            for note in notes
        ]

    async def change(self, number: Ticket, labels: list[str], state: str = "") -> None:
        """GitLab makes the labels that are not there."""
        form = {"labels": ",".join(labels)}
        if state:
            form["state_event"] = "close" if state == "closed" else "reopen"
        await self.glab("PUT", self.at(f"issues/{number}"), form)

    async def assign(self, number: Ticket, mine: bool) -> None:
        """Without a paid plan, an issue has one assignee: then another one stays."""
        me = (await self.account())["id"]
        raw = await self.glab("GET", self.at(f"issues/{number}"))
        ids = [person["id"] for person in raw["assignees"] if person["id"] != me]
        ids += [me] if mine else []
        await self.glab("PUT", self.at(f"issues/{number}"), {"assignee_ids": ids or [0]})

    async def labels(self) -> dict[str, str]:
        return {x["name"]: x.get("description") or "" for x in await self.listed("labels")}

    async def make_label(self, name: str, color: str, about: str) -> None:
        form = {"name": name, "color": f"#{color}", "description": about}
        await self.glab("POST", self.at("labels"), form)

    async def create(self, title: str, body: str, labels: list[str], mine: bool) -> int:
        form = {"title": title, "description": only_text(body), "labels": ",".join(labels)}
        if mine:
            form["assignee_ids"] = [(await self.account())["id"]]
        made = await self.glab("POST", self.at("issues"), form)
        if not (made or {}).get("iid"):
            raise BoardError("GitLab did not say which issue it made.")
        return made["iid"]

    async def block(self, number: Ticket, by: Ticket) -> None:
        form = {"target_project_id": self.repo, "target_issue_iid": by}
        form["link_type"] = "is_blocked_by"
        try:
            await self.glab("POST", self.at(f"issues/{number}/links"), form)
        except BoardError as e:
            raise BoardError(
                f"GitLab did not make it wait for #{by}. Blocking issues need a paid plan. {e}"
            ) from e

    async def say(self, number: Ticket, body: str) -> Ticket | None:
        form = {"body": only_text(body)}
        return (await self.glab("POST", self.at(f"issues/{number}/notes"), form))["id"]

    # Merge requests

    async def find_pull(self, branch: str) -> int | None:
        found = await self.listed("merge_requests", state="opened", source_branch=branch)
        # A fork can have a branch with this name.
        own = (x["iid"] for x in found if x["source_project_id"] == x["target_project_id"])
        return next(own, None)

    async def open_pull(self, branch: str, base: str, title: str, text: str) -> int:
        form = {"source_branch": branch, "target_branch": base, "title": title}
        form["description"] = only_text(text)
        made = await self.glab("POST", self.at("merge_requests"), form)
        if not (made or {}).get("iid"):
            raise BoardError("GitLab did not say which merge request it opened.")
        return made["iid"]

    async def pull(self, number: int) -> Pull:
        raw = await self.glab("GET", self.at(f"merge_requests/{number}"))
        return Pull(
            number=number,
            branch=raw["source_branch"],
            sha=raw["sha"] or "",
            base=raw["target_branch"],
            is_open=raw["state"] in ("opened", "locked"),  # locked: a merge is under way
            merged=raw["state"] == "merged",
            draft=bool(raw.get("draft")),
            title=raw["title"],
            body=raw["description"] or "",
        )

    async def open_pulls(self) -> list[Pull]:
        """A reviewer stays in the list after their review. Only their state says that they gave it. The
        author can be a reviewer, too: that is not a request of another person."""
        me, found, writers = await self.me(), [], None
        for raw in await self.listed("merge_requests", state="opened"):
            author = raw["author"]["username"].lower()
            pull = Pull(number=raw["iid"], sha=raw["sha"] or "", draft=bool(raw.get("draft")))
            names = [person["username"].lower() for person in raw.get("reviewers") or []]
            if me in names and author != me:
                pull.asked = any(
                    reviewer["user"]["username"].lower() == me
                    and reviewer["state"] in NO_REVIEW_YET
                    for reviewer in await self.listed(f"merge_requests/{pull.number}/reviewers")
                )
            if pull.asked:
                writers = await self._writers() if writers is None else writers
                pull.trusted = author in writers
            found.append(pull)
        return found

    async def pipeline(self, pull: Pull) -> dict | None:
        """The pipeline of the last commit. After a push, GitLab can still show the one before."""
        raw = await self.glab("GET", self.at(f"merge_requests/{pull.number}"))
        found = raw.get("head_pipeline")
        if not found or found["sha"] == pull.sha:
            return found
        # It can run on the result of the merge, which is a commit on top of this one.
        commit = await self.glab("GET", self.at(f"repository/commits/{found['sha']}"))
        return found if pull.sha in (commit.get("parent_ids") or []) else None

    async def failed_jobs(self, pipeline: dict) -> list[dict]:
        """The jobs that made it fail. None, when its configuration is wrong, for example."""
        jobs = await self.listed(f"pipelines/{pipeline['id']}/jobs", **{"scope[]": "failed"})
        return [job for job in jobs if not job.get("allow_failure")] or [
            {"name": "pipeline", "web_url": pipeline.get("web_url")}
        ]

    async def checks(self, pull: Pull) -> list[dict[str, str]]:
        pipeline = await self.pipeline(pull)
        if not pipeline:
            return []
        state = PIPELINES.get(pipeline["status"], "running")
        if state == "failed":
            jobs = await self.failed_jobs(pipeline)
            return [check_entry(job["name"], job.get("web_url"), state) for job in jobs]
        waits = pipeline["status"] in ("manual", "skipped")  # nothing more comes by itself
        return [check_entry("pipeline", pipeline.get("web_url"), "passed" if waits else state)]

    async def ci(self, pull: Pull) -> tuple[str, list[str]]:
        pipeline = await self.pipeline(pull)
        state = PIPELINES.get(pipeline["status"], "running") if pipeline else "skipped"
        if state == "failed":
            names = {job["name"] for job in await self.failed_jobs(pipeline)}
            return "failed", sorted(names)
        return ("none" if state == "skipped" else state), []

    async def _notes_since(self, pull: Pull) -> tuple[list[dict], list[dict]]:
        """The notes on the merge request, and those of them from after its last push."""
        found = await self.listed(
            f"merge_requests/{pull.number}/notes", sort="asc", order_by="created_at"
        )
        notes = [note for note in found if not note.get("internal")]
        versions = await self.listed(f"merge_requests/{pull.number}/versions")
        pushed = [v["created_at"] for v in versions if v["head_commit_sha"] == pull.sha]
        if not pushed:
            return notes, []
        since = min(map(moment, pushed))
        return notes, [note for note in notes if moment(note["created_at"]) >= since]

    async def reviews(self, pull: Pull) -> list[Review]:
        """GitLab does not say which commit a reviewer saw. So their request is about the last commit
        when they made it after the last push."""
        asked = [
            reviewer["user"]
            for reviewer in await self.listed(f"merge_requests/{pull.number}/reviewers")
            if reviewer["state"] == "requested_changes"
        ]
        if not asked:
            return []
        notes, later = await self._notes_since(pull)
        writers = await self._writers()
        page = f"{self.server}/{self.repo}/-/merge_requests/{pull.number}"

        def requests(among: list[dict], name: str) -> list[dict]:
            theirs = [note for note in among if note["author"]["username"] == name]
            return [n for n in theirs if n["system"] and "requested changes" in n["body"]]

        found = []
        for user in asked:
            name = user["username"]
            said = [n for n in later if n["author"]["username"] == name and not n["system"]]
            # An older GitLab writes no note about the request itself.
            now = requests(later, name) if requests(notes, name) else said
            general = [n["body"] for n in said if not n.get("position")]
            found.append(
                Review(
                    id=user["id"],
                    author=name,
                    trusted=name.lower() in writers,
                    sha=pull.sha if now else "",
                    url=f"{page}#note_{now[-1]['id']}" if now else page,
                    body="\n\n".join(general) if now else "",
                )
            )
        return found

    async def line_remarks(self, pull: Pull, reviews: list[Review]) -> dict[int, list[LineRemark]]:
        ids = {review.author: review.id for review in reviews}
        found: dict[int, list[LineRemark]] = {review.id: [] for review in reviews}
        for note in (await self._notes_since(pull))[1]:
            place, id = note.get("position"), ids.get(note["author"]["username"])
            if place and id and not note["system"] and not note.get("resolved"):
                path = place.get("new_path") or place.get("old_path") or ""
                line = place.get("new_line") or place.get("old_line")
                found[id].append(LineRemark(path=path, line=line, body=note["body"] or ""))
        return found

    async def files(self, pull: Pull) -> list[str]:
        found = await self.listed(f"merge_requests/{pull.number}/diffs")
        return list(dict.fromkeys(f[key] for f in found for key in ("new_path", "old_path")))

    async def changes_ci(self, files: list[str]) -> bool:
        """The configuration can have any name, and can include other files of the project."""
        own = (await self.glab("GET", self.at())).get("ci_config_path") or ".gitlab-ci.yml"
        names = (own.partition("@")[0], ".gitlab-ci.yml")
        yaml = [file for file in files if file.endswith((".yml", ".yaml"))]
        parts = (".gitlab/", "ci/", ".ci/")
        return any(
            file in names or "gitlab-ci" in file or any(f"/{part}" in f"/{file}" for part in parts)
            for file in yaml
        )

    async def merge(self, pull: Pull) -> None:
        project = await self.glab("GET", self.at())
        form = {"sha": pull.sha, "squash": project.get("squash_option") != "never"}
        await self.glab("PUT", self.at(f"merge_requests/{pull.number}/merge"), form)

    # Webhooks

    async def hooks(self) -> list[Hook]:
        found = []
        for raw in await self.listed("hooks"):
            status = raw.get("alert_status")  # not executable after some deliveries that failed
            works = None if status in (None, "executable") else False
            events = [event for event in GITLAB_EVENTS if raw.get(f"{event}_events")]
            found.append(Hook(id=raw["id"], url=raw["url"], works=works, events=events))
        return found

    async def add_hook(self, url: str, secret: str) -> None:
        form = {"url": url, "token": secret, "enable_ssl_verification": True, "push_events": False}
        form |= {f"{event}_events": True for event in GITLAB_EVENTS}
        made = await self.glab("POST", self.at("hooks"), form)
        with suppress(BoardError):  # GitLab sends nothing by itself before the first change
            await self.glab("POST", self.at(f"hooks/{made['id']}/test/push_events"))

    async def renew_hook(self, hook: Hook) -> None:
        """With the same address, the webhook keeps its token."""
        if missing := [event for event in GITLAB_EVENTS if event not in hook.events]:
            form = {"url": hook.url} | {f"{event}_events": True for event in missing}
            await self.glab("PUT", self.at(f"hooks/{hook.id}"), form)

    async def remove_hook(self, id: int) -> None:
        await self.glab("DELETE", self.at(f"hooks/{id}"))
