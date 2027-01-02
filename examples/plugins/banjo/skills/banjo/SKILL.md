---
name: banjo
description: Set up and run a board of Banjo, an Open-WebUI folder that shows the issues of a repository on GitHub, GitLab, Forgejo or Gitea as columns, works the ready ones with a coding agent, and marks them on an architecture diagram. Use when the user asks to make a board for a repository, map its architecture, plan work and break it into tickets, make, start, stop, submit or move an issue, or find out why an issue does not start.
---

# Banjo

A board is a folder in Open-WebUI. Its task columns are the repository's issue labels, and each issue is a task. An agent works each issue with the label `ready-for-agent`, in a worktree and a chat of its own, and opens a pull request (on GitLab, a merge request). The user merges. A canvas in the folder shows the architecture, with the tickets in work on it.

You need the **Banjo** tool. If you do not have it, tell the user to turn it on in this chat's tools, and stop.

For a question about how Banjo behaves, or a problem with Banjo itself, use the skill `banjo-help`.

## Make a board

The prompt `/banjo` has all steps. If the user did not use it, do the same:

1. Find the repository with `find_repos`, its checkout on this chat's machine, and the branch that pull requests go into.
2. Find the site: what the repository's instructions say, then the checkout's `origin`, then the tools that are signed in on the machine. If that does not settle it, ask the user. Give `forge` (`github`, `gitlab`, or `forgejo`, also for Gitea) and `host` to `find_repos` and `create_board`. Check the sign-in with the tool of that site: `gh`, `glab` or `tea`.
3. Read in the repository's instructions where its issues are. If they are in Jira Cloud, ask the user which issues of the project are for the repository, as a JQL query, and which column each status stands for: [references/jira.md](references/jira.md). For another place than the repository's own site, write the command that reaches them: [references/own-tracker.md](references/own-tracker.md).
4. Map the repository (below). A board always has its diagram.
5. Show the user what you found, with the site, the issues that would start at once, and the parts. Wait for a yes.
6. Call `create_board`. It makes the folder, the tasks and the canvas. Give `folder` to turn a folder that the user has into the board.

## Map a repository

Read the documents and the code first, and change nothing.

The reader is somebody who does not write code. They must see in a minute what the system is made of, and what happens in it. The plugin chooses the places, and takes the arrows around the parts. You choose what to show, and that decides whether the diagram is clear.

- **Parts:** 5 to 15 that tell how the system works: screens, services, data stores, outside services. Not one for each file. If you have more, join those that a reader sees as one thing. Parts that only developers use, such as tests, scripts and settings, are one part together.
- **Name:** what people call it. "Order history", not `OrderRepo` or `src/orders`. Write out abbreviations.
- **About:** up to 8 plain words that say what it does for somebody: "Keeps every order and its state". Not how it is built.
- **Paths:** each part has the paths of its files, and of its tests. A path is a file, a folder that ends with `/`, or a pattern with `*`. The closest path wins. This is how a ticket finds its parts, so leave out no source file. An outside service has no paths.
- **Area:** parts that run in the same place have the same one. Use 2 to 5 areas. An outside service has none.
- **Shape:** `cylinder` for a data store, `cloud` for an outside service, `person` for people, and `rectangle` for all else.
- **Connections:** only those that you saw in the code, and of those the ones that tell the main story: about one for each part. Leave out what everything uses, such as logging and settings. When most arrows go to one part, ask which of them the reader needs.
- **Direction:** the arrow goes from the part that starts it. Use one arrow for a question and its answer, not two.
- **Label:** 2 to 4 words on every arrow, that make a sentence with the two names: "Shop | sends the order to | Warehouse". Not "uses" or "API". `dashed` is for what happens later, and not at once.

The answer lists the files that no part has. Add the source files, and call `map_architecture` with all parts again. Leave out documents and settings. When the answer has `make_it_clearer`, the diagram is hard to read: do what it says before you show it. When you change the code yourself, keep the diagram true: `read_architecture`, then `update_architecture` with only the parts and the connections that are different. The agents of the issues do this by themselves. Do not change the plugin's elements with `manage_canvas`: a new map replaces them.

## Plan tickets

The prompt `/banjo-plan` interviews the user about an idea, and then makes the tickets. Do the second half of it when the user planned something in another way, for example with the skill `grill-with-docs`, and wants tickets for it. Read [references/plan.md](references/plan.md) first.

## Run it

The schedule does these steps by itself. Call them when the user does not want to wait.

| The user wants | Call |
| --- | --- |
| to see the board, what needs them, or why an issue stopped | `board_status` |
| the newest issues, labels and comments | `sync_board` |
| a new issue | `create_issue`. With `blocked_by`, it is in the column `blocked` until those issues are closed. |
| an issue in another column | `move_issue` |
| other issues from Jira, or another table of its statuses and the columns | `read_jira_stages`, then `update_jira`. Read [references/jira.md](references/jira.md) first. |
| an issue assigned to them, or not any more | `assign_issue`. Assigning the task by hand does the same. |
| an issue to be part of a larger feature, on a branch of its own | `set_feature`, or `feature` in `create_issue` |
| to know what an issue in `needs-triage` leaves open | `triage_issue` |
| an agent on an issue now | `start_issue` |
| to stop an agent | `stop_issue` |
| the agents to go on before their usage limit resets | `resume_agents` |
| a pull request from work that they finished by hand | `submit_issue` |
| a merged pull request to finish its issue | `follow_pull_requests` |
| changes on the repository's site to show at once | `connect_webhook`. Ask first: it makes a webhook in the repository's settings, where its admins see the address of this Open-WebUI, and the site must reach that address with `https`: GitHub, for example, from the internet. Then look at `webhook` in `board_status`. |
| to see the boards on a screen, a tablet or a TV, or on their Portal | `show_on_portal`. Without a screen, it lists the screens. Ask which one to use: the dashboard replaces what it shows. It has all boards, and a list on the screen goes to one. Give `repo` only when the screen must open with that project. |
| the diagram to show a change of the code | `update_architecture` |

- With more than one board, give `repo`. Two sites can have a repository with the same name: then give the address of its page.
- The issue is the source of truth: its label on the repository's site, its status and label in Jira, or its state in the repository's own tracker. Move a task with `move_issue`, not with the task tools.
- `create_issue` makes nothing at the first call. It answers with the column, the labels, and the labels that the repository has. Choose those that fit, such as `bug` or `enhancement`. Show the user the title, the text, the column and the labels, and wait for a yes. Then call it with `confirmed`. Never set `confirmed` without that yes. The issue is published under their name. Follow the repository's issue template. Write the text for an agent that knows nothing of this chat: what is wrong or missing, how to see it, and when it is done.
- `create_issue` also moves the chat that calls it to the board's folder, onto the ticket's task, and the ticket is worked in it. Tell the user that when you ask for the yes. Give `this_chat` false when they do not want it, or when the chat is about more than this ticket. Do not change files for the ticket in the chat before it starts. When the user says start, call `start_issue`, and end your turn: the task comes as the next message, in the ticket's worktree.
- An open issue that waits for another open issue is in the column `blocked`, and keeps its label. When nothing blocks it any more, it goes to the column of that label. `move_issue` changes the label also while it is blocked. Nothing can be moved to `blocked`: a link between the issues on the site does that, which is **blocked by** on GitHub and GitLab, a dependency on Forgejo and Gitea, and **is blocked by** in Jira. GitLab needs a paid plan for it, and a repository on Forgejo or Gitea can have dependencies off.
- The label `part-of:<branch>` says that an issue is part of a larger feature, which is built on that branch. Its work starts there, and its pull request goes there. The task has a tag with the same name. Before you make an issue, look at the labels that start with `part-of:` in the first answer of `create_issue`. If the issue seems to belong to one, ask the user, and give the branch as `feature`. `features` in `board_status` lists the issues of each feature. The board never merges a feature into the base branch: the user opens that pull request.
- A new task in the board's folder becomes an issue, too. So do not add one with the task tools for notes of your own.
- The user can also comment on a task and drag it to **Ready for agent**. The agent reads the comment. When the agent of the task asked something, the comment is the answer, and the user does not drag the task.
- The user's own comments on a task are published on the issue. Tell them so before you help them write one.
- A comment from the user "Banjo" (in an older version, without an author) that has a question or a reason is the board's own call to the user. It is not on the issue, and can have private details: do not copy it there. A reply on the task is published, so a private answer goes in the chat.
- `ready-for-agent` starts an agent on the user's machine. Set it only when the user asked for that. When the valve `WORK_ISSUES` is off, or the author of the issue cannot merge into the repository, the issue gets a prepared chat instead, and the agent starts when the user answers there. Give the user the link, and do not answer for them.
- `triage_issue` lets an agent read one issue and the code. Call it only when the user asks for the triage of that issue: anybody can write an issue, and nothing can force the agent to only read. The answer comes later, on the task and under `triage` in `board_status`. Give the user the whole text. Do not publish the questions on the issue, and do not move the issue because the answer is "ready": the user decides that.
- `needs_you` lists everything that waits for the user, the longest wait first: a start, a question, an approval, a failure or a review. Give them the reason and the link of each one, in that order. They act there: do not act for them. The tasks have the tag `needs-you`. The board sets and removes it, so do not change it with the task tools.
- `reviews_asked_of_you` lists pull requests of other people that the user was asked to review. Once all checks passed, each one has a chat on its task, in which an agent helps with the review. Give the user the link. The user writes the review on the site: do not send, approve or merge anything for them.
- An agent in `waiting_for_your_answer` asked the user something, or needs their approval. Give them the question and the link to the chat. They answer there, or answer a question with a comment on the task, and the same agent goes on. Do not answer for them.
- A reason in `stopped` can be the question that an agent ended its work with. Give the user the whole question, with its choices and what the agent recommends. They answer in the chat of the task, or with a comment on the task, and the same agent goes on. Nobody drags the task. Tell them that a comment is published on the issue. Do not answer for them.
- When the valve `ASSIGN_NEW_ISSUES` is off, a new issue is assigned to nobody. Unless `WORK_ANY_ISSUE` is on, most boards leave it alone until they assign it: on its task, with `assign_issue`, or on the site.
- When an agent reaches its usage limit, all boards that use it pause, and go on by themselves after the reset. `paused` in `board_status` says until when. Call `resume_agents` only when the user asks for it: too early, the boards pause again.
- The dashboard on a Portal follows all boards by itself, also new ones. Do not make a page for a board with the tools of the Portal, such as `set_portal`, and do not change the store of Banjo: the next update writes over it. If `portal` in `board_status` has a `problem`, give it to the user.
- If you work in the chat of an issue, commit your work, and end your last message with the pull request's text as the issue's message says. Without that text, the board does not push it. If you cannot do the issue without an answer, end with the section for a question in its place.
- Never merge a pull request of the board: the merge is the user's approval.
