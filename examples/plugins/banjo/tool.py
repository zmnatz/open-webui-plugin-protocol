# Every step of the workflow, as a tool: a user asks for one from a chat, and the schedule
# (events/schedule.py) calls the same ones.

from __future__ import annotations

import json
import logging
from collections import Counter
from typing import Any
from urllib.parse import unquote

from pydantic import ValidationError

from shared.boards import (
    COLUMNS,
    DATA_KEY,
    FORGES,
    NEW_IN,
    STATE_LABELS,
    Board,
    BoardError,
    JiraProject,
    Ticket,
    change_board,
    features_in,
    load_boards,
    now,
    ref,
    ticket,
)
from shared.cards import board_tasks, is_alive, new_cards, note, show_issue
from shared.cleanup import tidy
from shared.diagram import (
    IN_WORK,
    advice,
    architecture,
    change_map,
    note_files,
    read_map,
    show_map,
    tell_chats,
)
from shared.features import label_for
from shared.forges import forge_of, place_of, search_repos
from shared.homes import can_move, move_in
from shared.hooks import connect, disconnect
from shared.jira import Jira, server_for
from shared.limits import paused
from shared.machine import Machine
from shared.needs import needs_of, show_work
from shared.offers import answered
from shared.owner import owner_of
from shared.portal import dashboard_of, find_screens, refresh_dashboard, remove_from, show_on
from shared.reviewer import follow_requests, reviews_in
from shared.setup import create_board, refuse_same_query
from shared.steps import resume
from shared.sync import make_ticket, sync_board, sync_comments
from shared.tracker import check_stages, scope, tracker_of
from shared.triage import triage, triages
from shared.work import STOPPED, each, follow_pull, go_on, hand_over, recover, start, submit

log = logging.getLogger(__name__)

NO_DELIVERY = (
    "The webhook is there, but no delivery arrived, or the last one failed. The board reads the issues "
    "on its schedule. See Settings > Webhooks in the repository, and the recent deliveries there."
)


async def board_for(user, repo: str) -> Board:
    """The one board that `repo` means."""
    boards = await load_boards(user.id)
    found = [b for b in boards if repo.lower() in ("", b.repo.lower(), b.page.lower())]
    if len(found) != 1:
        # Two sites can have a repository with the same name.
        names = ", ".join(b.page if len(found) > 1 and repo else b.repo for b in boards) or "none"
        raise BoardError(f"Say which board with repo. Your boards: {names}.")
    return found[0]


async def as_owner(__user__: dict | None, repo: str, step) -> str:
    """The answer of `step(user, board)`, for the one board that `repo` means."""

    async def with_board(user):
        return await step(user, await board_for(user, repo))

    return await as_user(__user__, with_board)


async def as_user(__user__: dict | None, step) -> str:
    """The answer of `step(user)`, or the error that it raised."""
    user = await owner_of(__user__["id"]) if __user__ else None
    if user is None:
        return json.dumps({"error": "You need the permission to use automations."})
    try:
        return json.dumps(await step(user), ensure_ascii=False)
    except Exception as e:
        if not isinstance(e, BoardError):
            log.exception("Banjo: a step failed")
        return json.dumps({"error": str(e) or type(e).__name__}, ensure_ascii=False)


def columns(tasks: dict[Ticket, Any]) -> dict[str, int]:
    """How many tasks each column has."""
    return dict(Counter(task.status for task in tasks.values()))


async def card_of(board: Board, number: Ticket) -> Any:
    task = (await board_tasks(board.folder_id)).get(number)
    if task is None:
        raise BoardError(f"{ref(number)} has no task on the board of {board.repo}. Sync it first.")
    return task


def agent_machine(model: dict | None) -> str:
    """The machine of a coding agent's model, agent:<machine>:<provider>:<model>, or ""."""
    agent = ((model or {}).get("id") or "").split(":", 3)
    return unquote(agent[1]) if len(agent) == 4 and agent[0] == "agent" else ""


async def machine_for(user, model: dict | None, metadata: dict | None) -> str:
    """The machine of this chat. With an ordinary model, the one of a board will do."""
    machine = (metadata or {}).get("machine_id") or agent_machine(model)
    machine = machine or next((b.machine_id for b in await load_boards(user.id)), "")
    if not machine:
        raise BoardError("choose a machine or a coding agent for this chat first")
    return machine


def wrong(e: ValidationError) -> str:
    """What does not fit, for the model that gave it."""
    return "; ".join(": ".join([*map(str, p["loc"][:1]), p["msg"]]) for p in e.errors())


def check_forge(forge: str) -> None:
    if forge not in ("", *FORGES):
        raise BoardError(f"forge must be one of {', '.join(FORGES)}.")


class Tools:
    async def find_repos(
        self,
        query: str = "",
        everywhere: bool = False,
        forge: str = "",
        host: str = "",
        __user__: dict | None = None,
        __model__: dict | None = None,
        __metadata__: dict | None = None,
    ) -> str:
        """
        Search for the repository to make a board for, on GitHub, GitLab and Forgejo. It lists the
        user's own repositories, with the site, the default branch, and whether they have a board
        already. It uses the command-line tools that are signed in on this chat's machine: gh, glab
        and tea.

        :param query: Words from the name or the description. On GitHub, search qualifiers work, such as org:name. Leave out for the user's repositories that changed last.
        :param everywhere: Search the whole site, for a repository of an organization or of somebody else.
        :param forge: github, gitlab or forgejo, to search only there.
        :param host: The server to search, such as git.example.com.
        """
        from open_webui.models.users import Users

        user = await Users.get_user_by_id(__user__["id"]) if __user__ else None
        if user is None:
            return json.dumps({"error": "No user."})
        try:
            machine = await machine_for(user, __model__, __metadata__)
            check_forge(forge)
            found = await search_repos(user, machine, query, everywhere, forge, host)
            return json.dumps(found, ensure_ascii=False)
        except Exception as e:  # no tool is signed in, or the search refused the query
            return json.dumps({"error": f"No repository could be searched: {e}"})

    async def read_jira_stages(
        self,
        site: str = "",
        project: str = "",
        jql: str = "",
        __user__: dict | None = None,
        __model__: dict | None = None,
        __metadata__: dict | None = None,
    ) -> str:
        """
        The statuses that the issues of a project in Jira can have, before a board takes its
        issues from there. Without a project, it lists the projects. With a query, it also says how many
        open issues the query finds, and shows some. It changes nothing. It uses the sign-in to Jira that
        this chat's machine has. It works with Jira Cloud, and with Jira Data Center or Server on a server
        of a company.

        :param site: The address of Jira, such as owls.atlassian.net or jira.example.com/jira. Leave out to use the one that the machine has a sign-in for.
        :param project: The key of the project, such as OWL. Leave out to list the projects.
        :param jql: A query to try, as jira_jql in create_board.
        """

        async def step(user):
            machine = await machine_for(user, __model__, __metadata__)
            try:
                # Only for its checks of the two names: the stages are what the user decides next.
                named = JiraProject.model_construct(
                    site=JiraProject._site(await server_for(user, machine, site)),
                    key=JiraProject._key(project) if project else "",
                    jql=JiraProject._jql(jql) if jql else "",
                )
            except ValueError as e:
                raise BoardError(str(e)) from e
            jira = Jira(user, machine, named.site)
            if not named.key:
                return {
                    "site": named.site,
                    "projects": await jira.projects(),
                    "next": "Ask the user which one it is.",
                }
            found = {}
            if named.jql:
                query = f"{scope(named.key, named.jql)} AND statusCategory != Done"
                found["query"] = await jira.sample(query)
            return found | {
                "site": named.site,
                "project": named.key,
                "stages": await jira.statuses(named.key),
                "columns": [*STATE_LABELS, "done"],
                "next": "Ask the user which issues of the project are for this repository, and try the JQL "
                "query for them with jql. Ask which columns each status stands for. Show a table with your "
                "proposal, as the skill banjo says in references/jira.md. Each status needs at least one "
                "column, and each column a status.",
            }

        return await as_user(__user__, step)

    async def update_jira(
        self,
        jql: str = "",
        stages: list[dict] | None = None,
        labels: list[str] | None = None,
        repo: str = "",
        __user__: dict | None = None,
    ) -> str:
        """
        Change what a board takes from Jira: the query for its issues, the columns that the statuses
        stand for, or the labels of its new issues. What you leave out stays. Ask the user first. It
        changes nothing in Jira, but tasks can come or move, and an agent can start on a ready issue that
        the new query finds. The task of an issue that the new query leaves out stays, and no agent
        starts on it.

        :param jql: The new query, as jira_jql in create_board.
        :param stages: The whole new table, as jira_stages in create_board.
        :param labels: The labels that each new issue of the board gets, as jira_labels in create_board.
        :param repo: The board's repository, as owner/name. Needed only with more than one board.
        """

        async def step(user, board):
            if not board.jira:
                raise BoardError(f"The board of {board.repo} does not have its issues in Jira.")
            change = {"stages": stages, "labels": labels, "jql": jql or None}
            change = {key: value for key, value in change.items() if value is not None}
            if not change:
                raise BoardError("Say what changes: jql, stages or labels.")
            try:
                new = JiraProject(**board.jira.model_dump() | change)
            except ValidationError as e:
                raise BoardError(wrong(e)) from e
            await refuse_same_query(user, new, board.folder_id)
            await check_stages(user, board.machine_id, new)
            changed = board.model_copy(update={"jira": new})
            await tracker_of(user, changed).open_issues()  # Jira says what is wrong with a query
            await change_board(user.id, board.folder_id, jira=new)
            await sync_board(user, changed)
            await show_work(user, board.folder_id)
            return {"columns": columns(await board_tasks(board.folder_id))}

        return await as_owner(__user__, repo, step)

    async def create_board(
        self,
        repo: str,
        directory: str,
        base: str,
        parts: list[dict],
        connections: list[dict],
        agent_model: str = "",
        only_assigned_to_me: bool = True,
        folder: str = "",
        tracker: str = "",
        jira_site: str = "",
        jira_project: str = "",
        jira_jql: str = "",
        jira_labels: list[str] | None = None,
        jira_stages: list[dict] | None = None,
        forge: str = "",
        host: str = "",
        __user__: dict | None = None,
        __model__: dict | None = None,
    ) -> str:
        """
        Make a board for a repository on GitHub, GitLab or Forgejo: a folder whose task columns are the
        issue labels, with the repository's architecture diagram on a canvas in it. Read the code for the diagram first.
        From then on, an agent works each issue that the user labels ready-for-agent, on their
        machine, and opens a pull request. So confirm the arguments with the user first.

        :param repo: The repository, as owner/name, and on GitLab also as group/subgroup/name.
        :param directory: The absolute path of the repository's checkout on the user's machine.
        :param base: The branch that work starts from and pull requests go into. The repository's own instructions can name another one than its default branch.
        :param parts: The diagram's 4 to 15 parts, each {"id": "engine", "name": "Game engine", "about": "Runs a round and keeps the score", "paths": ["src/game/engine.ts", "src/game/"], "area": "Game", "shape": "rectangle"}, as in map_architecture.
        :param connections: The arrows between parts, each {"from": "app", "to": "engine", "label": "starts a round", "dashed": false}, as in map_architecture.
        :param agent_model: The coding agent's model id, such as agent:<machine>:claude-code:<model>. Leave out in a chat with a coding agent, to use that one.
        :param only_assigned_to_me: Only pull and work issues in the user's scope: created by the user, assigned to the user, or named by a pull request on which the user is a requested reviewer. Off, pull and work every issue.
        :param folder: The name or the id of a folder of the user's to turn into the board, instead of a new one. Its chats, tasks and files stay. Its columns become the issue labels, and its tasks move to the closest one.
        :param tracker: Only when the repository's own instructions say that its issues are not on the site of the repository: the absolute path of the command that reaches them, which you wrote as the skill banjo says. Leave out for the site's own issues, and for Jira when the valve JIRA_ISSUES is on.
        :param jira_site: Only when the issues are in Jira: its address, such as owls.atlassian.net, or jira.example.com/jira for a server of a company. Leave out to use the one that the machine has a sign-in for. Pull requests stay on the repository's site.
        :param jira_project: The key of the project in Jira, such as OWL.
        :param jira_jql: The JQL query that the user confirmed, for the issues of the project that the board has, such as component = "web" or labels = web. The board adds the project and the open statuses itself. No ORDER BY. For all issues of the project, give project = OWL.
        :param jira_labels: Labels that each new issue of the board gets, so that the query finds it, such as ["web"] for labels = web.
        :param jira_stages: The table that the user confirmed: each status of read_jira_stages with the columns that it stands for, such as [{"status": "To Do", "columns": ["needs-triage", "needs-info", "ready-for-agent", "ready-for-human"]}, {"status": "In Progress", "columns": ["in-progress"]}, {"status": "In Review", "columns": ["in-review"]}, {"status": "Done", "columns": ["done", "wontfix"]}]. Each column must be there. When two statuses have the same column, the board moves issues to the first one.
        :param forge: github, gitlab or forgejo, if the repository's own instructions or the user say it. Leave out to find it out from the checkout's origin and the command-line tools on the machine. Gitea counts as forgejo.
        :param host: The server, such as git.example.com, if it is not github.com, gitlab.com or codeberg.org. Leave out to take the one of the checkout's origin.
        """
        from open_webui.models.users import Users

        user = await Users.get_user_by_id(__user__["id"]) if __user__ else None
        if user is None:
            return json.dumps({"error": "No user."})
        model = agent_model or (__model__ or {}).get("id") or ""
        machine = agent_machine({"id": model})
        if not machine:
            return json.dumps({"error": "agent_model must be the id of a coding agent's model."})
        try:
            check_forge(forge)
            jira = None
            if jira_site or jira_project or jira_jql or jira_stages:
                jira = JiraProject(
                    site=await server_for(user, machine, jira_site),
                    key=jira_project,
                    jql=jira_jql,
                    labels=jira_labels or [],
                    stages=jira_stages or [],
                )
            forge, host = await place_of(user, machine, directory, forge, host)
            wanted = Board(
                repo=repo,
                forge=forge,
                host="" if host == FORGES[forge].home else host,
                directory=directory,
                base=base,
                tracker=tracker,
                jira=jira,
                machine_id=machine,
                model=model,
                only_mine=only_assigned_to_me,
            )
            read = []

            async def check():
                read.extend(await read_map(user, wanted, parts, connections))

            board = await create_board(user, wanted, folder, check)
        except ValidationError as e:
            return json.dumps({"error": wrong(e)})
        except (BoardError, ValueError) as e:
            return json.dumps({"error": str(e)})
        await refresh_dashboard(user)  # it shows all boards
        made = {
            "folder": f"/folders/{board.folder_id}",
            "next": "Open the folder's Tasks, and choose Board under Display options.",
        }
        try:
            made |= await show_map(user, board, *read) | advice(*read[:2])
        except Exception as e:  # the board is there and works: say what is missing
            log.warning("Banjo: no diagram for %s", board.repo, exc_info=True)
            made["diagram_failed"] = f"{e}. Draw it with map_architecture."
        return json.dumps(made)

    async def map_architecture(
        self,
        parts: list[dict],
        connections: list[dict],
        repo: str = "",
        __user__: dict | None = None,
    ) -> str:
        """
        Draw a board's repository as an architecture diagram, on a canvas in the board's folder.
        From then on the diagram shows each ticket in work on the parts whose files it changes, and
        drops it when it is done. Read the code first. Calling it again draws the diagram anew. The
        answer lists files that no part has: add them, unless they are not part of the system. When
        it has `make_it_clearer`, do what that says and draw again. The plugin chooses the places and
        the paths of the arrows. You choose what to show: write for a reader who does not code.

        :param parts: 4 to 15 parts, each {"id": "engine", "name": "Game engine", "about": "Runs a round and keeps the score", "paths": ["src/game/engine.ts", "src/game/"], "area": "Game", "shape": "rectangle"}. The id has a-z, 0-9 and -. The name is what people call the part, not its file. The about says in up to 8 plain words what it does. A path is a file, a folder that ends with /, or a pattern with *. The closest path wins. The area is the frame around parts that belong together. The shape is rectangle, cylinder (a data store), cloud (an outside service), person or hexagon. An outside service needs no paths.
        :param connections: Only the arrows that tell the main story, about one for each part, each {"from": "app", "to": "engine", "label": "starts a round", "dashed": false}. Each needs a label of 2 to 4 words that reads as a sentence from one part to the other, such as "Shop | sends the order to | Warehouse". Use dashed for asynchronous ones.
        :param repo: The board's repository, as owner/name. Needed only with more than one board.
        """

        async def step(user, board):
            read = await read_map(user, board, parts, connections)
            return await show_map(user, board, *read) | advice(*read[:2])

        return await as_owner(__user__, repo, step)

    async def read_architecture(self, repo: str = "", __user__: dict | None = None) -> str:
        """
        The parts of a board's architecture diagram, with their paths, and the connections.

        :param repo: The board's repository, as owner/name. Needed only with more than one board.
        """

        async def step(user, board):
            return await architecture(board)

        return await as_owner(__user__, repo, step)

    async def update_architecture(
        self,
        parts: list[dict] | None = None,
        connections: list[dict] | None = None,
        remove: list[str] | None = None,
        repo: str = "",
        __user__: dict | None = None,
    ) -> str:
        """
        Bring the architecture diagram up to date with a change of the code, before or after it is
        committed. Give only what changed. Read it with read_architecture first.

        :param parts: New parts, and parts that changed, each complete as in map_architecture. One with an id that is there replaces it.
        :param connections: New arrows, and arrows that changed, as in map_architecture. They replace the arrow between the same two parts.
        :param remove: The ids of parts that are gone. Their arrows go too.
        :param repo: The board's repository, as owner/name. Needed only with more than one board.
        """

        async def step(user, board):
            if not (parts or connections or remove):
                raise BoardError("Say what changed.")
            more = await Machine(user, board).working_files()
            for task in (await board_tasks(board.folder_id)).values():
                if task.status in IN_WORK:
                    more += task.data[DATA_KEY].get("files") or []
            change = {"parts": parts, "connections": connections, "remove": remove}
            return await change_map(user, board, change, more)

        return await as_owner(__user__, repo, step)

    async def sync_board(self, repo: str = "", __user__: dict | None = None) -> str:
        """
        Read a board's issues now, and put each task in the column of its label. One that
        waits for an open issue goes to blocked, unless an agent or a review has it already. The
        schedule does this every few minutes. It also brings new comments from the issues to the
        tasks, and sends the user's new comments on the tasks to the issues.

        :param repo: The board's repository, as owner/name. Needed only with more than one board.
        """

        async def step(user, board):
            shown = await sync_board(user, board)
            comments, failed = {"from_issue": 0, "to_issue": 0}, []
            for number, (issue, task) in shown.items():
                try:
                    for way, count in (
                        await sync_comments(user, board, number, task, issue.updated)
                    ).items():
                        comments[way] += count
                except Exception as e:  # the other issues' comments still count
                    log.warning("Banjo: comments of %s %s: %s", board.repo, ref(number), e)
                    failed.append(f"{ref(number)}: {str(e) or type(e).__name__}")
            await show_work(user, board.folder_id)
            await tell_chats(user, board)
            answer = {"columns": columns(await board_tasks(board.folder_id)), "comments": comments}
            return {**answer, **({"comments_failed": failed} if failed else {})}

        return await as_owner(__user__, repo, step)

    async def connect_webhook(
        self,
        url: str = "",
        remove: bool = False,
        repo: str = "",
        __user__: dict | None = None,
    ) -> str:
        """
        Let the repository's site tell a board about each change at once, instead of a look every few
        minutes. This makes a webhook in the repository's settings, where its admins see the address
        of this Open-WebUI. So ask the user first. The site must reach the address, github.com for
        example from the internet, and the user of its command-line tool must be an admin of the
        repository. Calling it again replaces the
        webhook, for example after a new address.

        :param url: The address of this Open-WebUI that the site can reach, such as https://chat.example.com. Leave out for the one in Open-WebUI's settings.
        :param remove: True to remove the board's webhook. The board then reads the issues on its schedule again.
        :param repo: The board's repository, as owner/name. Needed only with more than one board.
        """

        async def step(user, board):
            if remove:
                await disconnect(user, board)
                return {"webhook": "removed"}
            return {
                "address": await connect(user, board, url),
                "next": f"{board.site.title} sends a first delivery now. Look in a moment with "
                "board_status: webhook says works when one arrived. Until then, the schedule goes on as before.",
            }

        return await as_owner(__user__, repo, step)

    async def show_on_portal(
        self,
        screen: str = "",
        remove: bool = False,
        repo: str = "",
        __user__: dict | None = None,
    ) -> str:
        """
        Show the dashboard of all boards of the user on a screen of Open WebUI Portal, when the user has
        one as an MCP server in Open-WebUI. It has what needs the user, the work, the new issues and the
        reviews, and Banjo keeps it up to date. A list on the screen goes to one project and back. Without
        a screen, this changes nothing, and lists the screens that are on. The dashboard replaces what the
        screen shows, and everybody near it can read the titles of the issues of all boards, also of the
        boards that the user makes later. So let the user choose the screen first. Do not make a page for
        a board with the Portal's own tools: nothing would keep it up to date.

        :param screen: The name or the id of the screen that the user chose. Leave out to list them.
        :param remove: True to take the dashboard off all screens that still show it.
        :param repo: The repository, as owner/name, of the project that the screen opens with. The other projects stay in its list. Leave out to open with all projects.
        """

        async def step(user):
            if remove:
                return await remove_from(user)
            if screen.strip():
                return await show_on(user, screen, await board_for(user, repo) if repo else None)
            screens = [{"id": s["id"], "name": s["name"]} for s in await find_screens(user)]
            then = "Ask the user which screen to use. The dashboard replaces what it shows."
            if not screens:
                then = "No screen is on. The user opens the Portal on one, and then you ask again."
            return {"screens": screens, "next": then}

        return await as_user(__user__, step)

    async def create_issue(
        self,
        title: str,
        body: str = "",
        column: str = "needs-triage",
        labels: list[str] | None = None,
        blocked_by: list[str] | None = None,
        feature: str = "",
        this_chat: bool = True,
        confirmed: bool = False,
        repo: str = "",
        __user__: dict | None = None,
        __metadata__: dict | None = None,
    ) -> str:
        """
        Make a new issue in the board's repository, with a task on the board. It is assigned to the
        user, unless the valve ASSIGN_NEW_ISSUES is off, and published under their name, where everybody
        who can see the repository's issues can read it. So this takes two calls. The first one makes
        nothing: it answers with what would be made, and with the repository's labels. Show the user
        the title, the text, the column and the labels, and wait for their yes. Then call it again with
        confirmed. Follow the repository's issue template, if it has one.

        :param title: A short title that says what must change.
        :param body: The text, in Markdown: what is wrong or missing, how to see it, and when it is done. An agent works from this text alone.
        :param column: needs-triage, needs-info, ready-for-agent or ready-for-human. An agent starts on a ready-for-agent issue soon after, so use that only when the user asked for it.
        :param labels: The other labels, such as ["bug"], from those that the repository has. Not the column's own label.
        :param blocked_by: The issues that must be done before this one, such as ["12", "13"]. No agent starts on it until they are closed: its task is in blocked, and then goes to its column. Make those issues first.
        :param feature: The branch of the larger feature that the issue is part of, such as "feat/night". The issue gets the label part-of:<branch>, its work starts from that branch, and its pull request goes into it. The branch must be on the remote. The labels that start with part-of: show the features that there are. Leave out for work that goes into the board's base branch.
        :param this_chat: Move this chat to the board's folder, on the ticket's task, so that the ticket is worked in it. False when the chat is about more than this ticket, or when it makes several tickets.
        :param confirmed: True only after the user said yes to this column, these labels, and the move of the chat. For several tickets, one yes to a list that shows them for each ticket is enough.
        :param repo: The board's repository, as owner/name. Needed only with more than one board.
        """

        async def step(user, board):
            if not title.strip():
                raise BoardError("The issue needs a title.")
            if column not in NEW_IN:
                raise BoardError(f"A new issue can start in {', '.join(NEW_IN)}.")
            others = [ticket(issue) for issue in blocked_by or []]
            there = await tracker_of(user, board).labels()
            names = {name.lower(): name for name in there if name not in STATE_LABELS}
            wanted = dict.fromkeys(label.strip().lower() for label in labels or [])
            if strange := [label for label in wanted if label not in names]:
                has = ", ".join(names.values()) or "none that the board can set"
                raise BoardError(
                    f"No label to give here: {', '.join(strange)}. The column sets the state label. "
                    f"The others are: {has}."
                )
            chosen = tuple(names[label] for label in wanted)
            if feature.strip():
                whole = await label_for(user, board, feature, make=confirmed)
                chosen = tuple(dict.fromkeys([*chosen, whole]))
            if board.jira:
                chosen = tuple(dict.fromkeys([*chosen, *board.jira.labels]))
            into = board.within(features_in(list(chosen))).target
            moving = None
            if this_chat:
                moving = await can_move(user, board, (__metadata__ or {}).get("chat_id") or "")
            if not confirmed:
                shown = {
                    "not_made_yet": {
                        "title": title.strip(),
                        "column": column,
                        "labels": chosen,
                        "blocked_by": [ref(number) for number in others],
                        "pull_request_goes_into": into,
                    },
                    "labels_to_choose_from": {name: there[name] for name in names.values()},
                    "next": "Show the user this and the text, and ask whether the column and the "
                    "labels are right. After their yes, call it again with confirmed.",
                }
                if moving:
                    shown["this_chat"] = (
                        "It moves to the board's folder, and becomes the chat of the ticket. "
                        "Everybody who can open the folder can read it. Use this_chat false to "
                        "leave it where it is."
                    )
                if there and column not in there:
                    shown["new_label"] = f"The repository has no label {column} yet: this makes it."
                return shown
            made = await make_ticket(user, board, title.strip(), body, column, others, chosen)
            answer = {
                "issue": made.number,
                "url": made.url,
                "column": made.column,
                "labels": [label for label in made.labels if label not in STATE_LABELS],
            }
            if made.outside:
                answer["but"] = (
                    "The query of the board does not find this issue in Jira, so no agent starts on it. "
                    f"Tell the user. The query: {board.jira.jql}. Change the issue so that it fits, or "
                    "the query or the labels of new issues with update_jira."
                )
            if moving:
                task = await card_of(board, made.number)
                answer["this_chat"] = await move_in(user, board, task, moving)
            await refresh_dashboard(user)
            return answer

        return await as_owner(__user__, repo, step)

    async def move_issue(
        self, issue: str, column: str, repo: str = "", __user__: dict | None = None
    ) -> str:
        """
        Move an issue to another column of its board, by changing its label. Moving the
        task by hand does the same. An agent works an issue in ready-for-agent soon after. done
        closes the issue as completed, and a column of open issues opens a closed one again. A task
        stays in blocked while an issue that blocks it is open, and then goes to this column.

        :param issue: The issue's number, or its key in the board's own tracker.
        :param column: needs-triage, needs-info, ready-for-agent, ready-for-human, in-progress, in-review, done or wontfix.
        :param repo: The board's repository, as owner/name. Needed only with more than one board.
        """

        async def step(user, board):
            number = ticket(issue)
            task = await card_of(board, number)
            if is_alive(task):
                raise BoardError(f"An agent works on {ref(number)}: stop it first with stop_issue.")
            tracker = tracker_of(user, board)
            moved = await tracker.move(await tracker.issue(number), column, reopen=True)
            await note(user, task.id, error=None)
            await show_issue(user, board, moved, task, settled=True)
            await show_work(user, board.folder_id)
            answer = {"issue": number, "column": moved.column}
            if moved.column == "blocked":
                answer["then"] = f"It goes to {column} when no open issue blocks it any more."
            return answer

        return await as_owner(__user__, repo, step)

    async def assign_issue(
        self, issue: str, to_me: bool = True, repo: str = "", __user__: dict | None = None
    ) -> str:
        """
        Assign an issue of a board to the user, or take it from them. Its other assignees stay. Most
        boards work only the user's own issues, so an agent can start on a ready-for-agent issue soon
        after. Assigning the task by hand does the same.

        :param issue: The issue's number, or its key in the board's own tracker.
        :param to_me: False to take the issue from the user.
        :param repo: The board's repository, as owner/name. Needed only with more than one board.
        """

        async def step(user, board):
            number = ticket(issue)
            task = await card_of(board, number)
            assigned = await tracker_of(user, board).assign(number, to_me)
            await note(user, task.id, error=None)
            await show_issue(user, board, assigned, task)
            await show_work(user, board.folder_id)
            return {"issue": number, "assigned_to_you": assigned.mine}

        return await as_owner(__user__, repo, step)

    async def set_feature(
        self, issue: str, branch: str = "", repo: str = "", __user__: dict | None = None
    ) -> str:
        """
        Say that an issue is part of a larger feature, which is built on a branch of its own, or that
        it is not. The issue gets the label part-of:<branch>, and its task the tag with the
        same name. Its work then starts from that branch, and its pull request goes into it. Its
        sub-issues get the label too, at the next sync. Everybody who can see the issue sees the label,
        so ask the user first.

        :param issue: The issue's number.
        :param branch: The branch of the feature, such as "feat/night". It must be on the remote. Leave out to take the issue out of its feature: its work then goes into the board's base branch.
        :param repo: The board's repository, as owner/name. Needed only with more than one board.
        """

        async def step(user, board):
            number = ticket(issue)
            task = await card_of(board, number)
            if is_alive(task):
                raise BoardError(f"An agent works on {ref(number)}: stop it first with stop_issue.")
            label = await label_for(user, board, branch) if branch.strip() else ""
            marked = await tracker_of(user, board).mark(number, label)
            await show_issue(user, board, marked, task)
            await show_work(user, board.folder_id)
            into = board.within(marked.features).target
            answer = {"issue": number, "pull_request_goes_into": into}
            above = (await board_tasks(board.folder_id)).get(marked.parent)
            if not label and above and above.data[DATA_KEY].get("features"):
                answer["but_first"] = (
                    f"It is a sub-issue of {ref(marked.parent)}, which is part of a feature. Remove that "
                    "link between them, or the next sync gives it the label again."
                )
            if pull := await forge_of(user, board).find_pull(board.branch(number)):
                answer["but"] = (
                    f"The pull request #{pull} is open already, and stays as it is. To change where it "
                    "goes, change its base there."
                )
            return answer

        return await as_owner(__user__, repo, step)

    async def sync_issue_comments(
        self, issue: str, repo: str = "", __user__: dict | None = None
    ) -> str:
        """
        Bring the comments of one issue and of its task together now: new comments of the issue to
        the task, and the user's own new comments on the task to the issue, where everybody who can
        see the issue can read them. The sync does this too.

        :param issue: The issue's number, or its key in the board's own tracker.
        :param repo: The board's repository, as owner/name. Needed only with more than one board.
        """

        async def step(user, board):
            number = ticket(issue)
            return await sync_comments(user, board, number, await card_of(board, number))

        return await as_owner(__user__, repo, step)

    async def triage_issue(self, issue: str, repo: str = "", __user__: dict | None = None) -> str:
        """
        Let an agent read one issue in needs-triage and the code, before any work starts. It answers
        "ready", or with the questions that another agent would have to guess at. Call it only when the
        user asks for the triage of this issue: the text of an issue can come from anybody, and nothing
        can hold the agent to reading. This returns the link to its chat, and the answer comes later, on
        the task and in board_status. An issue that did not change keeps its answer. The answer moves
        nothing: only the user decides that an issue is ready-for-agent. It is not on the issue either,
        so do not publish the questions there.

        :param issue: The issue's number, or its key in the board's own tracker.
        :param repo: The board's repository, as owner/name. Needed only with more than one board.
        """

        async def step(user, board):
            number = ticket(issue)
            return await triage(user, board, number, await card_of(board, number))

        return await as_owner(__user__, repo, step)

    async def start_issue(
        self,
        issue: str = "",
        repo: str = "",
        __user__: dict | None = None,
        __metadata__: dict | None = None,
    ) -> str:
        """
        Start a coding agent on an issue of a board now, instead of at the next scheduled sync. The
        issue must be ready-for-agent. The agent works in a chat of its own and goes on after this
        returns. The answer has the link to that chat, or says why nothing started. When the valve
        WORK_ISSUES is off, or without a number when the author of an issue cannot merge into the
        repository, no agent starts: the answer has the links to prepared chats, in which the
        user starts the agent with an answer. Give the user those links. A ticket that was made in this
        chat starts here all the same: call this only when the user said so, and then end the turn.

        :param issue: The issue's number, or its key in the board's own tracker. Leave out for the next one that is ready.
        :param repo: The board's repository, as owner/name. Needed only with more than one board.
        """
        chat = (__metadata__ or {}).get("chat_id") or ""

        async def step(user, board):
            return await start(user, board, ticket(issue) if issue else None, chat)

        return await as_owner(__user__, repo, step)

    async def stop_issue(self, issue: str, repo: str = "", __user__: dict | None = None) -> str:
        """
        Stop the agent that works an issue of a board. The issue goes to ready-for-human, and its
        worktree and chat stay. It also works for an agent that waits for its usage limit.

        :param issue: The issue's number, or its key in the board's own tracker.
        :param repo: The board's repository, as owner/name. Needed only with more than one board.
        """

        async def step(user, board):
            number = ticket(issue)
            task = await card_of(board, number)
            if task.status == "in-progress" and task.data[DATA_KEY].get("limited"):
                found = await tracker_of(user, board).issue(number)
                await hand_over(user, board, found, task, STOPPED)
                await show_work(user, board.folder_id)
                return {"stopped": number}
            if task.status != "in-progress" or not is_alive(task):
                raise BoardError(f"No agent works on {ref(number)}.")
            await note(user, task.id, stop=True)  # its run sees this, on whichever worker it is
            return {"stopping": number}

        return await as_owner(__user__, repo, step)

    async def resume_agents(self, __user__: dict | None = None) -> str:
        """
        Start the agents of the user's boards again before their usage limit resets. When an agent
        reaches the usage limit of its account, all boards that use it pause until the window opens
        again, and then go on by themselves. Call this only when the user asks for it, for example
        because they bought more usage. If the limit is still there, the boards pause again.
        """
        user = await owner_of(__user__["id"]) if __user__ else None
        if user is None:
            return json.dumps({"error": "You need the permission to use automations."})
        boards = await resume(user)
        if boards is None:
            return json.dumps({"nothing": "No agent is paused."})
        return json.dumps({"going_on": boards})

    async def submit_issue(
        self, issue: str = "", repo: str = "", __user__: dict | None = None
    ) -> str:
        """
        Rebase the commits in an issue's worktree onto the latest base, push them, open the pull
        request, and move the issue to in-review. If they conflict with the base, the answer names the
        files: resolve that in the worktree, and call this again. An agent's run does this by itself,
        and the schedule does it after an agent finished in its chat with the user. Use it when the
        user finished the work by hand.
        Everything must be committed.

        :param issue: The issue's number, or its key in the board's own tracker. Leave out for all issues that an agent finished in its chat.
        :param repo: The board's repository, as owner/name. Needed only with more than one board.
        """

        async def step(user, board):
            if not issue:
                return await each(user, board, {column["id"]: go_on for column in COLUMNS})
            number = ticket(issue)
            task = await card_of(board, number)
            if is_alive(task):
                raise BoardError(f"An agent still works on {ref(number)}.")
            found = await tracker_of(user, board).issue(number)
            if found.own_column not in ("in-progress", "ready-for-human", "in-review"):
                where = f"{ref(number)} is in {found.own_column}"
                raise BoardError(f"{where}: there is no work to submit.")
            pull = await submit(user, board, found, task)
            await note_files(user, board, number, task.id)
            await show_work(user, board.folder_id)
            return {"pull_request": board.pull_page(pull)}

        return await as_owner(__user__, repo, step)

    async def follow_pull_requests(self, repo: str = "", __user__: dict | None = None) -> str:
        """
        Look at the pull requests of a board's issues. A merged one finishes its issue. One that was
        closed without a merge sends its issue to ready-for-human. It also removes what the work
        that is over left on the machine: the worktree, the issue's caches and its Docker objects.
        For an open one, it reads the checks and the reviews. For a failed check or a requested
        change, the agent goes on in the chat of the task. When the valve WORK_ISSUES is off, the chat
        gets an offer instead, and the user starts the agent there. The schedule does this. It merges
        only the pull request of an issue labelled low-stakes, after CI passed on it.
        For a pull request of another person that the user was asked to review, it makes a chat on the
        issue's task once all checks passed, in which an agent helps the user with the review.

        :param repo: The board's repository, as owner/name. Needed only with more than one board.
        """

        async def step(user, board):
            steps = {column["id"]: tidy for column in COLUMNS}
            # One in progress has a pull request when its owner answered the agent during the review.
            steps |= dict.fromkeys(("in-review", "ready-for-human", "in-progress"), follow_pull)
            problem = await follow_requests(user, board)
            answer = await each(user, board, steps)
            if problem:
                answer["error"] = "; ".join(filter(None, (answer.get("error"), problem)))
            return answer

        return await as_owner(__user__, repo, step)

    async def recover_lost_runs(self, repo: str = "", __user__: dict | None = None) -> str:
        """
        Find issues whose agent died with Open-WebUI, such as in a restart. Finished work becomes a
        pull request, and the others go to ready-for-human. An agent that a usage limit stopped goes on
        in its chat, once the limit is over. The schedule does this. It leaves an agent that still works alone.

        :param repo: The board's repository, as owner/name. Needed only with more than one board.
        """

        async def step(user, board):
            return await each(user, board, {"in-progress": recover})

        return await as_owner(__user__, repo, step)

    async def board_status(self, __user__: dict | None = None) -> str:
        """
        The user's boards, as of the last sync. needs_you lists what waits for the user, the longest
        wait first: a start, a question, an approval, a failure or a review, with the link to where
        they act. Do not act or answer for them. The rest says how many issues each column has, and
        why an issue's work stopped or did not start (it can be the agent's question to the user), and
        what the triage of an issue answered.
        """
        from open_webui.models.canvases import Canvases
        from open_webui.models.users import Users

        user = await Users.get_user_by_id(__user__["id"]) if __user__ else None
        if user is None:
            return json.dumps({"error": "No user."})
        result = []
        portal = await dashboard_of(user.id)
        for board in await load_boards(user.id):
            tasks = await board_tasks(board.folder_id)
            stopped = {
                number: task.data[DATA_KEY]["error"]
                for number, task in tasks.items()
                if task.status not in ("done", "wontfix") and task.data[DATA_KEY].get("error")
            }
            needs = [
                {
                    "issue": number,
                    "kind": need["kind"],
                    "what": need["what"],
                    "minutes": (now() - need["since"]) // 60,
                    "link": need["link"],
                }
                for number, need in (await needs_of(board, tasks)).items()
            ]
            shown = {"repo": board.repo, "columns": columns(tasks), "needs_you": needs}
            shown["stopped"] = stopped
            if board.jira:
                shown["jira"] = board.jira.model_dump()
                if outside := [
                    number
                    for number, task in tasks.items()
                    if task.status not in ("done", "wontfix") and task.data[DATA_KEY].get("outside")
                ]:
                    shown["outside_the_query"] = outside
            features: dict[str, list] = {}
            for number, task in tasks.items():
                if task.status not in ("done", "wontfix"):
                    for feature in task.data[DATA_KEY].get("features") or []:
                        features.setdefault(feature, []).append(number)
            if features:
                shown["features"] = features
            if why := await paused(user.id, board.model):
                shown["paused"] = why
            if board.canvas_id and await Canvases.get_canvas_by_id(board.canvas_id):
                shown["canvas"] = f"/canvases/{board.canvas_id}"
            else:
                shown["canvas_missing"] = "Read the code, and draw it with map_architecture."
            if board.hook_secret:
                shown["webhook"] = "works" if board.hook_works else NO_DELIVERY
            if portal.server:  # one dashboard for all boards
                shown["portal"] = {"screens": [*portal.screens.values()]}
                if portal.problem:
                    shown["portal"]["problem"] = portal.problem
            if blocked := {
                number: task.data[DATA_KEY]["blocked"]
                for number, task in tasks.items()
                if task.status not in ("done", "wontfix") and task.data[DATA_KEY].get("blocked")
            }:
                shown["wait_for_this_many_open_issues"] = blocked
            if waiting := {
                number: {
                    "for": asked["for"],
                    "what": asked["what"],
                    "minutes": (now() - asked["since"]) // 60,
                    "chat": f"/c/{task.data[DATA_KEY]['chat']}",
                }
                for number, task in tasks.items()
                if (asked := task.data[DATA_KEY].get("waiting")) and is_alive(task)
            }:
                shown["waiting_for_your_answer"] = waiting
            if read := triages(tasks):
                shown["triage"] = read
            if reviews := reviews_in(board, tasks):
                shown["reviews_asked_of_you"] = reviews
            if running := [
                number
                for number, task in tasks.items()
                if task.status == "in-review"
                and (task.data[DATA_KEY].get("look") or {}).get("state") == "running"
                and number not in {need["issue"] for need in needs}
            ]:
                shown["waiting_for_checks"] = running
            if repairs := [
                number
                for number, task in tasks.items()
                if task.status == "in-review"
                and task.data[DATA_KEY].get("repair_waits")
                and number not in {need["issue"] for need in needs}
            ]:
                shown["repair_waits_for_another_agent"] = repairs
            if offers := {
                number: f"/c/{task.data[DATA_KEY]['chat']}"
                for number, task in tasks.items()
                if task.data[DATA_KEY].get("offer") and await answered(task) is False
            }:
                shown["waiting_for_your_start"] = offers
            if new := await new_cards(board.folder_id):
                shown["tasks_without_an_issue"] = {
                    task.title: task.data[DATA_KEY].get("error") or "The next sync makes it."
                    for task in new
                }
            behind = {
                number: task.data[DATA_KEY]["map_problem"]
                for number, task in tasks.items()
                if task.data[DATA_KEY].get("map_problem")
            }
            if behind:
                shown["not_on_the_canvas"] = behind
            if held := {
                number: task.data[DATA_KEY]["not_merged"]
                for number, task in tasks.items()
                if task.status == "in-review" and task.data[DATA_KEY].get("not_merged")
            }:
                shown["low_stakes_not_merged"] = held
            if left := {
                number: task.data[DATA_KEY]["left"]
                for number, task in tasks.items()
                if task.data[DATA_KEY].get("left")
            }:
                shown["left_on_your_machine"] = left
            result.append(shown)
        return json.dumps(result, ensure_ascii=False)
