# A repository on GitHub, through `gh api` on the board's machine.

from __future__ import annotations

import json
import logging
import re
import shlex
from base64 import b64decode
from typing import Any
from urllib.parse import quote, urlencode

from shared.boards import BoardError, Issue, Ticket
from shared.forge import Forge, Hook, LineRemark, Pull, Remark, Review, check_entry
from shared.machine import Failed

log = logging.getLogger(__name__)

# What `gh api` prints: a marked line for each item of the answer. `gh` can print hints too, and a
# terminal has one output for all. In base64, a terminal changes nothing in the text of an issue.
MARK = "banjo:"
END = f"{MARK}end"  # after each page: without it, the answer is not all there
LINES = f'(if type == "array" then .[] else . end | "{MARK}" + (tojson | @base64)), "{END}"'

TRUSTED = ("OWNER", "MEMBER", "COLLABORATOR")
PASSED = ("success", "neutral", "skipped")
# Only these fields: what a check prints can be long, and can have text of anybody.
CHECKS = """.check_runs | map({name, status, conclusion, id, url: .html_url, app: .app.id})"""
OPEN = (
    "map({number, draft, author_association, head: .head.sha, "
    "reviewers: [.requested_reviewers[]?.login]})"
)
STATUSES = """.statuses | map({name: .context, state, url: .target_url})"""
GITHUB_EVENTS = [
    "issues",
    "issue_comment",
    "issue_dependencies",
    "sub_issues",
    "pull_request",
    "pull_request_review",
    "check_suite",
]


class GitHub(Forge):
    key = "github"
    sign_in = "to GitHub under Git accounts, in Open-WebUI's settings of that machine."
    ci_files = (".github/workflows/", ".github/actions/")

    async def gh(self, command: str, what: str, env: dict | None = None) -> str:
        try:
            return await self.run(command, what, env)
        except Failed as e:
            if e.code == 127:
                raise self.not_installed() from e
            if e.code == 4:
                raise self.unusable("is not signed in") from e
            raise

    async def read(self, path: str, pick: str = ".", **query: Any) -> list[dict]:
        """What GitHub's REST API has at this path: the items of a list, from all of its pages, or the
        one object. `pick` is a jq filter for each page."""
        if query:
            path += "?" + urlencode(query)
        pages = ["--paginate"] if "per_page" in query else []
        command = shlex.join(["gh", "api", *pages, path, "--jq", f"{pick} | {LINES}"])
        output = await self.gh(command, f"gh api {path}")
        lines = [line.strip() for line in output.splitlines()]
        if END not in lines:
            raise BoardError(f"gh api {path} gave no full answer: {output[-200:]}")
        items = [x for x in lines if x.startswith(MARK) and x != END]
        return [json.loads(b64decode(x[len(MARK) :])) for x in items]

    async def write(self, method: str, path: str, body: dict) -> str:
        """One change. Returns the page of what it changed. The body goes in through the environment,
        so that no text of an issue is ever part of a command."""
        request = shlex.join(["gh", "api", "-X", method, path, "--input", "-", "--jq", ".html_url"])
        return await self.gh(
            f'printf %s "$BANJO_BODY" | {request}',
            f"gh api {method} {path}",
            {"BANJO_BODY": json.dumps(body)},
        )

    def at(self, rest: str) -> str:
        return f"repos/{self.repo}/{rest}"

    async def login(self) -> str:
        return (await self.read("user"))[0]["login"]

    async def hosts(self) -> list[str]:
        await self.me()
        return [self.host]

    async def search(self, query: str, everywhere: bool) -> list[dict]:
        words = [query.strip()] if query.strip() else []
        if not everywhere or not words:
            words += [f"user:{await self.login()}", "fork:true"]
        order = {} if query.strip() else {"sort": "updated", "order": "desc"}
        # `page` and not `per_page`: one page is enough, and the most that a model can use.
        found = (await self.read("search/repositories", q=" ".join(words), page=1, **order))[0]
        return [
            {
                "repo": repo["full_name"],
                "description": repo.get("description") or "",
                "default_branch": repo.get("default_branch") or "",
                "private": bool(repo.get("private")),
                "open_issues": repo.get("open_issues_count", 0),
            }
            for repo in found["items"]
            if not repo.get("archived")  # its issues are read-only
        ]

    # Issues

    async def _issue(self, raw: dict) -> Issue:
        if "number" not in raw:
            raise self.not_an_issue()
        return Issue(
            number=raw["number"],
            title=raw["title"],
            body=raw["body"] or "",
            state=raw["state"],
            state_reason=raw["state_reason"] or "",
            url=raw["html_url"],
            labels=[label["name"] for label in raw["labels"]],
            mine=await self.me() in [person["login"].lower() for person in raw["assignees"]],
            updated=raw["updated_at"],
            blocked=(raw.get("issue_dependencies_summary") or {}).get("blocked_by") or 0,
            parent=self._parent(raw.get("parent_issue_url") or ""),
            author=(raw.get("user") or {}).get("login") or "",
        )

    def _parent(self, url: str) -> int | None:
        """The number of the parent, if that is an issue of this repository."""
        found = re.search(rf"/{re.escape(self.at('issues'))}/(\d+)$", url, re.IGNORECASE)
        return int(found[1]) if found else None

    async def open_issues(self) -> list[Issue]:
        found = await self.read(self.at("issues"), state="open", per_page=100)
        # GitHub lists pull requests as issues, too.
        return [await self._issue(raw) for raw in found if "pull_request" not in raw]

    async def issue(self, number: Ticket) -> Issue:
        return await self._issue((await self.read(self.at(f"issues/{number}")))[0])

    async def can_merge(self, login: str, branch: str) -> bool:
        """`author_association` does not say it: a member or a collaborator can have only read access."""
        try:
            path = self.at(f"collaborators/{quote(login, safe='')}/permission")
            return (await self.read(path))[0]["permission"] in ("admin", "write")
        except BoardError as e:  # no person, or the owner may not ask it
            log.info("Banjo: nobody knows if %s can merge into %s: %s", login, self.repo, e)
            return False

    async def comments(self, number: Ticket) -> list[Remark]:
        me = await self.me()
        remarks = []
        for raw in await self.read(self.at(f"issues/{number}/comments"), per_page=100):
            login = (raw.get("user") or {}).get("login") or "ghost"
            remarks.append(
                Remark(
                    id=raw["id"],
                    body=raw["body"] or "",
                    author=f"[{login}](https://github.com/{login}) on GitHub",
                    mine=login.lower() == me,
                    trusted=raw["author_association"] in TRUSTED,
                    created=raw["created_at"],
                    reply_to=raw.get("in_reply_to"),
                )
            )
        return remarks

    async def change(self, number: Ticket, labels: list[str], state: str = "") -> None:
        form: dict[str, Any] = {"labels": labels}
        if state:
            form |= {"state": state}
        if state == "closed":
            form |= {"state_reason": "completed"}
        await self.write("PATCH", self.at(f"issues/{number}"), form)

    async def assign(self, number: Ticket, mine: bool) -> None:
        form = {"assignees": [await self.me()]}
        await self.write("POST" if mine else "DELETE", self.at(f"issues/{number}/assignees"), form)

    async def labels(self) -> dict[str, str]:
        found = await self.read(self.at("labels"), per_page=100)
        return {label["name"]: label.get("description") or "" for label in found}

    async def make_label(self, name: str, color: str, about: str) -> None:
        form = {"name": name, "color": color, "description": about}
        await self.write("POST", self.at("labels"), form)

    async def create(self, title: str, body: str, labels: list[str], mine: bool) -> int:
        form = {"title": title, "body": body, "labels": labels}
        form["assignees"] = [await self.me()] if mine else []
        number = re.search(r"/issues/(\d+)", await self.write("POST", self.at("issues"), form))
        if not number:
            raise BoardError("GitHub did not say which issue it made.")
        return int(number[1])

    async def block(self, number: Ticket, by: Ticket) -> None:
        other = (await self.read(self.at(f"issues/{by}")))[0]
        form = {"issue_id": other["id"]}  # not its number
        await self.write("POST", self.at(f"issues/{number}/dependencies/blocked_by"), form)

    async def say(self, number: Ticket, body: str) -> Ticket | None:
        made = await self.write("POST", self.at(f"issues/{number}/comments"), {"body": body})
        found = re.search(r"#issuecomment-(\d+)", made)
        return int(found[1]) if found else None

    # Pull requests

    async def find_pull(self, branch: str) -> int | None:
        head = f"{self.repo.split('/')[0]}:{branch}"
        for pull in await self.read(self.at("pulls"), state="open", head=head):
            if pull["head"]["ref"] == branch:
                return pull["number"]
        return None

    async def open_pull(self, branch: str, base: str, title: str, text: str) -> int:
        form = {"title": title, "head": branch, "base": base, "body": text}
        # The answer is the new pull request's page.
        number = re.search(r"/pull/(\d+)", await self.write("POST", self.at("pulls"), form))
        if not number:
            raise BoardError("GitHub did not say which pull request it opened.")
        return int(number[1])

    async def pull(self, number: int) -> Pull:
        raw = (await self.read(self.at(f"pulls/{number}")))[0]
        head, base = raw.get("head") or {}, raw.get("base") or {}
        return Pull(
            number=number,
            branch=head.get("ref") or "",
            sha=head.get("sha") or "",
            base=base.get("ref") or "",
            is_open=raw.get("state") == "open",
            merged=bool(raw.get("merged")),
            draft=bool(raw.get("draft")),
            title=raw.get("title") or "",
            body=raw.get("body") or "",
        )

    async def open_pulls(self) -> list[Pull]:
        """A reviewer is in the list until they gave their review. Nobody can review their own."""
        found = await self.read(self.at("pulls"), OPEN, state="open", per_page=100)
        me = await self.me() if any(raw["reviewers"] for raw in found) else ""
        return [
            Pull(
                number=raw["number"],
                sha=raw["head"],
                draft=bool(raw["draft"]),
                trusted=raw["author_association"] in TRUSTED,
                asked=me in [login.lower() for login in raw["reviewers"]],
            )
            for raw in found
        ]

    async def more_checks_come(self, pull: Pull) -> bool:
        """A workflow that runs can have jobs that do not show as checks yet."""
        return (await self.ci(pull))[0] == "running"

    async def checks(self, pull: Pull) -> list[dict[str, str]]:
        """The checks, and the older commit statuses."""
        at = self.at(f"commits/{pull.sha}")
        runs = await self.read(f"{at}/check-runs", CHECKS, per_page=100)
        newest: dict[tuple, int] = {}
        for run in runs:
            key = run["app"], run["name"]
            newest[key] = max(run["id"], newest.get(key, 0))
        found = []
        for run in runs:
            if run["status"] != "completed":
                state = "running"
            elif run["conclusion"] in PASSED:
                state = "passed"
            elif run["conclusion"] == "cancelled" and run["id"] < newest[run["app"], run["name"]]:
                continue  # a newer run took its place
            else:
                state = "failed"
            found.append((run, state))
        for status in await self.read(f"{at}/status", STATUSES, per_page=100):
            state = {"success": "passed", "pending": "running"}.get(status["state"], "failed")
            found.append((status, state))
        return [check_entry(check["name"], check["url"], state) for check, state in found]

    async def ci(self, pull: Pull) -> tuple[str, list[str]]:
        """A workflow run covers the jobs that did not start yet."""

        async def listed(path: str, key: str, **query: str) -> list[dict]:
            pages = await self.read(self.at(path), per_page=100, **query)
            return [item for page in pages for item in page[key]]

        checks = await listed(f"commits/{pull.sha}/check-runs", "check_runs")
        # A newer run of a workflow replaces the older one, which can be cancelled.
        runs = await listed("actions/runs", "workflow_runs", head_sha=pull.sha)
        runs.sort(key=lambda run: run["id"])
        checks += {(run["workflow_id"], run["event"]): run for run in runs}.values()
        results = [
            (c["name"], c["conclusion"] if c["status"] == "completed" else None) for c in checks
        ]
        for status in await listed(f"commits/{pull.sha}/status", "statuses"):
            state = status["state"]
            results.append((status["context"], None if state == "pending" else state))
        if failed := sorted({name for name, result in results if result not in (None, *PASSED)}):
            return "failed", failed
        if any(result is None for _, result in results):
            return "running", []
        return ("passed" if any(result == "success" for _, result in results) else "none"), []

    async def reviews(self, pull: Pull) -> list[Review]:
        last = {}
        for raw in await self.read(self.at(f"pulls/{pull.number}/reviews"), per_page=100):
            if raw["state"] in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
                login = (raw.get("user") or {}).get("login") or "ghost"
                last[login.lower()] = login, raw
        return [
            Review(
                id=raw["id"],
                author=login,
                trusted=raw["author_association"] in TRUSTED,
                sha=raw["commit_id"] or "",
                url=raw["html_url"],
                body=raw["body"] or "",
            )
            for login, raw in last.values()
            if raw["state"] == "CHANGES_REQUESTED"
        ]

    async def line_remarks(self, pull: Pull, reviews: list[Review]) -> dict[int, list[LineRemark]]:
        found: dict[int, list[LineRemark]] = {review.id: [] for review in reviews}
        for raw in await self.read(self.at(f"pulls/{pull.number}/comments"), per_page=100):
            if (review := raw["pull_request_review_id"]) in found:
                line = raw.get("line") or raw.get("original_line")
                remark = LineRemark(path=raw["path"], line=line, body=raw["body"] or "")
                found[review].append(remark)
        return found

    async def files(self, pull: Pull) -> list[str]:
        found = await self.read(self.at(f"pulls/{pull.number}/files"), per_page=100)
        return [f[key] for f in found for key in ("filename", "previous_filename") if f.get(key)]

    async def merge(self, pull: Pull) -> None:
        allowed = (await self.read(f"repos/{self.repo}"))[0]
        kinds = {"squash": "allow_squash_merge", "merge": "allow_merge_commit"}
        method = next((kind for kind, key in kinds.items() if allowed.get(key)), "rebase")
        body = {"sha": pull.sha, "merge_method": method}
        await self.write("PUT", self.at(f"pulls/{pull.number}/merge"), body)

    # Webhooks

    async def hooks(self) -> list[Hook]:
        found = []
        for raw in await self.read(self.at("hooks"), per_page=100):
            # No code: GitHub forgets the last delivery after 30 days.
            code = (raw.get("last_response") or {}).get("code")
            works = False if not raw.get("active") else None if code is None else 200 <= code < 300
            url = raw["config"].get("url") or ""
            found.append(Hook(id=raw["id"], url=url, works=works, events=raw.get("events") or []))
        return found

    async def add_hook(self, url: str, secret: str) -> None:
        config = {"url": url, "content_type": "json", "secret": secret, "insecure_ssl": "0"}
        form = {"name": "web", "active": True, "events": GITHUB_EVENTS, "config": config}
        await self.write("POST", self.at("hooks"), form)

    async def remove_hook(self, id: int) -> None:
        await self.write("DELETE", self.at(f"hooks/{id}"), {})

    async def renew_hook(self, hook: Hook) -> None:
        if missing := [event for event in GITHUB_EVENTS if event not in hook.events]:
            form = {"events": [*hook.events, *missing]}
            await self.write("PATCH", self.at(f"hooks/{hook.id}"), form)
