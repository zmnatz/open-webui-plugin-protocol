# Banjo: Task Herder

**You have the flock. Banjo is the sheepdog.** Banjo takes issues from your repository to your coding agent, and brings back pull requests. It works with GitHub, GitLab, Forgejo and Gitea.

**Banjo is not an AI.** It has no model, and it writes no code. It is the orchestration between the tools that you have: your repository, Open-WebUI, your machine and your coding agent. You label an issue `ready-for-agent`. Banjo prepares a worktree and a chat for it. Your coding agent does the work there, and Banjo opens the pull request for your review.

![Banjo the Australian shepherd, beside three sheep that carry ticket numbers and walk to a gate with the sign "merged"](../../../docs/assets/banjo/banner.svg)

## Meet Banjo

![Banjo the Australian shepherd sits in a pasture, with a red bandana and a ticket that says 1.0. Notes say what the ears, the eyes, the eyebrows, the coat and the ticket stand for](../../../docs/assets/banjo/meet.svg)

Australian shepherds are herding dogs. They move the flock, watch the edges, and come to you when something is wrong. Banjo does the same with your issues:

- **It moves the flock.** Each ready issue goes to your coding agent, and then to a pull request.
- **It watches the edges.** [Blocked](#blocked-issues) issues wait, and [a usage limit](#usage-limits) pauses the work.
- **It comes to you.** A question, an approval or a failure [calls you](#the-board-calls-you). You do not have to look at the board all day.
- **It listens to you.** You decide [which agent starts](#you-start-the-agent), and what goes through the gate.

## What it is for

A coding agent works well, but somebody must still start each chat, make the branch, push it, open the pull request and clean up. Banjo does these steps. You decide what to build, and you review the result.

- **You do not have to watch the agents.** Each task that waits for you has a tag, and a question comes to your inbox.
- **You see all the work in one place.** The board, the chats of the agents and a diagram of the system are in one folder of Open-WebUI.
- **You keep the control.** No agent starts by itself until you turn that on. Only you merge, except for an issue that you label [`low-stakes`](#low-stakes).
- **Your repository stays the source of truth.** The columns are the labels of your issues. Other people can go on with the repository's site as before.

Banjo helps when you have a list of issues. For one quick change, a chat with your coding agent is enough.

## New since Repo Board concept

Banjo was **Repo Board** before version 1.0.

![On the left, Repo Board 0.2: a grey board for GitHub. On the right, Banjo 1.0: the sheepdog runs behind three sheep, above the names of new features](../../../docs/assets/banjo/then-and-now.svg)

| | Repo Board 0.2 | Banjo 1.0 |
| --- | --- | --- |
| Sites | GitHub | GitHub, [GitLab, Forgejo and Gitea](#compatibility-with-each-site). The support for issues in [Jira](#issues-in-jira) is experimental. |
| An agent has a question | The run ends. | The agent [waits for you](#the-agent-asks-you), and a [comment](#answer-with-a-comment) is enough to answer. |
| To find your turn | You look at the board. | The tag [`needs-you`](#find-what-needs-you), [your inbox](#the-board-calls-you) and [Home](#your-tasks-on-home) show it. |
| A check fails, or a reviewer asks for changes | You tell the agent. | The agent gets the details, and can [repair it](#the-pull-request-needs-a-change). |
| The agent reaches its usage limit | Each ready issue fails, one after the other. | The board [pauses, and then goes on](#usage-limits). |
| A large issue | One chat must be enough. | The agent can use [several chats](#large-issues) for one pull request. |
| Before the work | You read the issue. | An agent can also [triage it](#triage-an-issue), and [blocked issues](#blocked-issues) have a column. |
| Pull requests of other people | Not part of it. | An agent [prepares your review](#review-a-pull-request-of-another-person). |
| A change that needs no review | You merge it. | The board can [merge it after CI passes](#low-stakes). |
| All your projects | One board for each. | [A dashboard on a screen](#a-dashboard-on-a-portal) shows them together. |

Two things are stricter. The board has only [the issues that concern you](#which-issues-come-to-the-board). An agent starts by itself only for [an author who can merge](#who-can-start-an-agent).

If you use Repo Board, [move to Banjo](../../../docs/upgrading.md#from-repo-board-to-banjo). The [changelog](CHANGELOG.md) has all changes.

## Who does what

| Part | What it does |
| --- | --- |
| **Open-WebUI** | Supplies the board, the tasks, the chats, the inbox and the canvas. It also connects to your machine, and keeps your sign-in to GitHub. |
| **Banjo** | Adds the columns to the board, and keeps them the same as the issue labels. For each issue, it makes the worktree, starts the chat, pushes the commits, opens the pull request and cleans up. |
| **Your coding agent**, with its model | Does all the thinking: it reads the code, builds the change, tests it, asks questions and writes the text of the pull request. It uses your account, and [its usage limits](#usage-limits) apply. |
| **Your machine** | Does the work. It has the checkout and the worktrees, and the agent, `git` and the tests run there. |
| **Your repository's site** | Keeps the issues, the labels, the reviews and the pull requests, and runs CI. |
| **You** | Decide what to build, answer questions, review and merge. |

On GitLab, Forgejo and Gitea, the site's command-line tool on your machine keeps the sign-in ([sign in to the site](#sign-in-to-the-site)).

This is the way of one issue, with the default settings:

![Four pictures: you label the issue, Banjo brings it to the agent, your coding agent does the work, and you review and merge](../../../docs/assets/banjo/journey.svg)

| Step | Who | What happens |
| --- | --- | --- |
| 1 | You | Assign the issue to yourself, and drag its task to **Ready for agent**. |
| 2 | Banjo | Makes a worktree for the issue on your machine, and a chat on its task. The chat contains the ticket and the instructions for the agent. |
| 3 | You | Open the chat in Open-WebUI, and answer **start**. |
| 4 | Your coding agent | Works in the worktree, and commits. Your own checkout does not change. |
| 5 | Banjo | Rebases and pushes the commits, and opens the pull request. |
| 6 | You | Review the pull request, and merge it. |
| 7 | Banjo | Closes the issue, moves its task to **Done**, and removes the worktree. |

[How an issue is worked](#how-an-issue-is-worked) has the details. To try it, go to [Set it up](#set-it-up).

## Features

Banjo does the routine steps. Where a feature needs judgement, such as a plan, a triage or a review, your coding agent does that part.

| Step | With Banjo, you can |
| --- | --- |
| Collect the work | show the issues as [a board](#the-board), and [make an issue](#make-an-issue) from a task or a chat |
| Prepare it | [plan tickets](#plan-tickets) with your agent, let it [triage an issue](#triage-an-issue), hold back [blocked issues](#blocked-issues), and collect [a feature on a branch of its own](#features-on-a-branch-of-their-own) |
| Do it | [give an issue to your coding agent](#how-an-issue-is-worked), get a pull request that is [up to date](#up-to-date-with-the-base), split [a large issue](#large-issues) over several chats, and go on after [a usage limit](#usage-limits) |
| Answer | [find what needs you](#find-what-needs-you), [get a call](#the-board-calls-you) in your inbox, [answer with a comment](#answer-with-a-comment), and [see your tasks on Home](#your-tasks-on-home) |
| Finish it | let the agent [repair a failed check or answer a review](#the-pull-request-needs-a-change), let the board merge [low-stakes](#low-stakes) changes, and leave [the cleanup](#what-the-board-removes) to it |
| Review for others | let your agent prepare [a review that somebody asks you for](#review-a-pull-request-of-another-person) |
| Keep the overview | see the work on [an architecture diagram](#the-architecture-diagram), show all projects on a screen with [a dashboard](#a-dashboard-on-a-portal), and [ask why something happened](#ask-banjo) |
| Connect | follow the site at once with [a webhook](#webhook), and read issues from [another tracker](#another-tracker) |

## Use cases

| You want to | Do this |
| --- | --- |
| Get many small fixes done while you do other work | Turn on `WORK_ISSUES`. Label the issues `ready-for-agent`. The agent works them one after the other, and you review the pull requests. |
| Decide on each start yourself | Leave `WORK_ISSUES` off. Each ready issue gets a chat. Change the plan there, then answer **start**. See [You start the agent](#you-start-the-agent). |
| Ship a small change without a review | Add the label `low-stakes` to the issue. The board merges the pull request after CI passes. See [Low stakes](#low-stakes). |
| Build a feature that is too large for one pull request | Type `/banjo-plan`. The agent interviews you, and makes tickets that wait for each other. See [Plan tickets](#plan-tickets). |
| Have a large issue done as one pull request | Label it `ready-for-agent`, as any other. The agent can break the work into several chats. See [Large issues](#large-issues). |
| Collect a large feature on a branch until it is complete | Give its issues the label `part-of:<branch>`. See [Features on a branch of their own](#features-on-a-branch-of-their-own). |
| Keep a problem that you found during other work | Ask for an issue in the chat, or add a task. It goes to **Needs triage**, and no agent starts. See [Make an issue](#make-an-issue). |
| Go from a talk about a change to the change | Ask for a ticket in that chat. The chat moves to the board, and the agent does the work in it. See [The chat becomes the chat of the ticket](#the-chat-becomes-the-chat-of-the-ticket). |
| See everything that waits for you | Filter the tasks by the tag `needs-you`. See [Find what needs you](#find-what-needs-you). |
| See your work when you open Open-WebUI | Add a list of tasks to Home. See [Your tasks on Home](#your-tasks-on-home). |
| See all your projects on a tablet or a screen on the wall | Show the dashboard on a screen of your Portal. See [A dashboard on a Portal](#a-dashboard-on-a-portal). |
| Have the agent repair a failed check, or answer a review | Turn on `WORK_ISSUES`. With it off, open the chat of the task, and answer **start**. See [The pull request needs a change](#the-pull-request-needs-a-change). |
| Get help with a review that a colleague asks you for | Open the new chat on the task of the issue. See [Review a pull request of another person](#review-a-pull-request-of-another-person). |
| Answer an agent that asks something | Answer in the chat of the task, and the agent goes on. See [The agent asks you](#the-agent-asks-you). |
| Answer an agent that stopped with a question | Read the question in the comment on the task, and answer there or in the chat. See [The agent stops with a question](#the-agent-stops-with-a-question). |
| See which parts of the system change now | Open the canvas in the board's folder. See [The architecture diagram](#the-architecture-diagram). |
| Know what an issue leaves open before an agent works it | Ask for its triage in a chat. See [Triage an issue](#triage-an-issue). |
| Find out why Banjo did something, or did not | Type `/banjo-help` and your question. See [Ask Banjo](#ask-banjo). |

Do not use it for an issue that nobody has decided on yet: an agent builds what the text says. Plan it first, [ask for its triage](#triage-an-issue), or leave it in **Needs info**.

## Set it up

The setup has four steps:

1. Make sure that you have [what it needs](#what-it-needs).
2. [Install the plugin](#install-the-plugin).
3. [Sign in to the site](#sign-in-to-the-site) on the machine, if you are not signed in.
4. [Make a board](#make-a-board), and [start the first agent](#start-the-first-agent).

If you have this plugin under its older name, first follow [the steps to move from Repo Board](../../../docs/upgrading.md#from-repo-board-to-banjo).

### What it needs

In Open-WebUI:

- Version 0.14.3 or newer.
- An admin account with the permission to use automations. Everything that the plugin installs is for admins only, because a board runs commands on a machine.
- **Tasks** on. They are off by default. An admin turns them on in the admin settings, or with `ENABLE_TASKS=true`. Without them, the tool makes no board.
- Canvases on, for [the architecture diagram](#the-architecture-diagram).
- The **tool sandbox** off. The tool needs the server, so it does not load in the sandbox. With the sandbox on, a run that is under way finishes, but the boards do not sync and no issue starts.
- With more than one worker, Redis.

On a machine that Open-WebUI reaches, which is an Open Terminal machine or a computer with Tether:

- A checkout of the repository, with git access to push.
- A coding agent.
- The command-line tool of your site: `gh` for GitHub, `glab` for GitLab, or `tea` for Forgejo and Gitea. It must have [a sign-in to the site](#sign-in-to-the-site) as a user who can change the repository's issues and open pull requests.

Optional:

- Comments and notifications on in Open-WebUI, for [comments](#comments) and for [the entries in your inbox](#the-board-calls-you).
- **Tool permissions** on in Open-WebUI, for [the triage](#triage-an-issue). An admin turns them on in the admin settings, or with `ENABLE_TOOL_PERMISSIONS=true`.
- [Open WebUI Portal](https://github.com/open-webui/portal), version 0.7 or newer, for [a dashboard on a screen](#a-dashboard-on-a-portal).
- The skills `tdd`, `code-review` and `pr` for the work, and `grilling` and `domain-modeling` for [planning](#plan-tickets). The agent uses them if you have them. The plugin does not install these. They are in [mattpocock/skills](https://github.com/mattpocock/skills).

### Install the plugin

Without owpp:

1. Copy the [built function](https://zmnatz.github.io/open-webui-plugin-protocol/examples/downloads/banjo.py), which is one file.
2. In **Admin Panel > Functions**, make a new function with the id `banjo`, and paste the code.
3. Save the function, and turn it on.

With owpp, in your plugin repository:

1. [Set the address and the API key](../../../docs/environment-variables.md#the-instance) of your Open-WebUI.
2. Run `uvx owpp import https://github.com/zmnatz/open-webui-plugin-protocol/tree/main/examples/plugins/banjo`.
3. Run `uvx owpp deploy --only banjo --dry-run`, and read the report.
4. Run `uvx owpp deploy --only banjo`.

The function then installs these:

- the **Banjo** tool
- the prompts `/banjo`, `/banjo-plan`, `/banjo-map` and `/banjo-help`
- the skills `banjo` and `banjo-help`
- [three lists for Home](#your-tasks-on-home)

### Sign in to the site

Banjo has no sign-in of its own. On each site, it uses the sign-in of that site's command-line tool on the machine.

- **GitHub:** Banjo uses the sign-in that Open-WebUI keeps for its Git panel. If the Git panel shows the pull requests of the repository, you are signed in already. To sign in, open **Git accounts** in the settings of the machine. The Git panel of a chat on that machine also opens it. Select **Sign in with GitHub**, and approve the one-time code on GitHub. If you prefer a terminal, run `gh auth login` on the machine. The result is the same. Banjo works with `github.com` only, not with GitHub Enterprise.
- **GitLab:** Run `glab auth login` on the machine, and select the server if it is not `gitlab.com`. `glab` must be new enough for `glab auth status --all --output json`. Read [the caution about GitLab](#compatibility-with-each-site) first.
- **Forgejo and Gitea:** Run `tea login add` on the machine, and give the address of the server. Use `tea` for Gitea too, because Gitea counts as Forgejo. `fj` does not work: it has no raw API command.

The signed-in user can change the repository's issues and open pull requests. To make or remove the [webhook](#webhook), the user must be an admin of the repository.

### How Banjo finds the site

When you make a board, Banjo records the kind of site and its server. It finds them in this order:

1. The repository's own instructions, or you, can give the site and the server.
2. The address of the checkout's `origin` can name the site. `github.com` is GitHub, `gitlab.com` is GitLab, and `codeberg.org` is Forgejo. This includes subdomains, such as `ssh.github.com`. For a short SSH host name, Banjo asks `ssh` for the full name.
3. If the site is not known, Banjo asks the tools for the servers that they are signed in to. When one tool is signed in to that server, it uses that tool.
4. If the site is still not known, a word in the server name says it: `github`, `gitlab`, `forgejo` or `gitea`. If no word says it, Banjo uses the only one of `glab` and `tea` that is installed.

If Banjo cannot tell, it asks whether the site is `github`, `gitlab` or `forgejo`, and asks for the server if it is a server of your own. Give `forge` and `host` to `find_repos` or `create_board` when you know them.

These limits apply:

- GitHub must be `github.com`. GitHub Enterprise does not work.
- GitLab can be `gitlab.com` or a server of its own. A repository path can have subgroups, such as `group/subgroup/name`.
- Forgejo can be `codeberg.org` or a server of its own. Gitea counts as Forgejo.
- Two repositories with the same name on different sites can each have a board. The board keeps the site and server. In a chat, give the page address to choose between them.

### Make a board

**Caution:** the agent works with your access to the repository. Protect the base branch on the site, because nothing else stops a push to it.

1. Start a chat with your coding agent, on the machine that has the checkout.
2. Turn on the **Banjo** tool in the chat.
3. Type `/banjo`, and give the name of the repository, or leave it empty to choose one.
4. Read what the agent found: the checkout, the base branch, the place of the issues, and the parts of the [architecture diagram](#the-architecture-diagram).
5. Say yes to make the board. The folder then has the tasks and the canvas.
6. Open the folder, then its **Tasks** tab.
7. Under **Display options**, select **Board**. The browser remembers it.

### Start the first agent

**Caution:** the agent runs commands on your machine, and follows the text of the issue. Read the issue first.

1. Choose a small issue that says clearly what to do.
2. [Assign it](#assign-an-issue) to yourself.
3. Drag its task to **Ready for agent**. After the next sync, the task has a chat.
4. Open the chat, and answer **start**. The task goes to **In progress**.
5. When the task is in **In review**, review the pull request on the site, and merge it. After the next sync, the task is in **Done**.

When you are satisfied with the result, you can do these:

- To let agents start by themselves, turn on `WORK_ISSUES` in the function's [valves](#valves).
- To let the board follow the site at once, connect the [webhook](#webhook).
- To see your tasks when you open Open-WebUI, [add a list to Home](#your-tasks-on-home).

### Use a folder that you have

Give `/banjo` the name of the folder. Its chats, tasks, files and instructions stay. Its chats [start in the checkout](#where-the-chats-of-a-board-start). These things change:

- Its columns become the issue labels. Your own columns go.
- Tasks and chats in a column that is gone go to the closest one: from a column of finished work to **Done**, for example.
- The repository's open issues come in as tasks.

The tasks that are in the folder already stay ordinary tasks, without an issue. A task that you add later [becomes an issue](#make-an-issue). If you share the folder, the people who can open it see the issues too.

### Where the chats of a board start

New chats in the folder of a board start in the checkout of the repository. A sync sets this again if the folder has no directory, or one that only contains the checkout, such as your home folder. A directory inside the checkout or elsewhere stays, and so does another machine.

## The board

The board is Open-WebUI's own: a folder with its tasks. Each open issue [that concerns you](#which-issues-come-to-the-board) is a task, and the columns are the issue labels:

| Column | The issue |
| --- | --- |
| Needs triage | is open, and has the label `needs-triage`, no state label, or more than one |
| Needs info, Ready for agent, Ready for human, In progress, In review | is open, and has the label `needs-info`, `ready-for-agent`, `ready-for-human`, `in-progress` or `in-review` |
| Blocked | is open, waits for another open issue, and is not in progress or in review |
| Done | is closed as completed |
| Won't fix | is closed as not planned, or has the label `wontfix` |

### Which issues come to the board

An open issue comes to the board when one of these is true:

- You created it.
- It is assigned to you.
- You are a requested reviewer of an open pull request that names it.

These rules apply:

- Other open issues stay on the site. No setting changes this.
- An issue that has a task keeps it until the issue is finished, also when it is not assigned to you any more.
- In [Jira](#issues-in-jira), only the first two count, for the issues that the query finds.
- The command of [another tracker](#another-tracker) chooses the issues itself.
- An agent starts only on an issue that is [assigned to you](#assign-an-issue).

### Move an issue

The labels are the source of truth. To move an issue, drag its task, or change the label on the site.

- Your move changes the label at once. A change on the site moves the task at the next sync, or at once with a [webhook](#webhook).
- The task goes back if the site refuses the change, if an agent works on the issue, or if another person moved it.
- A task that you drag to **Done** closes the issue.
- To add something before the work starts, write a [comment](#comments) on the task. Then drag the task to **Ready for agent**. The agent reads the comment before it starts.
- An agent starts at the next sync. To start it now, ask for `start_issue` in a chat.

### Blocked issues

The board uses the site's links between issues. An open issue that waits for another open issue is in **Blocked**, and no agent starts on it.

- The issue keeps its label. When all issues that block it are closed, the next sync moves its task to the column of that label. A merge that the board finds also does this at once.
- To choose where it goes later, drag its task to that column. The label changes, and the task goes back to **Blocked**.
- You cannot drag a task into **Blocked**. Add the link on the site instead.
- An issue in **In progress** or **In review** stays there.
- The board has no label for this column. It leaves a label `blocked` of your own alone.
- The first sync adds the column to a board from an older version. If you delete the column, the next sync adds it again.

Each site has its own limits for these links:

- **GitHub:** Banjo reads the **blocked by** links and makes them with the issue dependencies API.
- **GitLab:** Banjo reads **blocked by** links through GitLab's GraphQL API. It makes them through the links API of the issue. Blocking issues need a paid plan. On the free plan, no issue is in **Blocked**, and the board cannot make one issue wait for another.
- **Forgejo and Gitea:** Banjo uses issue dependencies. They work when the repository turns on issue dependencies (`internal_tracker.enable_issue_dependencies`). When the repository turns them off, no issue is in **Blocked**.

### Assign an issue

A board works only the issues that are assigned to you. To assign an issue, assign its task to yourself, or change it on the site.

- Your change on the task goes to the site at once. A change on the site shows on the task at the next sync.
- When you unassign your task, or give it to another person, the issue is not yours any more. The other assignees on the site stay.
- The board does not know who the other users of Open-WebUI are on the site. So it assigns the issue only to you, and never to them.
- Only you can do this. If another person assigns a task to you, or takes it from you, the task goes back.
- The task also goes back if the site does not take the change. The status of your boards gives the reason.
- On GitLab's free plan, an issue has one assignee. If another person has the issue, assigning it to you keeps it with that person.

### Comments

New comments go both ways between an issue and its task.

- **From the site:** each comment on an open issue shows on the task at the next sync, with the name of its author. An edit on the site shows there too. On GitLab, internal notes and notes about changes stay on GitLab.
- **To the site:** your own comments on the task go to the issue at once, under your name. **Everybody who can see the issue can read them.**
- If the agent of the task has an open question, your comment is also [the answer](#answer-with-a-comment).
- Comments of other people on the task stay in Open-WebUI. On the site they would be yours, and agents trust your comments.
- Comments from before the board had this stay in Open-WebUI.
- The comments with which [the board calls you](#the-board-calls-you) stay in Open-WebUI.
- If you edit or delete a comment on the task, the site keeps it as it was.

Open-WebUI's comments are off by default. An admin turns them on in the settings, or with `ENABLE_COMMENTS=true`. Without them, nothing is copied.

## Make an issue

- **On the board:** select **New task**, and write a title and a description. The task becomes an issue in its column, and it is assigned to you. If you choose another person for the task, the issue is assigned to nobody. To do that for all tasks without an assignee, turn off `ASSIGN_NEW_ISSUES` in the valves.
- **In a chat:** turn on the **Banjo** tool, and ask for an issue. The agent shows you the title, the text, the column and the labels, and asks whether they are right. The tool makes nothing at the first call. It gives the agent the labels that the repository has, and refuses others.

**Caution:** the issue is published under your name. Everybody who can see the repository's issues can read it.

### The chat becomes the chat of the ticket

You can ask for the issue in a chat outside the board's folder. After your yes, that chat moves to the folder, onto the task of the new issue. The agent then works the issue there, and knows what you talked about.

- With `WORK_ISSUES` on, the board goes on in the chat by itself when the issue is ready. With it off, tell the agent to start.
- The work starts after the current turn, in the issue's own worktree. Your checkout stays as it is.
- To leave the chat where it is, say so when the agent asks. Everybody who can open the board's folder can read the chats in it.
- A chat belongs to one task. A second issue from the same chat gets a chat of its own. So do the tickets of a [plan](#plan-tickets).
- In a chat without a coding agent on the board's machine, the work also gets a chat of its own. A chat that uses another machine does not move.

### What the board does with it

- A task for which you choose no column goes to **Needs triage**. To start an agent on it, choose **Ready for agent**.
- The dialog for a new task has no field for other labels, such as `bug`. Add those on the site, or make the issue in a chat. Only the tag of [a feature](#features-on-a-branch-of-their-own) becomes a label. With [another tracker](#another-tracker), the board sets only the column.
- A new issue cannot start in a column of work that is in progress, in review or finished. Such a task goes to **Needs triage**.
- After that, the issue is the source of truth. Change its title and its text on the site: a sync overwrites a change on the task. To add something, write a comment.
- If the site does not take the issue, the task stays, and the next sync tries again. The status of your boards gives the reason.
- Only new tasks of the board's owner become issues. A task of another person stays without an issue, and so does a task that you move to the folder.

## Plan tickets

To go from an idea to tickets, start a chat with your coding agent in the board's folder, turn on the **Banjo** tool, and type `/banjo-plan`. Give your idea, or the number of an issue.

1. The agent reads the code and the documents, and interviews you until nothing is left to decide. It uses the skills `grilling` and `domain-modeling`. If you do not have them, it offers to install them.
2. New words and decisions go into the repository's documents, in a pull request of their own. Merge it before the work starts: an agent sees only what is on the base branch.
3. The agent breaks the plan into tickets, and shows you all of them. Say yes to make the issues.

You can also start with the skill `grill-with-docs`, and then ask for tickets.

A ticket can wait for others: it is then in [**Blocked**](#blocked-issues). So you can give a whole plan the label `ready-for-agent`, and the board works it in order as you merge.

## Triage an issue

An agent can read an issue in **Needs triage** before the work starts. It says "ready", or it asks the questions that another agent would have to guess at.

**Caution:** read the text of the issue first. The agent runs on your machine, with your access, and [the limits](#the-limits-of-the-agent-that-reads) are not a full guard.

1. In a chat with the **Banjo** tool, ask for the triage of the issue, with its number. The answer has the link to a new chat on the task.
2. Wait for the end of the run. It takes at most 15 minutes. You can stop it in its chat.
3. Read the answer on the task, above the text of the issue. The status of your boards has it too.
4. Answer the questions in the text of the issue on the site, or in a comment.
5. If the issue is ready, move it to **Ready for agent**. The triage never moves an issue.

These rules apply:

- The questions stay in Open-WebUI. The board does not send them to the site.
- The agent reads the text of the issue, and the comments of people who can write to the repository.
- On Forgejo and Gitea, Banjo trusts comments of other people only when its user is an admin of the repository. Otherwise it trusts only your comments.
- An issue is triaged once. If you ask again, you get the same answer. A new run starts only after a change of the title, the text or one of these comments, or after a run without an answer.
- When the title or the text changes, the next sync says on the task that the triage is old. It does not say this for a new comment.
- The task shows the answer while it is in **Needs triage** or **Needs info**.
- A triage does not count as the one agent of the board. Other issues can start at the same time.

### The limits of the agent that reads

Anybody can write an issue in a public repository, and its text can try to give orders to the agent. The board sets these limits:

- The agent works in a copy of the base branch at `<checkout>-triage/issue-<number>`. The copy is not a Git repository.
- Its tool permission mode is **Ask**, whatever your own mode is. The board refuses each request for approval at once.
- Without Open-WebUI's tool permissions, no triage starts, because Open-WebUI would then approve each request.
- The run does not get the **Banjo** tool.

These limits are not a full guard. Open-WebUI cannot force an agent to only read. The agent runs as you, on your machine. Some agents ask for no approval, and the settings of your agent on the machine can allow commands. The agent can also see Open-WebUI's built-in tools.

For this reason, only a person can start a triage. The schedule never does, and no valve changes that.

## Features on a branch of their own

A larger feature can have a branch of its own, which collects the work until the feature is complete. To say that an issue is part of it, use the name `part-of:<branch>`, for example `part-of:feat/night`. It is a label on the site, and a tag on the task in Open-WebUI.

For an issue with this label:

- The work starts from the branch of the feature, and the pull request goes into it. This is so also when `AGENTS.md` names another branch.
- The board [rebases](#up-to-date-with-the-base) onto that branch. A [triage](#triage-an-issue) reads it, and a [low-stakes](#low-stakes) pull request merges into it.
- The first line of the task says which feature it is part of. The instructions of the agent say it too.
- The issue goes to **Done** after the merge into the branch of the feature.

To start a feature:

1. Push its branch to the site: `git push origin origin/<base>:refs/heads/<branch>`.
2. In a chat with the **Banjo** tool, ask to make an issue part of the feature. The board makes the label in the repository.
3. On the site, change the description of the label to say what the feature is. The agents read it.

To add more issues, do one of these:

- Give the issue the label on the site, or ask for it in a chat.
- Add a task with the tag `part-of:<branch>`. Its new issue gets the label.
- Make the issue a sub-issue of an open issue that has the label. The next sync gives it the same label, if nobody works on it yet. GitHub and GitLab have sub-issues. Forgejo and Gitea have none, so give the issue the label itself.

To see all tasks of a feature, filter the tasks by the tag. The status of your boards lists them in `features`.

When the feature is complete, open the pull request from its branch into the base branch yourself. The board does not do this. Then delete the branch.

These rules apply:

- **The agent can ask.** When an issue has no such label, its agent gets the list of the features. If the issue clearly belongs to one, the agent stops and asks you, and builds nothing. A triage asks too. Add the label, sync, and answer with a comment, or move the issue to **Ready for agent** again.
- The label decides. On the task of an issue, a tag that starts with `part-of:` and that you set or remove goes back at the next sync.
- If you change the label before the pull request opens, the work moves to the new branch. The commits of the old branch do not come with it.
- The board does not tell an agent that works already about a new label. It moves the work when the agent is done.
- A pull request that is open keeps its base. Change that on the site.
- No work starts on an issue with two such labels, or with a branch that is not on the site. The status gives the reason.
- On GitHub and GitLab, to take a sub-issue out of a feature, also remove the link to its parent. Otherwise the next sync adds the label again.
- The name of the branch has at most 42 characters, because Banjo keeps the label to 50 characters or fewer.
- With [another tracker](#another-tracker), set the label there. The board only reads it.

## How an issue is worked

The first message of the work shows the ticket: its number, title, link, text and comments. The closed section **Instructions for the agent** is above the ticket. Click it to read what the agent is told.

### You start the agent

![Banjo sits beside a closed gate with the sign "start", and a sheep waits behind it. Banjo says: your word first](../../../docs/assets/banjo/your-word.svg)

With `WORK_ISSUES` off, which is the default, no agent starts by itself. Each `ready-for-agent` issue that the board can work, and that waits for no other issue, gets a chat on its task. The chat has the full task, and it shows as unread.

- To start the agent, answer **start** in the chat. You can also ask something first, or say what to do differently.
- The issue goes to **In progress** at once. When the agent has finished, the board pushes the commits and opens the pull request, as in steps 5 to 8 below.
- You can start more than one. `MAX_RUN_MINUTES` and `WAIT_FOR_ANSWER_MINUTES` do not apply, and if the agent stops, the issue stays in **In progress**: go on in the chat.
- If the issue changes before you answer, the next sync brings the change into the chat.
- If you move the issue to another column, or it becomes blocked, the unused chat and its worktree go. If you delete the chat, it does not come back until you ask for `start_issue` with the issue's number.
- A sync prepares at most five new chats. The next sync prepares more.

### The board starts the agent

With `WORK_ISSUES` on, each `ready-for-agent` issue whose [author can merge](#who-can-start-an-agent) goes through these steps, one issue at a time. The agent does step 4, and Banjo does the others:

1. It sets the label `in-progress`.
2. It fetches the base branch, or the branch of [the issue's feature](#features-on-a-branch-of-their-own), and makes a worktree at `<checkout>-worktrees/issue-<number>`.
3. It starts a chat of the task in that worktree, with your coding agent. The chat is always in the column of its task.
4. The agent builds the change, and commits it. Then it reviews its changes, and writes the text of the pull request. It follows the repository's guidelines for both: the pull request template, `CONTRIBUTING.md` and the agent instructions. If there are none, it uses your `code-review` and `pr` skills. The text is a folded section at the end of its reply: click it to read it.
5. Banjo checks that the agent committed its work, and [rebases it onto the latest base](#up-to-date-with-the-base).
6. It pushes the branch `agent/issue-<number>`.
7. It opens a pull request with the agent's text, and sets the label `in-review`. It adds `Closes #<number>` if the text does not have it, and a line that says that an AI wrote it.
8. After the merge, it closes the issue and [cleans up](#what-the-board-removes). You merge, unless the issue is [low stakes](#low-stakes).

#### Who can start an agent

An agent starts by itself only on an issue of a person who can merge into the repository. The label and the assignee are not enough, because some sites let other people set them on a new issue. Banjo asks the site before each start:

| Site | The author can merge when |
| --- | --- |
| GitHub | their permission for the repository is `write` or `admin`. This includes the role Maintain, and not Triage. |
| GitLab | they are a Maintainer or Owner. A Developer counts when the branch that the work goes into is not protected, or lets developers merge. |
| Forgejo and Gitea | they can write to the repository. Banjo sees this only when its user is an admin of the repository. |

- Your own issues always count.
- For any other author, and when the site does not say it, the issue gets [a chat in which you start the agent](#you-start-the-agent). Its task needs you. Read the issue before you answer **start**.
- An imported issue on GitLab, Forgejo or Gitea also gets such a chat, because it can show the wrong author.
- The same rule applies when a [pull request needs a change](#the-pull-request-needs-a-change).
- If you ask for `start_issue` with the number of an issue, the agent starts, whoever the author is.
- Banjo cannot see this in [another tracker](#another-tracker). There, each ready issue that the board can work starts an agent. For Jira, see [who counts there](#issues-in-jira).

When a step fails, the issue gets `ready-for-human` and a short comment. The reason is in the task's data, and the tool tells it to you.

You can go on with the agent in the issue's chat, for example to answer its question. An issue in **Ready for human** goes to **In progress** at once when you write there. When the agent finishes the work there, the board opens the pull request. The same is true during the review: the agent's new commits go to the open pull request.

To try an issue again, move it back to **Ready for agent**. The agent gets a new chat, and goes on from what is in the worktree.

Everything runs as you, on your machine, with [your sign-in](#sign-in-to-the-site) there.

**Caution:** the agent runs commands on your machine, with your access. Your tool permission mode in Open-WebUI applies. In a mode that asks, a run waits for [your approval](#the-agent-asks-you).

### Large issues

A chat that gets too long loses what the agent knew at its start. So the agent first judges the size of the issue:

| The work | What happens |
| --- | --- |
| fits in one chat | The agent does all of it there. |
| is too much for one chat, but fits in one pull request | The agent does the first step, and hands over. The next chat goes on, until the work is done. |
| is too much for one pull request, or needs a decision first | The agent builds nothing. The issue goes to **Needs info**, and [the board calls you](#the-board-calls-you). |

**When the agent hands over**, it ends its reply with a folded section, **Handoff**. The section says what is done, what is left, and what the next agent must know. The board then starts a new chat on the same task.

- The new chat starts with the handoff, and with links to the chats before it. It also has the issue and its comments.
- All chats work in the same worktree and on the same branch, one after the other. The last one writes the text of the one pull request.
- The issue stays one task, and the site shows nothing of the steps.
- No other issue of the board starts between two chats that the board started.
- The board starts the next chat by itself, also with `WORK_ISSUES` off. `MAX_RUN_MINUTES` applies to each chat that the board starts.
- At most six chats work on an issue. If the work is not done then, the issue goes to **Ready for human**.
- To say something to the agent, write in the newest chat. The board does not follow the older ones.
- To add something for the chats that come, write a [comment](#comments) on the task.

**When the issue is too large**, the task shows what the agent recommends: the smaller issues, and what you must decide. The comment on the issue says only that it is too large. Then do one of these:

- Make the smaller issues, for example with [`/banjo-plan`](#plan-tickets), and close this one.
- Make the issue smaller on the site, and drag its task to **Ready for agent**. A new agent starts.
- Tell the same agent what to build, in its chat or [with a comment](#answer-with-a-comment). The task goes to **In progress**.

An issue that has a pull request already goes to **Ready for human** instead.

### The agent asks you

The agent asks only when your answer changes what it builds. In a run that the board started, it waits for your answer in its chat. It also waits there when a tool needs your approval.

1. Ask for the status of your boards. It shows each agent that waits, for what, for how many minutes, and the link to the chat.
2. Open the chat, and answer the question or approve the tool. The same agent goes on, up to the pull request. You can also [answer with a comment](#answer-with-a-comment).

These rules apply while an agent waits:

- The issue stays in **In progress**. The time does not count for `MAX_RUN_MINUTES`, and no time limit ends the wait. To end it, ask for `stop_issue`.
- For `WAIT_FOR_ANSWER_MINUTES`, no other issue starts. After that, the next ready issue starts at the next sync.
- If that agent also asks something, it holds the board in the same way. So more than one agent can wait for you.
- Your answer goes to the agent at once, also when another agent works. The board cannot hold your answer back. Then two agents work at the same time, each in its own worktree. When you answer several agents, all of them work.
- No other issue starts while an agent works. So the board goes back to one agent as they finish.
- If Open-WebUI restarts, the agent that waits is gone, and an answer does not reach it any more. The issue goes to **Ready for human** after about five minutes, and the status gives the question as the reason. The comment on the issue does not have the question.

### The agent stops with a question

An agent that cannot do an issue ends its reply with a folded section, **A question for you**. The section has the question, the choices, and what the agent recommends. In a run that the board started, the issue then goes to **Ready for human**, and the status of your boards gives the question as the reason. The comment on the issue does not have it.

To answer, do one of these:

- Answer in the chat of the task. The task goes to **In progress**. When the agent finishes the work there, the board opens the pull request.
- [Answer with a comment](#answer-with-a-comment) on the task.
- To start again with a new agent, change the issue, and drag the task to **Ready for agent**.

These rules apply:

- A reply without this section gets a general reason, such as "The agent made no commits."
- If the reply has a question but no text for a pull request, no pull request opens. Commits that the agent made stay in the worktree.
- If the reply also has the text of a pull request, the work is finished, and the pull request opens. Read the question in the chat.

### Answer with a comment

When a task has an open question, your comment on the task is the answer. The agent gets it in the same chat, and the task goes to **In progress**. Do not drag the task. A task has an open question when [the kind of its need](#find-what-needs-you) is `question`.

**Caution:** the comment is also [published on the issue](#comments). Give a private answer only in the chat.

These rules apply:

- If the agent waits in its run, that run goes on. If the agent stopped, the comment is the next message in its chat.
- If the agent asks several things at once, it gets the whole comment as the answer to each of them.
- If the comment is the name of one of the choices, it selects that choice.
- Only your comments on the task count. Comments of other people, and comments that you write on the site, are no answer.
- The first comment is the answer. If you write another one while the agent works, it goes only to the issue. To add something for the agent, write in the chat.
- A comment does not approve a tool. It also does not start an agent that failed without a question.
- A question during the review takes the task to **In progress** too. The pull request stays open. After an answer in the chat, the task stays in **In review**.
- This works with `WORK_ISSUES` off too. As in [a chat that you started](#you-start-the-agent), `MAX_RUN_MINUTES` does not apply to an agent that goes on after it stopped.
- If the comment does not reach the agent, for example because the machine is off, the status of your boards says so. Then answer in the chat.

### Up to date with the base

Other pull requests can land while an agent works. So the board rebases the agent's commits onto the latest base branch before it opens a pull request. Git does this, without the agent. CI then tests the result.

If the commits conflict with the base:

1. The board undoes the rebase. It asks the agent in the chat of the issue to resolve the conflicts. The issue is in **In progress** meanwhile.
2. The agent rebases, runs the checks again, and writes the text of the pull request again. The board then opens the pull request.

The board asks two times at most. If the work still conflicts, or the agent answers with a question, the issue goes to **Ready for human**. The status of your boards then names the files.

These rules apply:

- `MAX_RUN_MINUTES` starts again each time that the board asks the agent. It applies here with `WORK_ISSUES` off, too.
- When you call `submit_issue` for one issue, the board does not ask the agent. The answer names the files and the command to run.
- A pull request that is open is not rebased, because a person can have read its commits. New commits go on top.
- The board replaces a branch on the site only if it has no open pull request, and only if the worktree had all of its commits. It never replaces commits that another person pushed.

### The pull request needs a change

While a pull request is open, each sync reads its checks and its reviews. They decide whose turn it is:

| The pull request | The task |
| --- | --- |
| has checks that still run | does not need you. The status of your boards lists it in `waiting_for_checks`. |
| has a failed check, or a reviewer asked for changes to its last commit | goes to **In progress** when the board starts the agent. Otherwise it needs you, with the kind `failure`. |
| has only checks that passed, or no checks | needs you, with the kind `review`. A [low-stakes](#low-stakes) one does not need you while the board waits to merge it. |

For a failed check or a requested change, the chat of the task gets a message for the agent.

**With `WORK_ISSUES` on**, the board starts the agent on it:

- The task and the label go to **In progress**. When the agent is done, the board pushes its commits to the open pull request, and the task goes back to **In review**.
- If another agent works on the board, the pull request waits for it. The status lists it in `repair_waits_for_another_agent`. It comes before the next ready issue.
- The board starts the agent once. If the pull request still needs a change after that, you start it. To allow more tries in a row, raise the valve `MAX_REPAIRS`. The count starts again when the pull request has only checks that passed, and no open request for changes.
- If the agent makes no new commit, the board does not start it again for the same problem. The task needs you then.
- If the agent stops before it is done, the issue goes to **Ready for human**. The pull request stays open.
- The board works only [the issues that it can start](#assign-an-issue): you start the agent on an issue that is not yours.

**With `WORK_ISSUES` off**, or when the board does not start the agent, the chat shows as unread, and you start it:

1. Open the chat. If it was open already, load the page again.
2. Read what failed, or what the reviewer wrote.
3. Answer **start**, or say what to do differently. The agent makes the change, and the board pushes its commits to the open pull request.

These rules apply:

- The message has the name and the link of each failed check. It does not have the output of the check, because anybody can have written text in it.
- The message has the text of a review, and its comments on lines, only when their author can write to the repository. On Forgejo and Gitea, Banjo trusts reviews of other people only when its user is an admin of the repository.
- The board opens the pull request as you, and the site does not let you ask for changes on your own pull request. Write what you want in the chat of the task.
- On GitLab, a review does not say which commit it was for. Banjo treats a request for changes as about the last commit when the reviewer made it after the last push.
- When another person asks for changes, the pull request still waits for your review. The status gives the link to that review.
- After new commits, a request for changes does not hold the pull request any more. The status names it, so that you can look again.
- An offer in the chat changes while you do not answer: for example, when another check fails. When nothing is wrong any more, it says so.
- The board adds no message while an agent works in the chat, or after a question of the agent that you did not answer.
- A canceled check counts as failed, unless a newer run of it is there.
- The site can show the checks some time after a push. So the board believes that there are no checks only one minute after it.
- If the site's command-line tool is signed in with a token that cannot read the checks, the pull request waits for your review, and the status says why.

### Review a pull request of another person

When somebody asks you to review a pull request, the board makes a review chat on the task of its issue. An agent reads the change there and tells you what matters. You write the review on the site.

The chat comes when all of these are true:

- You are a reviewer of the pull request yourself. A request to a team does not count.
- The pull request is open, and is not a draft.
- All its checks passed. A commit without any check counts as passed after 15 minutes, because the repository then has no CI.
- The pull request names an issue that has a task on the board, such as `Closes #12`. On GitLab, `Implements #12` and the other closing words of GitLab count too.

The first message starts with the links to the issue and the pull request, and the text of the pull request. The agent is told to look at the whole: what the issue asks, the design, your standards, the risks and the tests. It leaves out format, lint and other small remarks, because CI and the author take care of those.

**With `WORK_ISSUES` off**, answer **start** in the chat.

**With `WORK_ISSUES` on**, the agent starts by itself if the author can write to the repository. On GitHub, this is an owner, a member or a collaborator. On Forgejo and Gitea, Banjo sees this only when its user is an admin of the repository. One review runs at a time, also while another agent works on an issue. For any other author, you answer **start**.

**Caution:** look at the pull request of a stranger before you answer **start**. The agent reads it on your machine, with your access.

These rules apply:

- The agent works at `<checkout>-reviews/pull-<number>`, a worktree at the last commit of the pull request.
- Its tool permission mode is **Ask**. In a review that the board starts, the board refuses each request for approval. As for [a triage](#the-limits-of-the-agent-that-reads), this is not a full guard.
- When a usage limit, an error or a restart stops a review, you write **go on** in its chat. The review does not go on by itself.
- The board writes nothing on the site for a review.
- The task has the tag [`needs-you`](#find-what-needs-you) until you give your review, or until nobody asks for it any more.
- You get one chat for each request. If the author asks you again after your review, you get a new one. For new commits before that, ask in the chat.
- A chat that you did not answer goes when the request goes. After new commits, a new one takes its place.
- The status of your boards lists each request in `reviews_asked_of_you`, with what it waits for.

To get no review chats, turn off the valve `REVIEW_PULL_REQUESTS`.

### Usage limits

![Banjo sleeps under the moon, and says: back when the limit resets](../../../docs/assets/banjo/resting.svg)

A coding agent can reach the usage limit of its account, such as the 5-hour window of Claude. Then the board pauses. It starts no agent until the window opens again.

- The issue that the limit stopped stays in **In progress**. It gets no comment and no tag `needs-you`, and no other issue starts.
- The pause is for the agent on its machine, and applies to all your boards that use it. Everything else goes on: tasks, comments and pull requests.
- The board reads the time in the message of the agent, such as `resets 11am (America/New_York)`. If the message has no time with a time zone, the board tries again after an hour.
- After that time, the next turn of the schedule asks the agent to go on, in the same chat and worktree. Then the next issue can start.
- A [repair of a pull request](#the-pull-request-needs-a-change) waits for the end of the pause too.
- If the limit is still there, the board pauses again.
- With `WORK_ISSUES` off, you start the agents. If a limit stops one of those, go on in its chat yourself.

To start the agents earlier, for example after you bought more usage, do one of these:

- Write **go on** in the chat of the stopped task. This needs no other model. When the agent has finished an answer there, the pause ends.
- In a chat with the **Banjo** tool, ask to resume the agents. Use a model that still has usage for this chat.

To give up on the stopped issue, ask for `stop_issue`. The status of your boards says until when the agents are paused, and why.

## Find what needs you

Each task that waits for you has the tag `needs-you`. The board removes the tag when you have acted.

To see only these tasks:

1. Open the folder of the board, then its **Tasks** tab. To see the tasks of all your boards that are assigned to you, open **Tasks** in Open-WebUI's own menu.
2. Select **Filter**, then **Tags**, then `needs-you`.

You can also ask for the status of your boards. Its list `needs_you` has the longest wait first. Each entry has the issue, the kind, the question or the reason, the minutes, and the link to where you act.

| Kind | The task | The tag goes when you |
| --- | --- | --- |
| `start` | is in **Ready for agent**, and [you start its agent](#you-start-the-agent) | start the agent, move the task, or delete the prepared chat |
| `question` | has an agent that asks something, that ended its reply before the work was done, or that found the issue [too large](#large-issues) | answer in the chat or [with a comment](#answer-with-a-comment), or move the task |
| `approval` | has an agent that needs your approval for a tool | approve or refuse it |
| `failure` | has an agent that stopped before the work was done, or a pull request that [needs a change](#the-pull-request-needs-a-change) | write in its chat, or move the task |
| `review` | is in **In review**, and [its checks passed](#the-pull-request-needs-a-change) | merge the pull request, or ask the agent for a change in the chat. If you close it without a merge, the task becomes a `failure`. |
| `review` | has the pull request of another person that [you were asked to review](#review-a-pull-request-of-another-person) | give your review on the site |

These rules apply:

- While an agent works, its task does not have the tag. If the agent stops or asks something, the tag comes back.
- An issue that a person put in **Ready for human**, and that no agent worked, does not have the tag.
- With `WORK_ISSUES` on, a ready issue waits for the board and not for you. So it does not have the tag, unless [its author cannot merge](#who-can-start-an-agent).
- The tag changes at once when you act in Open-WebUI. After a change on the site, such as a merge, or after you delete a chat, it changes at the next sync.
- The board sets and removes only this tag and the tag of [a feature](#features-on-a-branch-of-their-own). Your other tags stay. If you set or remove `needs-you` on the task of an issue yourself, the next sync undoes that.
- The tag is only in Open-WebUI. The issue on the site does not get a label.

### The board calls you

When a task gets a `question`, an `approval` or a `failure`, the board does two things at once:

- It writes a comment on the task, with the question or the reason, and a link to the chat.
- It adds an entry for that comment to your inbox in Open-WebUI.

**Caution:** a reply on the task is also [published on the issue](#comments). Give a private answer only in the chat.

These rules apply:

- There is one comment and one entry for each question, approval or failure, however often the board syncs.
- The comment and the entry are from **Banjo**. The comment never goes to the issue. People who can open the folder can read it.
- For that name, the board makes an account at its first call. The account is archived and has no password, so nobody can sign in with it. In the list of users, an admin sees it with the other archived users. If you delete it, its old comments show "Unknown User", and the next call makes it again.
- A reply on the task [answers a question](#answer-with-a-comment). It does not approve a tool.
- In a chat where you talk with the agent, only its first reply without a section for its question brings a comment.
- A start and a review bring no comment. A failed check or a request for changes on the last commit does. A talk in the chat about the same problem does not bring another one.
- After an update from a version without this, the first sync writes one comment for each task that waits.
- Without comments in Open-WebUI, there is no comment and no entry. Without notifications, there is only the comment. The tag and the status work all the same.

### Your tasks on Home

Banjo installs three lists as artifacts. Each one is a page, and a widget for Home.

| Artifact | It shows |
| --- | --- |
| **Banjo: needs you** | the tasks with [the tag `needs-you`](#find-what-needs-you) |
| **Banjo: in work** | the tasks in **In progress** and **In review** |
| **Banjo: triage** | the tasks in **Needs triage** and **Needs info** |

To add one to Home:

1. Open **Library > Artifacts**, then the list.
2. Allow the tool `builtin.search_tasks`. Without it, the list cannot find your tasks.
3. In the menu of the list, select **Add to Home**.

These rules apply:

- Each person sees the tasks in the folders that they can open, from all boards. The list shows the tasks that are assigned to them or to nobody. It does not show the tasks of other people.
- The board does not know who the other users of the site are. Thus an issue that is assigned to one of them shows as `unassigned`.
- A list reads the tasks in Open-WebUI. It works when your machine is off, and it is as new as the last sync. An open list looks again each minute.
- Open-WebUI does not let a page with a tool open links. Thus you cannot click a task. A click on the widget opens the list.
- A `+` after the number means that there can be more tasks. Open-WebUI gives at most 50 for each search.
- **In progress** is also a column of ordinary folders. From that column, the list shows only the titles that start with an issue number, such as `#12` or `OWL-12`.
- Only admins can open the lists, as with the tool. To give them to a group, use the valve [`ACCESS_GROUPS`](../../../docs/runtime.md#extra-grants-groups-and-admins). To remove them, turn off `INSTALL_ARTIFACTS`.

### A dashboard on a Portal

[Open WebUI Portal](https://github.com/open-webui/portal) shows pages on a tablet, a TV or another screen. Banjo can show one dashboard of all your boards there.

With more than one board, the dashboard opens with **All projects**. Select a project in the list at the top to see only that one. In **All projects**, each task and each sheep has the name of its project.

The dashboard is a pasture under the sky of the time of day. Banjo the sheepdog stands beside it.

![The dashboard with example data: Banjo holds ticket 5 and the headline says "2 need you". Sheep with issue numbers stand in four zones on the way to a gate, and four lists are below them](../../../docs/assets/banjo/dashboard.png)

- Each open task is a sheep with its number. It walks between the four zones as its column changes.
- The number of each zone counts all its tasks, also tasks that have no sheep on the pasture.
- Tasks that need you wear a red tag, and Banjo holds the number of the first one.
- Blocked tasks sleep, and done tasks leave through the gate, which counts the done ones.

Four lists under the pasture name the tasks:

| List | It shows |
| --- | --- |
| **Needs you** | the tasks that [wait for you](#find-what-needs-you), the longest wait first |
| **In work** | the tasks in **In progress** and **In review**, and whether an agent works |
| **Incoming** | the tasks before **In progress** that do not wait for you, with their column, the newest of each project first |
| **Reviews asked of you** | the pull requests of other people that [you were asked to review](#review-a-pull-request-of-another-person) |

**Caution:** the dashboard replaces what the screen shows. If you need that page again, first save it in the Portal.

**Caution:** everybody near the screen can read the titles of the issues of all your boards, also of private repositories and of boards that you make later. So can everybody with a key of the Portal that reads all stores. The dashboard does not show the questions of the agents or the reasons of a failure.

To show it:

1. In the admin settings of Open-WebUI, add the Portal as an MCP server. Its address ends with `/mcp`. Give the owner of the boards access to it.
2. If the connection uses a key from the admin page of the Portal, give that key write access to all stores. The key of the server has it already.
3. Open the Portal on the screen.
4. Approve the screen on the admin page of the Portal.
5. In a chat with the **Banjo** tool, ask for the dashboard. Banjo lists the screens that are on.
6. Choose a screen.

These rules apply:

- Nothing shows on a screen until you choose it. You can choose more than one, one after the other. All your screens must be on the same Portal.
- To open a screen with one project, name the project when you ask for the dashboard. This is useful for a screen without touch. The other projects stay in the list.
- The list changes only its own screen. After a reload, the screen opens with its first project again.
- The dashboard follows each change that Banjo sees, without a reload. Its time is from the last update of any board. The time turns orange after two hours without one.
- Banjo changes only a store of the Portal, which the page reads. If you show something else on the screen, Banjo leaves that there. To get the dashboard back, ask for it again.
- If the Portal does not answer, your boards go on. The status of your boards has the reason under `portal`, and the next sync tries again.
- To remove the dashboard, ask for that in the chat. You cannot remove only one project. Banjo empties the store, and clears the screens that still show it. If the Portal does not answer, nothing is removed: ask again later. To delete the store, use the admin page of the Portal.
- When you delete the folder of a board, the project leaves the dashboard at the next turn of the schedule.

## Low stakes

The label `low-stakes` says that nobody needs to review the change. The board then merges the pull request of the issue after CI passes on it.

**Caution:** the board cannot tell what a check does. A check that runs no tests, such as a preview build, also counts. Use the label only in a repository whose CI tests each pull request.

**Caution:** everybody who can label an issue on the site can add `low-stakes`. On GitLab, a Guest can do this on a new issue. A merge needs no review from them or from you. To stop all merges, turn off `MERGE_LOW_STAKES` in the valves.

1. Set up CI that tests each pull request.
2. Add the label `low-stakes` to the issue, together with its state label. The board makes the label in the repository, but not for [another tracker](#another-tracker).

The board's code does the merge, not the agent. It reads the checks that the site reports: check runs, commit statuses and GitHub Actions runs on GitHub; the pipeline and its jobs on GitLab; commit statuses on Forgejo and Gitea. It merges when all these conditions are true:

- The issue is in **In review**, and has the label.
- At least one check passed, and no check failed or still runs.
- The commit is at least five minutes old for the board.
- The pull request has the same commit as the issue's worktree, and the worktree has no uncommitted files.
- The pull request does not change the CI configuration of the site. On GitHub, Banjo checks `.github/workflows/` and `.github/actions/`. On GitLab, it checks the project's CI configuration path and `.gitlab-ci.yml`. It also checks any `.yml` or `.yaml` file with `gitlab-ci` in its name or under `.gitlab/`, `ci/` or `.ci/`. On Forgejo and Gitea, it checks `.forgejo/`, `.gitea/`, `.github/workflows/`, `.github/actions/` and `.woodpecker`.
- No review asks for changes.

The board uses a squash merge. If the repository does not allow that, it uses another way that the repository allows, such as a merge commit or a rebase.

**No CI:** if no check passes or fails within 15 minutes, the board ignores the label. It says so one time in a comment on the issue, and asks you to set up CI. A person merges the pull request.

The issue also gets a comment, one for each commit, in these cases:

- CI failed.
- The pull request changes the CI, or a review asks for changes.
- The site refuses the merge.

In all cases, the status of your boards says why a pull request is not merged. It stays in **In review**.

## Webhook

The board reads the site every `SYNC_INTERVAL_MINUTES`. With a webhook, the site tells the board about a change, and the board syncs at once. The webhook reports these events:

| Site | Events | Address | Secret in the request |
| --- | --- | --- | --- |
| GitHub | issues, comments, issue dependencies, sub-issues, pull requests, reviews, checks | `/banjo/github/<folder>` | `X-Hub-Signature-256` |
| GitLab | issues, confidential issues, notes, merge requests, pipelines | `/banjo/gitlab/<folder>` | `X-Gitlab-Token` |
| Forgejo and Gitea | issues, comments, pull requests, reviews, action runs | `/banjo/forgejo/<folder>` | `X-Hub-Signature-256` |

It needs these things:

- an address of Open-WebUI that the site can reach from the internet, with `https`
- a proxy or firewall that lets `POST` requests through to `/banjo/github/`, `/banjo/gitlab/` or `/banjo/forgejo/` without a sign-in
- a user of the site's command-line tool who is an admin of the repository

**Caution:** the admins of the repository see the address of your Open-WebUI in its settings.

To connect it:

1. In a chat with the **Banjo** tool, ask for the webhook of the board. The address comes from the settings of Open-WebUI. To use another one, give it.
2. Ask for the status of your boards. After the first delivery, `webhook` says `works`.

These rules apply:

- When deliveries arrive, the schedule reads the site only once an hour. The site does not send a lost delivery again, and this finds what was lost.
- While a pull request [waits for its checks or for a change](#the-pull-request-needs-a-change), the schedule also reads the site at each turn. No site reports every kind of check.
- On GitHub and GitLab, after an update of the plugin, the hourly sync adds events that the webhook does not have yet. On Forgejo and Gitea, connect the webhook again to replace its events.
- After a step that failed, the schedule reads the site at its next turn, and tries again. It also reads the site when an agent has [waited](#the-agent-asks-you) for `WAIT_FOR_ANSWER_MINUTES`.
- On GitHub and GitLab, if the hourly sync finds that the last delivery failed, or that the webhook is gone, the board goes back to `SYNC_INTERVAL_MINUTES`. The next delivery that arrives ends this. On Forgejo and Gitea, Banjo can see when the webhook is gone or inactive, but not whether the last delivery arrived. It cannot go back to `SYNC_INTERVAL_MINUTES` after a failed delivery.
- No delivery says that CI is done. While a [low-stakes](#low-stakes) pull request waits for CI, the schedule reads the site at each turn.
- A board with [Jira](#issues-in-jira) or [another tracker](#another-tracker) reads that tracker at each turn. Its webhook reports the pull requests.
- The address is open to the internet. The board answers only requests with the secret of this board. GitHub and Forgejo sign each request with HMAC-SHA256. GitLab sends the secret as a token. The board gives all other requests the answer 404.
- With more than one worker or replica, restart Open-WebUI after you install or update the plugin. Without that, only one of them has the address.

To remove the webhook, ask for that in the chat. Do this before you delete the folder of the board: the site keeps the webhook otherwise.

What you do in Open-WebUI needs no webhook. The board follows a move of a task, a comment, and an answer in the chat of a task at once.

## Issues in Jira

A board can have its issues in a project in Jira. This works with Jira Cloud, and with Jira Data Center or Server on a server of your company. A JQL query says which issues of the project it has. The pull requests stay on GitHub, GitLab, Forgejo or Gitea.

**Caution:** support for Jira is experimental. Banjo has been tested only against a stand-in for Jira, not on a real site yet. Try it on a test project first, and [report a problem](#ask-banjo) that you find.

To set it up:

1. Ask an admin to turn on the [valve](#valves) `JIRA_ISSUES`.
2. [Sign in to Jira](#sign-in-to-jira) on the board's machine.
3. Type `/banjo`. If the repository's instructions do not name the project in Jira, say it in the chat.
4. If the machine has a sign-in for more than one Jira, say which one it is. With only one, you can leave out the address.
5. Say which issues of the project are for the repository. The agent writes the JQL query, and shows you what it finds.
6. The agent shows you the statuses of the project, and proposes the columns for each one. Correct the table, and say yes.

For example:

| Status in Jira | Columns on the board |
| --- | --- |
| To Do | **Needs triage**, **Needs info**, **Ready for agent**, **Ready for human** |
| In Progress | **In progress** |
| In Review | **In review** |
| Done | **Done**, **Won't fix** |

Each status needs a column, and each column needs a status. **Blocked** is not in the table, because the "is blocked by" links in Jira fill it.

- **The query limits which issues the board has.** For example, `labels = web` takes only the issues with this label. An open issue that the query finds becomes a task if it [concerns you](#which-issues-come-to-the-board). For all issues of the project, use `project = OWL`.
- **A new issue must fit the query.** You can give labels that each new issue from the board gets. If the query does not find the issue, the agent tells you, and no agent starts on it.
- **An issue can leave the query.** Its task stays, but no agent starts on it. The status of the board lists it in `outside_the_query`.
- **The labels stay.** Each issue in Jira gets the label of its column, such as `ready-for-agent`. When columns share a status, this label says which column it is. An issue without it goes to **Needs triage**, if its status stands for that column. It never goes to a shared **Ready for agent**.
- **The status wins.** If you move an issue in Jira to a status with one column, the task goes to that column. If that column is **Ready for agent**, an agent can start on the issue.
- **The board obeys the workflow.** If the workflow of the project has no step to a status, the task goes back, and the status of the board says why.
- The labels [`low-stakes`](#low-stakes) and [`part-of:<branch>`](#features-on-a-branch-of-their-own) work in Jira too. An issue gets the second one from its epic or its parent. On a server of your company, only a sub-task gets it, from its parent.
- An issue in Jira has one assignee. The board does not take an issue from another person.
- Jira does not say who can merge into the repository. An agent can start by itself on a ready issue of each user of the Jira site. An issue of a customer of a service desk gets [a chat in which you start the agent](#you-start-the-agent).
- Jira Data Center and Server do not say who is a customer of a service desk. There, each person counts as a user of the site.
    - An agent can start by itself on a ready issue of a customer, and reads the comments of customers.
    - Banjo asks the server which comments are internal. The documentation of Jira does not promise an answer. Test this first, because everybody who can open the folder of the board can read its tasks.
- The agent reads the comments of the users of the site. Comments with limited visibility do not come to the board.
- When the project gets a new status, ask for it in the chat. The same is true for another query. Until then, its issues are in **Needs triage**, or in **Done** if Jira counts the status as done.
- Several boards can share a project in Jira, each with its own query.

**Caution:** if an issue is in the queries of two boards, two agents can work it. Banjo refuses only the same query.

### Sign in to Jira

Banjo sends its requests from the board's machine, with the sign-in that the machine has for the server. It uses the first one of these that is there:

1. A personal access token, for Jira Data Center or Server 8.14 and later. Make it in your profile in Jira. Save it as the only line of `~/.config/banjo/jira/<server>.token`, such as `jira.example.com.token`.
2. The connection of the command [`jira`](https://github.com/ankitpokhrel/jira-cli), when its settings have the same server. Its token must be in `JIRA_API_TOKEN`.
3. A line in `~/.netrc`: `machine <server> login <user> password <secret>`.
    - For Jira Cloud, the user is your email address. The secret is an [API token](https://id.atlassian.com/manage-profile/security/api-tokens) without scopes.
    - For a server of your company, they are your user name and your password, if the server takes them.

Run `chmod 600` on a file with a token or a password. It is plain text, and your coding agent can read it too.

- `JIRA_API_TOKEN` must be in the environment of Open Terminal or Tether on that machine. A variable from the profile of your shell can be missing there.
- Banjo does not read the keychain, and does not use client certificates. If `jira` uses one of these, choose another sign-in.
- If Jira is not at the top of the server, give the address with its path, such as `jira.example.com/jira`.
- The board's machine must reach the server. Open-WebUI itself does not need to.

**Caution:** Banjo uses `https`, unless you give an address with `http://`. With `http://`, everybody on the network can read your token.

## Another tracker

Some repositories have their issues in another place. The setup reads the repository's own instructions (`AGENTS.md`, `CLAUDE.md`, and the pages that they link to). If they say nothing, the issues are on the repository's site.

If they name [Jira](#issues-in-jira), Banjo needs no command. If they name another tracker, your agent writes a small command for it on your machine, with what the instructions use: a command-line tool, a web API, or an MCP server that you connected to Open-WebUI. The board runs that command in place of the site's command-line tool to read, move and comment on issues. The agent first shows you how the tracker's states match the columns. [The skill](skills/banjo/references/own-tracker.md) says what the command must do.

- Keys such as `OWL-12` work everywhere that a number does.
- The repository and its pull requests must be on GitHub, GitLab, Forgejo or Gitea. The pull request names the issue. After the merge, the board moves the issue to **Done**.
- The board cannot use a tracker that only your coding agent can reach.

**Caution:** the schedule runs the command every few minutes, with your access. Read it before you say yes.

## Compatibility with each site

Banjo does the same work on GitHub, GitLab, Forgejo and Gitea. Gitea uses the Forgejo code and its tool, `tea`. Each row is a feature of the board, and the requests that Banjo sends with the tool of the site.

**Caution: Banjo has not been tested on a real GitLab server yet.** Its tests run the real `glab` against a stand-in for GitLab. "Works on all sites" in the table means that these tests pass. Try Banjo on a test project first, and [report a problem](#ask-banjo) that you find.

The commands use these names:

- `OWNER/REPO` is a GitHub or Forgejo repository. `GROUP%2FPROJECT` is the URL-encoded path of a GitLab project, with its subgroups.
- `HOST` is the server of a GitLab project. `glab` gets it from `GITLAB_HOST`.
- `SERVER` is the name of a `tea` login. `tea api` adds `--login SERVER`, and `-i` for the status line.
- `gh` adds `--jq` and `--paginate` to read an answer. `glab` adds `--paginate --output ndjson` for a list.
- A write sends JSON. `gh` and `glab` read it from standard input with `--input -`. `tea` reads it with `-d @-`.

| Feature | State and limits | GitHub (`gh`) | GitLab (`glab`) | Forgejo and Gitea (`tea`) |
| --- | --- | --- | --- | --- |
| Sign in (`login`) | Works on all sites. | `gh api user` | `GITLAB_HOST=HOST glab api user` | `tea api user` |
| Signed-in servers (`hosts`) | GitHub works with `github.com` only. GitHub Enterprise does not work. | `gh api user` (then `github.com`) | `glab auth status --all --output json` | `tea login list --output json` |
| Search repositories (`search`) | Works on all sites. Without `everywhere`, the search is limited to your repositories. GitHub search qualifiers work. | `gh api "search/repositories?q=QUERY+user:LOGIN+fork:true&page=1"` | `glab api "projects?search=QUERY&archived=false&membership=true&order_by=last_activity_at&per_page=30"` | `tea api "repos/search?q=QUERY&archived=false&sort=updated&order=desc&uid=USER_ID&limit=30"` |
| List open issues (`open_issues`) | Works on all sites. Forgejo and Gitea read issue dependencies separately; they can be off. | `gh api "repos/OWNER/REPO/issues?state=open&per_page=100"` | `glab api "projects/GROUP%2FPROJECT/issues?state=opened&per_page=100"` (and GraphQL links; see Block issue) | `tea api "repos/OWNER/REPO/issues?state=open&type=issues&limit=50&page=1"` (and dependencies; see Block issue) |
| Read one issue (`issue`) | Works on all sites. Forgejo and Gitea have no sub-issues. | `gh api repos/OWNER/REPO/issues/NUMBER` | `glab api projects/GROUP%2FPROJECT/issues/IID` (and GraphQL links) | `tea api repos/OWNER/REPO/issues/NUMBER` (and dependencies) |
| Read a sub-issue parent (part of `issue`) | GitHub and GitLab have sub-issues. A child can get the feature label of its parent. Forgejo and Gitea have no sub-issues. | `gh api repos/OWNER/REPO/issues/NUMBER` (`parent_issue_url`) | `glab api -X POST graphql` (`WorkItemWidgetHierarchy`, `parent`) | None |
| Read comments (`comments`) | Works on all sites. GitLab leaves out internal notes and system notes, and trusts members with Developer access or higher. Forgejo and Gitea trust comments of other people only when Banjo's user is a repository admin. | `gh api "repos/OWNER/REPO/issues/NUMBER/comments?per_page=100"` | `glab api "projects/GROUP%2FPROJECT/issues/IID/notes?sort=asc&order_by=created_at&per_page=100"` | `tea api repos/OWNER/REPO/issues/NUMBER/comments` |
| Move an issue (`change`) | Works on all sites. Forgejo and Gitea use two requests: one for labels and one for state. | `gh api -X PATCH repos/OWNER/REPO/issues/NUMBER` | `glab api -X PUT projects/GROUP%2FPROJECT/issues/IID` | `tea api -X PUT repos/OWNER/REPO/issues/NUMBER/labels`; `tea api -X PATCH repos/OWNER/REPO/issues/NUMBER` |
| Assign an issue (`assign`) | Works on all sites. On GitLab's free plan an issue has one assignee; another assignee stays when you assign it to yourself. | `gh api -X POST repos/OWNER/REPO/issues/NUMBER/assignees`; `gh api -X DELETE repos/OWNER/REPO/issues/NUMBER/assignees` | `glab api -X PUT projects/GROUP%2FPROJECT/issues/IID` (`assignee_ids`; `[0]` clears) | `tea api -X PATCH repos/OWNER/REPO/issues/NUMBER` (`assignees`) |
| Read repository labels (`labels`) | Works on all sites. Forgejo and Gitea also read organization labels. | `gh api "repos/OWNER/REPO/labels?per_page=100"` | `glab api "projects/GROUP%2FPROJECT/labels?per_page=100"` | `tea api "repos/OWNER/REPO/labels?limit=50&page=1"`; `tea api "orgs/ORG/labels?limit=50"` |
| Make a label (`make_label`) | Works on all sites. | `gh api -X POST repos/OWNER/REPO/labels` | `glab api -X POST projects/GROUP%2FPROJECT/labels` | `tea api -X POST repos/OWNER/REPO/labels` |
| Make an issue (`create`) | Works on all sites. Forgejo and Gitea make missing labels first. | `gh api -X POST repos/OWNER/REPO/issues` | `glab api -X POST projects/GROUP%2FPROJECT/issues` | `tea api -X POST repos/OWNER/REPO/issues` |
| Make an issue wait (`block`) | Works on all sites. GitLab needs a paid plan for blocking issues. Forgejo and Gitea need `internal_tracker.enable_issue_dependencies`. | `gh api -X POST repos/OWNER/REPO/issues/NUMBER/dependencies/blocked_by` (`issue_id`); `gh api repos/OWNER/REPO/issues/NUMBER` (`issue_dependencies_summary`) | `glab api -X POST projects/GROUP%2FPROJECT/issues/IID/links` (`target_project_id`, `target_issue_iid`, `link_type: is_blocked_by`); `glab api -X POST graphql` (`WorkItemWidgetLinkedItems`, `blockedByCount`) | `tea api -X POST repos/OWNER/REPO/issues/NUMBER/dependencies` (`owner`, `repo`, `index`); `tea api repos/OWNER/REPO/issues/NUMBER/dependencies` |
| Comment on an issue (`say`) | Works on all sites. On GitLab, a line such as `/close` is a quick action. Banjo puts a backslash before it in each comment, issue and merge request that it writes, so it does not run. | `gh api -X POST repos/OWNER/REPO/issues/NUMBER/comments` | `glab api -X POST projects/GROUP%2FPROJECT/issues/IID/notes` | `tea api -X POST repos/OWNER/REPO/issues/NUMBER/comments` |
| Find an open pull request (`find_pull`) | Works on all sites. On GitLab it is a merge request. | `gh api "repos/OWNER/REPO/pulls?state=open&head=OWNER:BRANCH"` | `glab api "projects/GROUP%2FPROJECT/merge_requests?state=opened&source_branch=BRANCH&per_page=100"` | `tea api "repos/OWNER/REPO/pulls?state=open&limit=50&page=1"` |
| Open a pull request (`open_pull`) | Works on all sites. On GitLab it is a merge request. | `gh api -X POST repos/OWNER/REPO/pulls` | `glab api -X POST projects/GROUP%2FPROJECT/merge_requests` | `tea api -X POST repos/OWNER/REPO/pulls` |
| Read a pull request (`pull`) | Works on all sites. | `gh api repos/OWNER/REPO/pulls/NUMBER` | `glab api projects/GROUP%2FPROJECT/merge_requests/IID` | `tea api repos/OWNER/REPO/pulls/NUMBER` |
| Find the pull requests that wait for your review (`open_pulls`) | Works on all sites. See [Review a pull request of another person](#review-a-pull-request-of-another-person). GitLab, Forgejo and Gitea keep you in the list of reviewers after your review, so Banjo also reads whether you gave it. | `gh api "repos/OWNER/REPO/pulls?state=open&per_page=100"` (`requested_reviewers`) | `glab api "projects/GROUP%2FPROJECT/merge_requests?state=opened&per_page=100"` (`reviewers`); `glab api "projects/GROUP%2FPROJECT/merge_requests/IID/reviewers?per_page=100"` (`state`) | `tea api "repos/OWNER/REPO/pulls?state=open&limit=50&page=1"` (`requested_reviewers`); `tea api "repos/OWNER/REPO/pulls/NUMBER/reviews?limit=50&page=1"` (`REQUEST_REVIEW`) |
| Read checks (`checks`, `ci`) | Works on all sites. GitHub reads check runs, commit statuses and Actions runs. GitLab reads the merge request's pipeline and its jobs. Forgejo and Gitea read commit statuses, which Actions also reports. | `gh api "repos/OWNER/REPO/commits/SHA/check-runs?per_page=100"`; `gh api "repos/OWNER/REPO/commits/SHA/status?per_page=100"`; `gh api "repos/OWNER/REPO/actions/runs?head_sha=SHA&per_page=100"` | `glab api projects/GROUP%2FPROJECT/merge_requests/IID` (`head_pipeline`); `glab api projects/GROUP%2FPROJECT/repository/commits/SHA`; `glab api "projects/GROUP%2FPROJECT/pipelines/ID/jobs?scope[]=failed&per_page=100"` | `tea api "repos/OWNER/REPO/commits/SHA/status?limit=50&page=1"` |
| Read reviews that ask for changes (`reviews`, `changes_requested`) | Works on all sites. GitLab does not say which commit a review was for, so Banjo works it out: a request made after the last push is about the last commit. On Forgejo and Gitea, Banjo trusts reviews of other people only when its user is a repository admin. | `gh api "repos/OWNER/REPO/pulls/NUMBER/reviews?per_page=100"` | `glab api "projects/GROUP%2FPROJECT/merge_requests/IID/reviewers?per_page=100"`; `glab api "projects/GROUP%2FPROJECT/merge_requests/IID/notes?sort=asc&order_by=created_at&per_page=100"`; `glab api "projects/GROUP%2FPROJECT/merge_requests/IID/versions?per_page=100"` | `tea api "repos/OWNER/REPO/pulls/NUMBER/reviews?limit=50&page=1"` |
| Read comments on lines (`line_remarks`) | Works on all sites. GitLab reads unresolved notes after the last push. | `gh api "repos/OWNER/REPO/pulls/NUMBER/comments?per_page=100"` | Notes and versions of the merge request; see Reviews above. | `tea api repos/OWNER/REPO/pulls/NUMBER/reviews/REVIEW_ID/comments` |
| Read changed files (`files`) | Works on all sites. | `gh api "repos/OWNER/REPO/pulls/NUMBER/files?per_page=100"` | `glab api "projects/GROUP%2FPROJECT/merge_requests/IID/diffs?per_page=100"` | `tea api "repos/OWNER/REPO/pulls/NUMBER/files?limit=50&page=1"` |
| Check whether CI files changed (`changes_ci`) | Works on all sites. GitHub checks `.github/workflows/` and `.github/actions/`. GitLab checks `ci_config_path` and `.gitlab-ci.yml`, and any `.yml` or `.yaml` file with `gitlab-ci` in its name or under `.gitlab/`, `ci/` or `.ci/`. Forgejo and Gitea check `.forgejo/`, `.gitea/`, `.github/workflows/`, `.github/actions/` and `.woodpecker`. | Local list: `.github/workflows/`, `.github/actions/` | `glab api projects/GROUP%2FPROJECT` (`ci_config_path`), and the changed files | Local list: `.forgejo/`, `.gitea/`, `.github/workflows/`, `.github/actions/`, `.woodpecker` |
| Merge a pull request (`merge`) | Works on all sites. All sites check the last commit's SHA. GitHub and Forgejo choose squash, merge or rebase from the repository settings. GitLab uses squash unless `squash_option` is `never`. | `gh api repos/OWNER/REPO`; `gh api -X PUT repos/OWNER/REPO/pulls/NUMBER/merge` (`sha`, `merge_method`) | `glab api projects/GROUP%2FPROJECT`; `glab api -X PUT projects/GROUP%2FPROJECT/merge_requests/IID/merge` (`sha`, `squash`) | `tea api repos/OWNER/REPO`; `tea api -X POST repos/OWNER/REPO/pulls/NUMBER/merge` (`Do`, `head_commit_id`) |
| Read webhooks (`hooks`) | Works on all sites. GitHub reports the last delivery's status when it has one. GitLab reports a hook that is not executable. Forgejo and Gitea do not say whether the last webhook arrived: an active hook is unknown, and an inactive one is false. | `gh api "repos/OWNER/REPO/hooks?per_page=100"` (`active`, `last_response.code`) | `glab api "projects/GROUP%2FPROJECT/hooks?per_page=100"` (`alert_status`) | `tea api "repos/OWNER/REPO/hooks?limit=50&page=1"` (`active`) |
| Add a webhook (`add_hook`) | Works on all sites. The user must be an admin of the repository. GitLab, Forgejo and Gitea also send a test delivery. | `gh api -X POST repos/OWNER/REPO/hooks` (`config.url`, `config.secret`, `events`) | `glab api -X POST projects/GROUP%2FPROJECT/hooks` (`url`, `token`, `events`); `glab api -X POST projects/GROUP%2FPROJECT/hooks/ID/test/push_events` | `tea api -X POST repos/OWNER/REPO/hooks` (`type: gitea`, `events`); `tea api -X POST repos/OWNER/REPO/hooks/ID/tests` |
| Remove a webhook (`remove_hook`) | Works on all sites. The user must be an admin of the repository. | `gh api -X DELETE repos/OWNER/REPO/hooks/ID` | `glab api -X DELETE projects/GROUP%2FPROJECT/hooks/ID` | `tea api -X DELETE repos/OWNER/REPO/hooks/ID` |
| Add events to a webhook (`renew_hook`) | GitHub and GitLab. On Forgejo and Gitea, a change of a webhook cannot add the events of Actions. Connect the webhook again there. | `gh api -X PATCH repos/OWNER/REPO/hooks/ID` (`events`) | `glab api -X PUT projects/GROUP%2FPROJECT/hooks/ID` (`url`, `EVENT_events`) | None |

To decide whose comments and reviews to trust, Banjo reads `glab api "projects/GROUP%2FPROJECT/members/all?per_page=100"` on GitLab, and `tea api repos/OWNER/REPO/collaborators/LOGIN/permission` on Forgejo and Gitea. The tool for Forgejo is `tea`. Forgejo's own tool `fj` does not work, because it prints only text for people. On GitHub, Banjo uses the `author_association` field of comments and reviews.

To decide [who can start an agent](#who-can-start-an-agent), it reads `gh api repos/OWNER/REPO/collaborators/LOGIN/permission` on GitHub. On GitLab, it reads the members as above, and `glab api projects/GROUP%2FPROJECT/repository/branches/BRANCH` (`protected`, `developers_can_merge`). On Forgejo and Gitea, it reads the permission as above.

## The architecture diagram

Each board has one: a canvas in its folder with the parts of the system. The setup draws it, so Open-WebUI's canvases must be on. To draw it again, or for a board from an older version, type `/banjo-map` in a chat with your coding agent. The plugin marks the tickets in work on it:

| Mark | Color | The ticket |
| --- | --- | --- |
| ✋ | red | [needs you](#find-what-needs-you), also when it is in progress or in review. The kind is next to it. |
| ▶ | yellow | has an agent at work, or is in progress |
| 👁 | purple | is in review, and does not need you now: its checks run, for example |

- Each part that a ticket touches takes its color and symbol, and shows its number. When tickets share a part, red wins over yellow, and yellow over purple.
- Each ticket is also a live card in the list under the diagram, next to the legend. There it hides no part and no arrow.
- A ticket touches the parts whose files its worktree changed. Before the first change, the paths that the issue names count.
- A ticket in **Ready for agent** is not on the diagram, also when it needs you: its work did not start.
- A finished ticket goes off the diagram, and its parts look as before.
- When an agent's work adds, removes or renames a part, or changes a connection, the agent says so with its pull request. The plugin checks it and draws it before the merge. If the agent made a mistake in it, the tool's status tells it.
- The folder's instructions tell every other chat in the folder to update the diagram with its work too. The plugin keeps its own block in them, between `<banjo>` and `</banjo>`, and your instructions stay.
- The diagram changes at each sync, and every 30 seconds while an agent works.
- The diagram is for people who do not write code, too. Each part says in plain words what it does. When a map has too many parts or arrows, or names that only a developer knows, the tool tells the model what to change.
- The plugin puts each area in a frame of its own. It takes each arrow around the parts, and gives each label a place of its own. Arrows can cross, but do not run over each other.
- You can move the elements, and add your own. The plugin changes only its own, and leaves a part where you put it. The arrows of a part that you move become simple curves, which can pass behind other parts. A new map, or a change of the architecture, places the parts anew. The parts of a pull request that is closed without a merge stay until you remove them.

## What the board removes

The work on an issue is over when its pull request is merged or closed, or the issue is closed. An issue in **Ready for human** or **In review** is not over, unless its pull request is closed. Then the next sync removes:

- the worktree at `<checkout>-worktrees/issue-<number>`, with its ignored files, such as `.venv` and `node_modules`
- the local branch, only after a merge
- the issue's caches at `<checkout>-caches/issue-<number>`, and its temporary files at `/tmp/banjo-<checkout hash>-<number>`
- the Docker containers, networks, volumes and images that have the issue's Compose project name or the label `com.open-webui.banjo`, and the issue's own `buildx` builder with its build cache

When a run of the agent ends, the next sync removes only the caches and the temporary files.

The next sync after a pull request that [you were asked to review](#review-a-pull-request-of-another-person) is closed removes its worktree. A worktree with changes stays.

The next sync after an issue leaves **Needs triage** removes the copy of the code that [its triage](#triage-an-issue) read.

The board removes nothing that it cannot tie to the issue. It never runs a `prune` or a `cache clean`. It leaves these:

- A worktree with files that are not committed, or commits that are not on the remote.
- Shared caches, such as `~/.cache/uv` and `~/.npm`, and images that were there before.
- An image or a volume that something else uses.
- What the agent made outside these places. The agent is asked to use them, but the board cannot force it: Open-WebUI does not let a plugin set the environment of the agent's session.

The status of your boards lists what is left, and why. The next sync tries again.

**Caution:** a cache of its own starts empty, so each issue downloads its packages again. For a large Python project, that can be hundreds of megabytes.

## Valves

| Valve | Default | Effect |
| --- | --- | --- |
| `WORK_ISSUES` | off | Starts an agent on each ready issue whose [author can merge](#who-can-start-an-agent), and on each [pull request that needs a change](#the-pull-request-needs-a-change). Off, each one gets [a chat in which you start the agent](#you-start-the-agent). |
| `ASSIGN_NEW_ISSUES` | on | Assigns the issues that a board makes to its owner, if the task has no other assignee. Off, they are assigned to nobody, unless you assigned the task to yourself. The board does not work these until you assign them. |
| `MERGE_LOW_STAKES` | on | Merges the pull request of an issue with the label `low-stakes` after CI passes. See [Low stakes](#low-stakes). Off, the board never merges. |
| `MAX_RUN_MINUTES` | `120` | Stops an agent after this time, and gives the issue to a person. Each chat of [a large issue](#large-issues) has this time. The time that the agent waits for you does not count. |
| `WAIT_FOR_ANSWER_MINUTES` | `15` | Starts the next ready issue when an agent has [waited for you](#the-agent-asks-you) this long. With `0`, it starts at the next sync. |
| `MAX_REPAIRS` | `1` | How many times in a row the board starts an agent on a [pull request that needs a change](#the-pull-request-needs-a-change), with `WORK_ISSUES` on. With `0`, you always start it. |
| `REVIEW_PULL_REQUESTS` | on | Makes a chat for each [review that somebody asks you for](#review-a-pull-request-of-another-person), after all checks passed. |
| `JIRA_ISSUES` | off | Experimental. Lets a board take its issues from [Jira](#issues-in-jira). Off, no board reads or changes Jira. |
| `SYNC_INTERVAL_MINUTES` | `5` | How often to read the issues, if the board has no working [webhook](#webhook). The default comes from `BANJO_SYNC_MINUTES`. |

### Share the work

Several people can work in one repository, each with a board of their own. A colleague gives your agent an issue when they assign it to you. The agent starts by itself only if [the author can merge](#who-can-start-an-agent).

- The agent runs on the machine of the board's owner, with their sign-in. The pull request is theirs, too.
- An issue can be on the boards of several people. The label `in-progress` keeps the other boards away from an issue that one has started.

**Caution:** on a public repository, anybody can write an issue. Read its text before you label it.

## The workflow's tools

Each step is a method of the **Banjo** tool. The schedule calls the same methods as you, so a step does the same from a chat and from the schedule.

| Method | What it does | The schedule calls it |
| --- | --- | --- |
| `sync_board` | Reads the issues, and puts each task in its column. Copies new [comments](#comments). | yes |
| `create_issue` | Makes [an issue](#make-an-issue) and its task. The issue can [wait for others](#plan-tickets). | no. For a task that you add, `sync_board` makes the issue. |
| `move_issue` | Moves an issue to another column: it changes the label. | when you drag a task |
| `read_jira_stages`, `update_jira` | Read a project in [Jira](#issues-in-jira), and change the query and the columns of a board. | no |
| `set_feature` | Makes an issue part of [a feature](#features-on-a-branch-of-their-own), or takes it out of one. | no |
| `assign_issue` | [Assigns an issue](#assign-an-issue) to you, or takes it from you. | when you assign a task to yourself, or unassign it |
| `sync_issue_comments` | Copies the new comments of one issue. It does not [answer an agent](#answer-with-a-comment). | when you comment on a task |
| `follow_pull_requests` | Finishes the issue of a merged pull request. Merges a [low-stakes](#low-stakes) one after CI passes. One that was closed without a merge sends its issue to `ready-for-human`. For an open one, it finds out [whose turn it is](#the-pull-request-needs-a-change). [Removes](#what-the-board-removes) what finished work left. Makes the chat for [a review that somebody asks you for](#review-a-pull-request-of-another-person). | yes |
| `recover_lost_runs` | Finishes a run that died with Open-WebUI. If the agent was not done, the issue goes to `ready-for-human`. If it [waited for you](#the-agent-asks-you), the reason has its question. Goes on with a run that a [usage limit](#usage-limits) stopped, after the window opens. | yes |
| `triage_issue` | Lets an agent read an issue, and say what it leaves open. See [Triage an issue](#triage-an-issue). | no |
| `start_issue` | Starts an agent on the issue that you name, or on the next one that is ready. With `WORK_ISSUES` off, it prepares the chats. Without a number, it does this too for an issue whose [author cannot merge](#who-can-start-an-agent). | yes |
| `submit_issue` | [Rebases](#up-to-date-with-the-base) and pushes the commits in the issue's worktree, and opens the pull request. Without an issue, it does this for all issues that an agent finished in its chat with you. Name the issue when you finished the work by hand. | yes, and when somebody writes or an agent finishes in the chat of a task |
| `stop_issue` | Stops the agent. The issue goes to `ready-for-human`. | no |
| `resume_agents` | Ends the pause of a [usage limit](#usage-limits) now. | no |
| `connect_webhook` | Makes the [webhook](#webhook) of a board, or removes it. | no |
| `show_on_portal` | Lists the screens of your Portal, shows [the dashboard](#a-dashboard-on-a-portal) on one, or removes it. | no. Each step that changes a task updates the dashboard. |
| `map_architecture` | Draws the [architecture diagram](#the-architecture-diagram). | no |
| `read_architecture`, `update_architecture` | Read the diagram, and change some parts of it. | after the work on an issue |
| `find_repos`, `create_board`, `board_status` | Find a repository, make its board, and show your boards. | no |

`start_issue` obeys the valves and the board: the issue must be `ready-for-agent`, assigned to you, not blocked by an open issue, and the only one in work. The exception is an agent that [waits for you](#the-agent-asks-you). It answers with the link of the new chat, or says why nothing started. The agent goes on after the answer, also when you stop the chat that asked.

When no issue can start, the reason is on the tasks that wait. Ask for the status of your boards to see it.

## When something does not work

![Banjo holds a ticket with a question mark, and says: this one needs you](../../../docs/assets/banjo/needs-you.svg)

Ask for the status of your boards in a chat with the tool. It gives the reason for each task that waits or stopped. To ask why, [ask Banjo](#ask-banjo).

| You see | Do this |
| --- | --- |
| No agent starts | With `WORK_ISSUES` off, or when [the author of the issue cannot merge](#who-can-start-an-agent), open the chat of the task, and answer **start**. The issue must have the label `ready-for-agent`, and it must be [assigned to you](#assign-an-issue). An issue that blocks it must be closed first. Only one issue of a board is in work at a time, also while its agent [waits for you](#the-agent-asks-you), for `WAIT_FOR_ANSWER_MINUTES`. |
| An issue stays in **In progress**, and nothing happens | Its agent can wait for you. Look for the tag [`needs-you`](#find-what-needs-you). |
| "Tasks are off in Open-WebUI" | Turn on Tasks in the admin settings. |
| "The … CLI is not signed in" or "is not installed" | Install the site's tool (`gh`, `glab` or `tea`) on the board's machine, and [sign in to the site](#sign-in-to-the-site). |
| `paused`, or "Agents are paused until" | The agent reached its [usage limit](#usage-limits). Wait, or start the agents again yourself. |
| An issue went from **In progress** to **Needs info** | Its agent found it [too large](#large-issues). The comment on the task has the smaller issues that it recommends. |
| An issue is in **Ready for human** | Open the chat of its task, and read the last reply. Answer there. If the agent asked something, you can [answer with a comment](#answer-with-a-comment). |
| An issue stays in **In review** without the tag `needs-you` | [Its checks still run](#the-pull-request-needs-a-change), or an agent works in its chat. |
| "The agent made no commits" | The agent did not do the work, or it has a question. Its chat tells which. |
| "A triage needs Open-WebUI's tool permissions" | Turn on tool permissions in the admin settings. |
| "The work conflicts with the latest" base branch | The agent did not resolve [the conflicts](#up-to-date-with-the-base). Tell it in its chat what to keep. Or rebase in the worktree yourself, and ask for `submit_issue` with the issue's number. |
| "There is no branch … on GitHub", "on GitLab" or "on Forgejo" | The label `part-of:` of the issue names a branch that is not there. Push the branch, or correct [the label](#features-on-a-branch-of-their-own). Then move the issue to **Ready for agent**. |
| A new task has no issue number | The issue was not made. The status gives the reason, and the next sync tries again. |
| A task goes back after you move it | The site refused the change, or an agent works on the issue. Stop the agent with `stop_issue`. A task that goes back to **Blocked** [waits for another issue](#blocked-issues). |
| `webhook` says that no delivery arrived | In the settings of the repository, open **Webhooks**, then the recent deliveries or events. A 404 can mean that another worker answered: restart Open-WebUI. A redirect or a 401 comes from a proxy that asks for a sign-in. On Forgejo and Gitea, Banjo cannot read the last delivery from the site: until a delivery arrives, the status says this too. |
| "No Portal found" | Add the Portal [as an MCP server](#a-dashboard-on-a-portal). It must be on, and you must have access to it. |
| The dashboard is old | Ask for the status of your boards. `portal` has the reason. |
| Comments do not arrive | Turn on comments in the admin settings. |
| Your inbox has no entry for a question | Turn on comments and notifications in the admin settings. |

## Ask Banjo

Banjo does most of its work in the background. To find out what it does, or why it did something, ask it: type `/banjo-help` and your question. You can also ask in your own words, in a chat with a model that can use skills. The model of that chat gives the answer, because Banjo has none.

Some questions that it answers:

- Why does no agent start on issue 12?
- What happens when I close the pull request?
- Which of my comments go to the site?

These rules apply:

- The answer comes from [the skill `banjo-help`](skills/banjo-help/SKILL.md), which describes this version of the plugin. For what the skill does not say, the model reads the plugin's code, on GitHub or in Open-WebUI.
- For a question about your own issue, turn on the **Banjo** tool in the chat. The model then looks at the status of your boards. It changes nothing.
- If Banjo has a mistake, or you miss something, the model offers to write an issue for Banjo's own repository with you. It shows you the text, and sends nothing without your yes.

**Caution:** that issue is public, and it is published under your name. Before you say yes, make sure that nothing private is in the text.

## Test

- `owpp check banjo --strict` bundles it as `owpp deploy` does and checks it.
- `owpp test banjo` runs `tests/` against the real Open-WebUI in process, a real Open Terminal, real git repositories and the real `gh`, `glab` and `tea` tools. GitHub, GitLab, Forgejo, Jira, the other tracker and the coding agent are stand-ins. The tools reach only the stand-ins. If you do not have the pinned versions of `gh`, `glab` or `tea`, the tests download them.
- `tools/live/test_banjo.py` runs in a browser, on a real Open-WebUI with a machine in a container of its own ([the live suite](../../../docs/testing/live.md#this-repositorys-live-suite)). GitHub, GitLab, Forgejo and the coding agent are stand-ins there, too.

### What the tests are for

Each file in `tests/` tests one part of Banjo:

| File | Part | What its tests make sure of |
| --- | --- | --- |
| `test_setup.py` | Making a board | The setup refuses what cannot work. It finds repositories, uses the sign-in of the machine, and installs the prompts and the skills. |
| `test_board.py` | Issues on the board | A label and a column always agree. New tasks, assignees, blockers and comments go to the issue, and come from it. |
| `test_work.py` | From a ready issue to its pull request | One agent works at a time. Its work becomes one pull request. Work that stopped goes to a person, or goes on. |
| `test_chats.py` | The chats of the tasks | A prepared chat waits for your start. A chat that made a ticket can work it. |
| `test_messages.py` | The texts between the board and the agent | The agent gets the whole ticket. The board reads the sections of a reply, and no text breaks the page. |
| `test_conflicts.py` | The commits of a pull request | The work is on top of the latest base. The agent resolves a conflict, and nobody loses a commit. |
| `test_handoffs.py` | Large issues | The work goes from chat to chat, and that has an end. An issue that is too large goes to **Needs info**. |
| `test_waiting.py` | An agent that waits | A question or an approval holds the run, and the run goes on after the answer. Other issues can start meanwhile. |
| `test_answers.py` | Answers from you | An answer in the chat, or a comment on the task, takes the work on. Nobody else can answer for you. |
| `test_needs.py` | What needs you | The tag `needs-you`, the status and the inbox agree, and the board calls you one time for each reason. |
| `test_checks.py` | Checks and reviews of an open pull request | The board waits for the checks. The agent repairs a failure, and does not try for ever. |
| `test_low_stakes.py` | The label `low-stakes` | The board merges only when CI passed, and when nothing speaks against it. |
| `test_limits.py` | The usage limit of an agent | The board pauses, asks the agent nothing, and goes on after the limit. |
| `test_cleanup.py` | What the work leaves on the machine | Worktrees, caches and Docker objects go when the work is over. Work that is not saved stays. |
| `test_reviews.py` | Reviews that others ask of you | A review gets its chat when the checks passed. The agent of a stranger's pull request waits for your start. |
| `test_triage.py` | The triage of an issue | The agent only reads. Its answer stays in Open-WebUI, and only you move the issue. |
| `test_features.py` | Larger features | An issue with `part-of:<branch>` starts from that branch, and its pull request goes into it. |
| `test_diagram.py` | The architecture diagram | The map fits the repository, its layout is clear, and it shows the tickets in work. |
| `test_webhook.py` | The webhook | Only the site can wake the board. The schedule takes over when no delivery arrives. |
| `test_dashboard.py` | The lists for Home and the dashboard | Each list shows your tasks. The dashboard on a Portal follows the boards, and a Portal that is down stops nothing. |
| `test_forges.py` | GitLab, Forgejo and Gitea | What these sites do in their own way. The other files test the same rules with GitHub. |
| `test_scope.py` | Which issues come to the board | The board has only the issues that the owner created, has, or is asked to review. |
| `test_own_tracker.py` | Another tracker | Issues, moves, comments and assignees go through the command of the repository's own tracker. |
| `test_jira.py` | Issues in Jira | The status and the label in Jira agree with the column. The user chooses each column of a status. The board has only the issues of its query. No agent starts because of a guess or an old answer. |

The other files help the tests:

- `banjo_bench.py` has the board, the machine and the scripted agent that all tests use. `conftest.py` gives them to pytest.
- `fake_github.py`, `fake_forges.py`, `fake_jira.py`, `fake_docker.py` and `fake_portal.py` are the stand-ins for the sites, Jira, Docker and the Portal.

To run the tests of one part, give its name: `owpp test banjo -- -k test_webhook`. The [test catalogue](../../../docs/reference/test-catalogue.md) says what each test checks.

### By hand

On a test repository:

1. Make a board with `/banjo`. The folder has a task for each open issue that concerns you, and the canvas shows the architecture.
2. Drag a task to another column. The label of its issue on the site changes, and its other labels stay.
3. Unassign a task, and then assign it to yourself. The assignees of its issue on the site change in the same way.
4. Add a task with **New task**, without choosing a column. The repository has a new issue with the label `needs-triage`, and the task has its number.
5. Write a comment on a task. It is on the issue. Write one on the issue. After a sync, it is on the task.
6. Label an issue `ready-for-agent`, with `WORK_ISSUES` off. After a sync, its task has an unread chat, and no agent works. The chat starts with the closed section **Instructions for the agent**, and then shows the ticket. Answer **start**. After the agent has finished and the next sync, there is a pull request.
7. Turn on `WORK_ISSUES`, and label an issue `ready-for-agent`. After a sync, its task is in **In progress**, and has a chat. The canvas marks the parts that change.
8. Wait for the agent. The task is in **In review**, and the pull request has the agent's text. In the chat of the task, that text is a folded section, and no tags show.
9. Merge the pull request. After a sync, the issue is closed, the task is in **Done**, and the worktree, the local branch and the folder `<checkout>-caches/issue-<number>` are gone.
10. Give an agent an issue that contradicts itself, and tell it in the issue not to use its tool for questions. The task comes to **Ready for human**. The status shows the question, the choices and the recommendation. The comment on the issue does not. Answer in a comment on the task. The task goes to **In progress** without a drag, the chat has your comment as its next message, and the agent goes on. Do it again, and answer in the chat: the task moves in the same way.
11. With `WORK_ISSUES` on, start an issue that leaves a decision open, and tell the agent in the issue to ask. The status shows the question, and the issue stays in **In progress**. The task has one comment with the question, and your inbox has one entry. After three syncs there is still one of each, and the issue on the site has none. Answer in the chat. The same agent goes on, and opens the pull request. Do it again, and answer with a comment on the task. The same agent goes on, and there is no new message in the chat.
12. Do that again with two ready issues and `WAIT_FOR_ANSWER_MINUTES` at `1`, and do not answer. The second issue starts after the next sync. Ask to stop the first one. It goes to **Ready for human**.
13. Type `/banjo-plan` with an idea that needs two steps. After your yes, the repository has two issues, and the site shows that the first one blocks the second one. With the label `ready-for-agent` on both, the second one is in **Blocked**. It starts only after the merge of the first one. GitLab needs a paid plan for blocking issues. Forgejo and Gitea need `internal_tracker.enable_issue_dependencies` turned on.
14. On an Open-WebUI that the site can reach, ask for the webhook. The status says `works`. Change a label on the site. The task moves in a few seconds.
15. Remove the webhook. It is gone from the settings of the repository.
16. As a user who is not an admin, look for the tool in a chat. It is not there.
17. Type `/banjo-help`, and ask why no agent starts on an issue that is not assigned to you. The answer gives the reason and what to do, and nothing on the board changes. Say that this is a mistake of Banjo. The model shows you the text of an issue, and waits for your yes.
18. Give a task a tag of your own, and drag it to **Ready for agent** with `WORK_ISSUES` off. After a sync, filter the tasks by `needs-you`: the task is there. Answer **start**. The tag `needs-you` goes, and your own tag stays. When the pull request is open and its checks passed, a sync brings the tag back, and the canvas shows ✋ on the parts of the issue. Merge, and sync. The tag is gone.
19. With `WORK_ISSUES` off, let a check of a pull request fail. After a sync, the status gives the name and the link of the check, and the chat of the task is unread. No agent works. Answer **start**. The agent repairs it, the tag goes, and the pull request has a new commit. It comes back when the checks passed. Do it again with `WORK_ISSUES` on: the task goes to **In progress** without an answer, and comes back to **In review** with a new commit.
20. As a collaborator, ask for changes on a pull request, with a comment on a line. After a sync, the chat of the task has both texts. Do the same from an account that cannot write to the repository. The status has only the link.
21. Turn on tool permissions, and put an issue that leaves a decision open in **Needs triage**. Ask for its triage in a chat. The task shows the questions, and nothing changes on the site. Ask again: the same answer comes back, and there is no new chat. Change the text of the issue, sync, and ask again. A new chat starts. Drag the task to another column, and sync. The folder `<checkout>-triage/issue-<number>` is gone.
22. In a repository with CI, label an issue `ready-for-agent` and `low-stakes`. After CI passes, the board merges the pull request, and the task is in **Done**.
23. While an agent works, merge a pull request that changes another file. The commits of the agent's pull request are on top of that merge.
24. While an agent works, merge a change of the same lines. In the chat of the issue, the board asks the agent about the conflict. After it, there is a pull request without conflicts.
25. Push a branch `feat/night` with a commit of its own. Ask in a chat to make an issue part of it, and label the issue `ready-for-agent`. The site shows the label `part-of:feat/night`, and the task has the tag. The pull request goes into `feat/night`, and has only the commits of the agent. Then start an issue without the label that clearly belongs to the feature. The agent asks, and builds nothing.
26. Label two issues, and let the agent reach its usage limit. The first task stays in **In progress** without the tag `needs-you`, and the second one waits. After the reset, the first one goes on in the same chat.
27. Add the three lists to Home, as in [Your tasks on Home](#your-tasks-on-home). Each widget shows your tasks. Drag a task from **Needs triage** to **Needs info**. In a minute, the widget shows the new column. Look as another admin who cannot open the folder: the lists are empty.
28. Let another person open a pull request with `Closes #<issue>`, and ask you to review it. While its checks run, the status lists it in `reviews_asked_of_you`, and there is no chat. After they passed, the task has a new chat that starts with the links and the text of the pull request. Answer **start**. The review has no remarks about format or lint. Give your review on the site, and sync. Do this on each site that you use. The tag `needs-you` is gone.
29. With a Portal as an MCP server, ask for the dashboard. The answer lists the screens, and no screen changes. Choose one. It shows the lists. Change a label on the site, and sync. The screen changes without a reload. Show something else on the screen, and ask Banjo to remove the dashboard. The other page stays. Show the dashboard again, stop the Portal, and sync. The board goes on, and the status has the reason. Start the Portal, and sync. The dashboard is up to date. With two boards, the screen opens with **All projects**. Select one project in the list, and then **All projects** again. Delete the folder of one board. After the next turn of the schedule, the project is gone from the screen.
30. Give an agent an issue with three large steps, and ask in the issue for a chat for each step. The task gets one chat after the other, and each new one starts with the handoff and the links. After the last one, there is one pull request with the commits of all. Then label an issue that asks for a whole new product. The task goes to **Needs info** with the tag `needs-you`, and its comment has the smaller issues. The comment on the site does not.
31. With a test project in Jira Cloud, and then in Jira Data Center, turn on `JIRA_ISSUES`, and type `/banjo`. The agent shows what the JQL query finds and a table of the statuses, and waits for your yes. Drag a task to each column. The status and the label in Jira follow. Make an issue that waits for another one. Jira shows **is blocked by** on the new issue. Move an issue to **Ready for agent**. The pull request is on the repository's site, and names the key. Merge it, and sync. The issue in Jira is done.

## Deploy

- Function type: **event**.
- `owpp deploy --only banjo --dry-run`, then without `--dry-run`.
