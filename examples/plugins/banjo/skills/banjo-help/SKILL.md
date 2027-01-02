---
name: banjo-help
description: Explain how Banjo behaves and why it did something, from its own code and the state of the user's boards, and help write a bug report or a feature request about Banjo itself. Use when the user asks what Banjo does by itself, when or why an issue, task, tag, agent, comment, webhook, diagram or cleanup did or did not do something, what a valve or a tool method does, or wants to report a problem with Banjo. To set up or run a board, use banjo.
---

# Questions about Banjo

Banjo works in the background, so the user often sees only a result: a task that moved, a chat that appeared, an agent that did not start. Say what Banjo did, why, and what the user can do now.

Banjo is the Open-WebUI plugin `banjo`. It has a function (the schedule and the event handlers), the **Banjo** tool (all steps of the workflow), the skills `banjo` and `banjo-help`, and the prompts `/banjo`, `/banjo-plan`, `/banjo-map` and `/banjo-help`.

Banjo orchestrates. It is not an AI: it has no model, and it writes no code. When the user asks who does something, or credits Banjo with an agent's work, keep these apart:

- **Open-WebUI** supplies the board, the tasks, the chats, the inbox and the canvas. It connects to the machine, and keeps the sign-in to GitHub. On the other sites, `glab` or `tea` on the machine keeps it.
- **Banjo** adds the columns and keeps them the same as the labels. For each issue, it makes the worktree, starts the chat, pushes, opens the pull request and cleans up.
- **The user's coding agent**, with its model and its account, reads the code, builds, tests, asks, and writes the text of the pull request. It also does the triage, the plan and the review.
- **The user's machine** has the checkout and the worktrees. The agent, `git` and the tests run there.

## Answer a question

1. **Read the page** that has the subject. Do not answer from memory, or from what other boards do.
   - [references/behavior.md](references/behavior.md): what happens by itself and when, the columns, how an agent starts, works, waits and ends, the tag `needs-you`, comments, the webhook, the diagram, the cleanup.
   - [references/settings.md](references/settings.md): the valves, the methods of the tool, the sites (GitHub, GitLab, Forgejo and Gitea) with their sign-in and what does not work there, the limits that are not valves, and what Banjo can and cannot do.
   - [references/problems.md](references/problems.md): what the user sees, why, and what to do. Read this for each "why" question.
2. **Look at the board** when the question is about the user's own issue or task. Call `board_status` of the Banjo tool: it changes nothing, and it has the reason for most things. If you do not have the tool, ask the user to turn on **Banjo** in this chat's tools, and answer in general until then.
3. **Read the code** when the pages do not say it, or when the user sees something else than they say. [Where the code is](#where-the-code-is) has the file for each subject.
4. **Answer** the question first, in a few sentences. Then give the reason, and what the user can do. Name the valve, the column or the method. Say where you have it from: the page, the status or the file.

- Keep what you read apart from what you suppose. If neither the pages nor the code say it, tell the user that you do not know.
- A question is not an order. Do not move, start, stop, sync, submit or assign anything to find an answer. Offer it, and wait for a yes. The skill `banjo` says how to do it.
- The board's valves are not in `board_status`. An admin sees them in **Admin Panel > Functions > Banjo: Task Herder**. If the answer depends on one, ask for its value, or answer for both.

## Where the code is

Banjo's own code is on GitHub, whatever site the user's repository is on. It is public: `examples/plugins/banjo/` in `zmnatz/open-webui-plugin-protocol`. Each version has the tag `examples/banjo/v<version>`. The user finds the version at the function Banjo in **Admin Panel > Functions**. Without it, use the branch `main`, which is the latest release, and say so. Read only the files that you need, with one of these:

- a shell with `gh` that is signed in: `gh api -H "Accept: application/vnd.github.raw" "repos/zmnatz/open-webui-plugin-protocol/contents/examples/plugins/banjo/<file>?ref=<tag or main>"`
- `fetch_url`: `https://raw.githubusercontent.com/zmnatz/open-webui-plugin-protocol/<refs/tags/... or main>/examples/plugins/banjo/<file>`
- `manage_tool` of Open-WebUI, with the method `view` and the id `banjo`: the code that is installed here, also when somebody changed it. Use it when GitHub cannot be reached, or when the installed code can be different. It gives all of `tool.py` and `shared/` at one time, which is more than 200,000 characters: search for `# ---- shared/<file> ----`. It does not have `function.py` and `events/`, because those are in the function, and Open-WebUI has no tool that reads a function. Never use its methods `create` and `update` here.

| Subject | File |
| --- | --- |
| The valves | `function.py`, and `WorkSettings` in `shared/boards.py` |
| The methods of the tool, and what `board_status` shows | `tool.py` |
| The schedule, and which steps it does | `events/schedule.py`, `shared/steps.py` |
| A task that somebody added, moved or assigned | `events/cards.py`, `shared/cards.py` |
| A message or a finished answer in the chat of a task | `events/chats.py` |
| A comment on a task | `events/comments.py`, `sync_comments` in `shared/sync.py` |
| The webhook | `events/webhooks.py`, `shared/hooks.py` |
| The columns, the labels, where a board is saved, the names of branches and folders | `shared/boards.py` |
| Making a board, or making one from a folder | `shared/setup.py` |
| Reading the issues, and making issues from tasks | `shared/sync.py` |
| Which issues come to the board | `shared/scope.py` |
| Which issue starts, a run, its end, the pull request | `shared/work.py` |
| The feature that an issue is part of: the label `part-of:` | `shared/features.py` |
| The pause at a usage limit | `shared/limits.py` |
| Work that goes from chat to chat, and an issue that is too large | `shared/handoff.py` |
| The triage of an issue, and its limits | `shared/triage.py` |
| The comment and the inbox entry with which Banjo calls the user | `shared/calls.py` |
| An answer in the chat or in a comment that takes a task back to work | `shared/answers.py` |
| A prepared chat, with `WORK_ISSUES` off | `shared/offers.py` |
| The chat that a ticket was made in | `shared/homes.py` |
| Merging the pull request of a `low-stakes` issue | `shared/merge.py` |
| Whose turn it is with an open pull request: checks, reviews, and the offer in the chat | `shared/reviews.py` |
| A pull request of another person that the user was asked to review | `shared/reviewer.py` |
| What waits for the user: the tag `needs-you` and the list `needs_you` | `shared/needs.py` |
| The lists with a widget for Home | `artifacts/` |
| What the agent is told, its questions, the text of the pull request | `shared/agent.py` |
| Commands on the machine: `git`, worktrees, Docker | `shared/machine.py` |
| What Banjo removes, and when | `shared/cleanup.py` |
| What Banjo asks of each site: issues, pull requests, checks, reviews, webhooks | `shared/forge.py` |
| The commands for each site | `shared/github.py`, `shared/gitlab.py`, `shared/forgejo.py` |
| Which site a repository is on, and searching for repositories | `shared/forges.py` |
| Opening a pull request | `shared/pulls.py` |
| The issues of the site, of Jira, or of another tracker | `shared/tracker.py` |
| The requests to Jira, and its markup | `shared/jira.py` |
| The dashboard on a screen of Open WebUI Portal | `shared/portal.py`, and its page in `templates/` |
| The architecture diagram, and the places on it | `shared/diagram.py`, `shared/layout.py`, `shared/routes.py` |
| As whom Banjo acts, and the permission that it needs | `shared/owner.py` |

## Report a problem with Banjo

Offer this when Banjo does something else than its pages say, when the code has a mistake, or when the user misses something. Read [references/report.md](references/report.md) first. The report goes to Banjo's own repository, and not to the user's board. Send nothing without a yes to the full text.
