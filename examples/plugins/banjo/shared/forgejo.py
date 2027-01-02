# A repository on Forgejo, such as on Codeberg, through `tea api` on the board's machine. Gitea has the
# same API. `tea` is its command-line tool, and works with both. Forgejo's own tool `fj` prints only text
# for people.

from __future__ import annotations

import asyncio
import json
import re
from contextlib import suppress
from typing import Any
from urllib.parse import quote, urlencode, urljoin, urlsplit

from shared.boards import NEW_IN, BoardError, Issue, Ticket
from shared.forge import Answer, Forge, Hook, LineRemark, Pull, Remark, Review, check_entry

WRITERS = ("owner", "admin", "write")
COMMIT_STATES = {
    "success": "passed",
    "pending": "running",
    "skipped": "skipped",
    "warning": "skipped",
}
FORGEJO_EVENTS = [  # an older server leaves out those that it does not know
    "issues",
    "issue_comment",
    "pull_request",
    "pull_request_review",
    "action_run_success",
    "action_run_failure",
    "action_run_recover",
]
AT_ONCE = 50  # requests in one command
MERGES = {  # a way to merge, and the setting of the repository that allows it. The first one counts.
    "squash": "allow_squash_merge",
    "merge": "allow_merge_commits",
    "rebase": "allow_rebase",
    "rebase-merge": "allow_rebase_explicit",
    "fast-forward-only": "allow_fast_forward_only_merge",
}
MANY = 30  # the shortest page that a server gives for a list with more items
MERGE_TRIES = 5  # one each second, while the server still checks whether it can merge


def commit_state(raw: dict) -> str:
    """Forgejo Actions calls a skipped job a success: only the description says that it did not run."""
    if raw["status"] == "success" and raw.get("description") == "Has been skipped":
        return "skipped"
    return COMMIT_STATES.get(raw["status"], "failed")


def login_of(user: dict | None) -> str:
    """Without its case. A user who was deleted is a ghost, and a team is no user."""
    return ((user or {}).get("login") or "ghost").lower()


class Forgejo(Forge):
    key = "forgejo"
    sign_in = "to the server with `tea login add` there."
    ci_files = (".forgejo/", ".gitea/", ".github/workflows/", ".github/actions/", ".woodpecker")

    _name = ""
    _ids: dict[str, int] | None = None

    async def logins(self) -> list[dict]:
        [answer] = await self.ask(["tea", "login", "list", "--output", "json"])
        try:
            return json.loads(answer.out or "[]") or []
        except ValueError as e:
            raise BoardError("The Forgejo CLI on the board's machine gave no list.") from e

    async def name(self) -> str:
        """The name that `tea` has for its sign-in to this server."""
        if not self._name:

            def server(url: str) -> Any:
                return urlsplit(url if "://" in url else f"//{url}")

            here = server(self.host)
            there = [(x["name"], server(x["url"])) for x in await self.logins()]
            same = [x for x in there if x[1].hostname == here.hostname]
            exact = [x for x in same if x[1].netloc == here.netloc]
            if not same:
                raise self.unusable(f"is not signed in to {here.netloc}")
            self._name = (exact or same)[0][0]
        return self._name

    async def asked(self, method: str, paths: list[str], body: Any = None) -> list[Answer]:
        """What the server answers to these requests. `tea` ends well whatever that is: only the status
        line, which it prints with `-i`, says whether it worked."""
        start = ["tea", "api", "-i", "--login", await self.name(), "-X", method]
        data = ["-d", "@-"] if body is not None else []
        answers = await self.ask(*([*start, path, *data] for path in paths), body=body)
        for path, answer in zip(paths, answers, strict=False):
            status = re.search(r"^HTTP/\S+ (\d{3})", answer.said, re.M)
            if answer.code == 0 and status and int(status[1]) < 400:
                continue
            if status and status[1] == "401":
                raise self.unusable("is not signed in")
            why = f"{status[0]} {answer.out}" if status else answer.said or answer.out
            if "No help topic for" in why or "unknown command" in why:
                why = f"it is too old, update `tea`. {why}"
            raise BoardError(f"tea api {method} {path} failed: {why[-1000:]}")
        return answers

    def parsed(self, answer: Answer) -> Any:
        try:
            return json.loads(answer.out) if answer.out.strip() else None
        except ValueError as e:
            raise BoardError(f"tea api gave no full answer: {answer.out[-200:]}") from e

    async def tea(self, method: str, path: str, body: Any = None) -> Any:
        return self.parsed((await self.asked(method, [path], body))[0])

    def at(self, rest: str = "", **query: Any) -> str:
        path = f"repos/{self.repo}" + (f"/{rest}" if rest else "")
        return f"{path}?{urlencode(query)}" if query else path

    async def listed(self, rest: str, **query: Any) -> list[dict]:
        """The items of all pages of a list of the repository."""
        return await self.all_of(self.at(rest), **query)

    async def all_of(self, path: str, key: str = "", **query: Any) -> list[dict]:
        """The items of all pages, which can be under a key of the answer. The server decides how long a
        page can be. Only some lists have a link to the next page, but all say in a header how many items
        there are. A total in the answer itself counts only that page."""
        found, page = [], 1
        while True:
            query |= {"limit": 50, "page": page}
            [answer] = await self.asked("GET", [f"{path}?{urlencode(query)}"])
            items = self.parsed(answer)
            some = (items.get(key) if key else items) or []
            found += some
            total = re.search(r"^X-Total-Count: *(\d+)", answer.said, re.M | re.I)
            if not some or (total and len(found) >= int(total[1])):
                return found
            page += 1

    async def login(self) -> str:
        return (await self.tea("GET", "user"))["login"]

    async def hosts(self) -> list[str]:
        """As Board.host has them: with the scheme only for http."""
        return [x["url"].rstrip("/").removeprefix("https://") for x in await self.logins()]

    async def search(self, query: str, everywhere: bool) -> list[dict]:
        form = {"archived": "false", "sort": "updated", "order": "desc", "limit": 30}
        if query.strip():
            form["q"] = query.strip()
        if not everywhere or not query.strip():
            form["uid"] = (await self.tea("GET", "user"))["id"]
        return [
            {
                "repo": repo["full_name"],
                "description": repo.get("description") or "",
                "default_branch": repo.get("default_branch") or "",
                "private": bool(repo.get("private")),
                "open_issues": repo.get("open_issues_count", 0),
            }
            for repo in (await self.tea("GET", f"repos/search?{urlencode(form)}"))["data"]
        ]

    # Issues

    async def _issue(self, raw: dict) -> Issue:
        if "number" not in (raw or {}):
            raise self.not_an_issue()
        people = [person["login"].lower() for person in raw.get("assignees") or []]
        return Issue(
            number=raw["number"],
            title=raw["title"],
            body=raw["body"] or "",
            state=raw["state"],
            url=raw["html_url"],
            labels=[label["name"] for label in raw.get("labels") or []],
            mine=await self.me() in people,
            updated=raw["updated_at"],
            # An imported issue has the person who imported it as its user.
            author="" if raw.get("original_author") else (raw.get("user") or {}).get("login") or "",
        )

    async def _with_blockers(self, issues: list[Issue]) -> list[Issue]:
        """A list does not say which issues are blocked, so each one that could start is asked. They go
        together in one command."""
        asks = [i for i in issues if i.state == "open" and i.own_column in NEW_IN]
        if not asks:
            return issues
        repo = await self.tea("GET", self.at())
        if not (repo.get("internal_tracker") or {}).get("enable_issue_dependencies", True):
            return issues
        for start in range(0, len(asks), AT_ONCE):
            some = asks[start : start + AT_ONCE]
            paths = [self.at(f"issues/{issue.number}/dependencies", limit=50) for issue in some]
            for issue, answer in zip(some, await self.asked("GET", paths), strict=True):
                others = self.parsed(answer) or []
                if len(others) >= MANY:  # this list does not say whether there are more
                    others = await self.listed(f"issues/{issue.number}/dependencies")
                issue.blocked = sum(other["state"] == "open" for other in others)
        return issues

    async def open_issues(self) -> list[Issue]:
        found = await self.listed("issues", state="open", type="issues")
        return await self._with_blockers([await self._issue(raw) for raw in found])

    async def issue(self, number: Ticket) -> Issue:
        found = await self._issue(await self.tea("GET", self.at(f"issues/{number}")))
        return (await self._with_blockers([found]))[0]

    async def _can_write(self, names: set[str]) -> set[str]:
        """Those who can push. The server tells that only to an admin of the repository. When it does not
        say it, nobody but the owner of the board is trusted."""
        found = {await self.me()} & names
        for name in sorted(names - found):
            with suppress(BoardError):
                path = self.at(f"collaborators/{quote(name, safe='')}/permission")
                if (await self.tea("GET", path))["permission"] in WRITERS:
                    found.add(name)
        return found

    async def can_merge(self, login: str, branch: str) -> bool:
        return login.lower() in await self._can_write({login.lower()})

    async def comments(self, number: Ticket) -> list[Remark]:
        me = await self.me()
        found = await self.tea("GET", self.at(f"issues/{number}/comments"))  # it has no pages
        people = [(raw.get("user") or {}).get("login") or "ghost" for raw in found]
        writers = await self._can_write({login.lower() for login in people})
        return [
            Remark(
                id=raw["id"],
                body=raw["body"] or "",
                author=f"[{login}]({raw['user']['html_url']}) on Forgejo" if raw["user"] else login,
                mine=login.lower() == me,
                trusted=login.lower() in writers,
                created=raw["created_at"],
                reply_to=raw.get("in_reply_to_id"),
            )
            for raw, login in zip(found, people, strict=True)
        ]

    async def _labels(self) -> list[dict]:
        """Those of the repository, and of its organization."""
        found = await self.listed("labels")
        with suppress(BoardError):  # its owner is a person
            path = f"orgs/{quote(self.repo.split('/')[0], safe='')}/labels"
            found += await self.all_of(path)
        return found

    async def _label_ids(self, names: list[str]) -> list[int]:
        """Labels that are not there are made: the server leaves them out without a word."""
        if self._ids is None:
            self._ids = {x["name"].lower(): x["id"] for x in reversed(await self._labels())}
        for name in names:
            if name.lower() not in self._ids:
                await self.make_label(name, "ededed", "")
        return [self._ids[name.lower()] for name in names]

    async def labels(self) -> dict[str, str]:
        return {x["name"]: x.get("description") or "" for x in reversed(await self._labels())}

    async def make_label(self, name: str, color: str, about: str) -> None:
        form = {"name": name, "color": f"#{color}", "description": about}
        made = await self.tea("POST", self.at("labels"), form)
        if self._ids is not None:
            self._ids[name.lower()] = made["id"]

    async def change(self, number: Ticket, labels: list[str], state: str = "") -> None:
        """Two requests. The state comes first when the issue closes: it is done then, whatever labels it
        has. An issue that others block cannot be closed."""
        ids = await self._label_ids(labels)
        if state == "closed":
            await self.tea("PATCH", self.at(f"issues/{number}"), {"state": state})
        await self.tea("PUT", self.at(f"issues/{number}/labels"), {"labels": ids})
        if state == "open":
            await self.tea("PATCH", self.at(f"issues/{number}"), {"state": state})

    async def assign(self, number: Ticket, mine: bool) -> None:
        me, raw = await self.me(), await self.tea("GET", self.at(f"issues/{number}"))
        names = [person["login"] for person in raw.get("assignees") or []]
        names = [name for name in names if name.lower() != me] + ([me] if mine else [])
        await self.tea("PATCH", self.at(f"issues/{number}"), {"assignees": names})

    async def create(self, title: str, body: str, labels: list[str], mine: bool) -> int:
        form = {"title": title, "body": body, "labels": await self._label_ids(labels)}
        form["assignees"] = [await self.me()] if mine else []
        made = await self.tea("POST", self.at("issues"), form)
        if not (made or {}).get("number"):
            raise BoardError("Forgejo did not say which issue it made.")
        return made["number"]

    async def block(self, number: Ticket, by: Ticket) -> None:
        owner, name = self.repo.split("/")
        form = {"owner": owner, "repo": name, "index": by}
        await self.tea("POST", self.at(f"issues/{number}/dependencies"), form)

    async def say(self, number: Ticket, body: str) -> Ticket | None:
        made = await self.tea("POST", self.at(f"issues/{number}/comments"), {"body": body})
        return (made or {}).get("id")

    # Pull requests

    async def find_pull(self, branch: str) -> int | None:
        for raw in await self.listed("pulls", state="open"):
            # A fork can have a branch with this name.
            own = raw["head"].get("repo_id") == raw["base"].get("repo_id")
            if own and raw["head"]["ref"] == branch:
                return raw["number"]
        return None

    async def open_pull(self, branch: str, base: str, title: str, text: str) -> int:
        form = {"head": branch, "base": base, "title": title, "body": text}
        made = await self.tea("POST", self.at("pulls"), form)
        if not (made or {}).get("number"):
            raise BoardError("Forgejo did not say which pull request it opened.")
        return made["number"]

    async def pull(self, number: int) -> Pull:
        raw = await self.tea("GET", self.at(f"pulls/{number}"))
        return Pull(
            number=number,
            branch=raw["head"]["ref"],
            sha=raw["head"]["sha"],
            base=raw["base"]["ref"],
            is_open=raw["state"] == "open",
            merged=bool(raw["merged"]),
            draft=bool(raw.get("draft")),
            title=raw["title"],
            body=raw["body"] or "",
        )

    async def open_pulls(self) -> list[Pull]:
        """The list of reviewers also has those who approved or asked for changes. A request without an
        answer is in the list of reviews, and a review of any kind removes it from there."""
        me, found = await self.me(), []
        for raw in await self.listed("pulls", state="open"):
            pull = Pull(number=raw["number"], sha=raw["head"]["sha"], draft=bool(raw.get("draft")))
            if me in [login_of(person) for person in raw.get("requested_reviewers") or []]:
                pull.asked = any(
                    review["state"] == "REQUEST_REVIEW" and login_of(review.get("user")) == me
                    for review in await self.listed(f"pulls/{pull.number}/reviews")
                )
            if pull.asked:
                author = login_of(raw.get("user"))
                pull.trusted = author in await self._can_write({author})
            found.append(pull)
        return found

    async def _states(self, pull: Pull) -> list[tuple[dict, str]]:
        """The newest status of each check. Forgejo Actions makes one for each job."""
        found = await self.all_of(self.at(f"commits/{pull.sha}/status"), key="statuses")
        return [(raw, commit_state(raw)) for raw in found]

    async def checks(self, pull: Pull) -> list[dict[str, str]]:
        return [
            check_entry(
                raw["context"],
                urljoin(self.server, raw.get("target_url") or ""),
                "passed" if state == "skipped" else state,
            )
            for raw, state in await self._states(pull)
        ]

    async def ci(self, pull: Pull) -> tuple[str, list[str]]:
        found = await self._states(pull)
        if failed := sorted({raw["context"] for raw, state in found if state == "failed"}):
            return "failed", failed
        states = {state for _, state in found}
        return next((state for state in ("running", "passed") if state in states), "none"), []

    async def reviews(self, pull: Pull) -> list[Review]:
        last = {}
        for raw in await self.listed(f"pulls/{pull.number}/reviews"):
            if raw["state"] in ("APPROVED", "REQUEST_CHANGES"):
                last[((raw.get("user") or {}).get("login") or "ghost").lower()] = raw
        asked = {
            name: raw
            for name, raw in last.items()
            if raw["state"] == "REQUEST_CHANGES" and not raw.get("dismissed")
        }
        writers = await self._can_write(set(asked)) if asked else set()
        return [
            Review(
                id=raw["id"],
                author=(raw.get("user") or {}).get("login") or "ghost",
                trusted=name in writers,
                sha=raw["commit_id"] or "",
                url=raw["html_url"],
                body=raw["body"] or "",
            )
            for name, raw in asked.items()
        ]

    async def line_remarks(self, pull: Pull, reviews: list[Review]) -> dict[int, list[LineRemark]]:
        found = {}
        for review in reviews:
            path = self.at(f"pulls/{pull.number}/reviews/{review.id}/comments")
            found[review.id] = [
                LineRemark(
                    path=raw["path"],
                    line=raw.get("position") or raw.get("original_position") or None,
                    body=raw["body"] or "",
                )
                for raw in await self.tea("GET", path) or []
            ]
        return found

    async def files(self, pull: Pull) -> list[str]:
        found = await self.listed(f"pulls/{pull.number}/files")
        return [f[key] for f in found for key in ("filename", "previous_filename") if f.get(key)]

    async def merge(self, pull: Pull) -> None:
        """After each change of the base, the server checks again whether it can merge. Until then it
        refuses, with the same answer as for a conflict."""
        allowed = await self.tea("GET", self.at())
        how = next((way for way, setting in MERGES.items() if allowed.get(setting)), "merge")
        form = {"Do": how, "head_commit_id": pull.sha}
        for left in reversed(range(MERGE_TRIES)):
            try:
                await self.tea("POST", self.at(f"pulls/{pull.number}/merge"), form)
                return
            except BoardError as e:
                if "try again later" not in str(e):
                    raise
                if not left:
                    raise BoardError(f"It can have conflicts with {pull.base}. {e}") from e
            await asyncio.sleep(1)

    # Webhooks

    async def hooks(self) -> list[Hook]:
        """The API does not say whether the last delivery arrived."""
        return [
            Hook(
                id=raw["id"],
                url=(raw.get("config") or {}).get("url") or "",
                works=None if raw["active"] else False,
            )
            for raw in await self.listed("hooks")
        ]

    # There is no renew_hook: a PATCH cannot add the events of Actions. To connect again makes a new one.

    async def add_hook(self, url: str, secret: str) -> None:
        config = {"url": url, "content_type": "json", "secret": secret}
        # Gitea and Forgejo both know this type.
        form = {"type": "gitea", "active": True, "events": FORGEJO_EVENTS, "config": config}
        made = await self.tea("POST", self.at("hooks"), form)
        with suppress(BoardError):  # the server sends nothing by itself before the first change
            await self.tea("POST", self.at(f"hooks/{made['id']}/tests"))

    async def remove_hook(self, id: int) -> None:
        await self.tea("DELETE", self.at(f"hooks/{id}"))
