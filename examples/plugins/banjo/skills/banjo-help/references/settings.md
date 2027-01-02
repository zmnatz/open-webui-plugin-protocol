# What the user can set and call

## The valves

An admin changes them in **Admin Panel > Functions > Banjo: Task Herder**. They apply to all boards of all users. To save them also starts a sync.

| Valve | Default | What it does |
| --- | --- | --- |
| `WORK_ISSUES` | off | On: starts an agent on each ready issue and on each pull request that needs a change, one at a time, if the author of the issue can merge into the repository. For other authors, and when it is off: prepares a chat for each, in which the user starts the agent. |
| `WORK_ANY_ISSUE` | off | On: works each ready issue, whoever has it. Off: only those of the board's owner, unless the board was made for all issues. |
| `ASSIGN_NEW_ISSUES` | on | On: assigns an issue that a board makes to its owner, if the task has no other assignee. Off: to nobody, unless the owner assigned the task to themselves. |
| `MERGE_LOW_STAKES` | on | On: merges the pull request of an issue with the label `low-stakes` after CI passed. Off: Banjo never merges. |
| `MAX_RUN_MINUTES` | `120` | How long an agent that the board started can work in one chat. Then the issue goes to `ready-for-human`. |
| `WAIT_FOR_ANSWER_MINUTES` | `15` | How long an agent that waits for the user keeps the next issue from starting. |
| `MAX_REPAIRS` | `1` | With `WORK_ISSUES` on: how many times in a row Banjo starts an agent on a pull request that needs a change. With `0`, the user always starts it. |
| `REVIEW_PULL_REQUESTS` | on | On: makes a chat for each pull request of another person that the owner was asked to review, after all its checks passed. Off: makes none, and removes those without an answer. |
| `JIRA_ISSUES` | off | Experimental. On: a board can have its issues in a project in Jira, in the cloud or on a server of a company. Off: no board reads or changes Jira, and a board that has its issues there stops until it is on again. |
| `SYNC_INTERVAL_MINUTES` | `5` | How often the schedule reads the issues. `0`: only at the start, when the function is turned on, and when the valves are saved. The environment variable `BANJO_SYNC_MINUTES` changes the default. |

The other valves there come from owpp, which builds the plugin. `INSTALL_TOOLS`, `INSTALL_SKILLS`, `INSTALL_ARTIFACTS` and `INSTALL_PROMPTS` switch off what the function installs: without the tool, no board works. `SHARE_WITH_ADMINS` and `ACCESS_GROUPS` share the tool, the skills and the prompts with the other admins or with groups.

## The tool's methods

The schedule calls the same methods as a chat, so a step does the same from both.

| Method | What it does | It changes |
| --- | --- | --- |
| `board_status` | The boards as of the last sync: columns, reasons, agents that wait, what is left on the machine | nothing |
| `find_repos` | Searches for repositories on each site that a tool on the machine is signed in to, or only on the given `forge` and `host` | nothing |
| `read_architecture` | The parts and the connections of the diagram | nothing |
| `read_jira_stages` | The projects of a site of Jira, or the statuses of one project, and what a JQL query finds there | nothing |
| `create_board` | Makes a board, in a new folder or in one that the user has | Open-WebUI, and it can start agents |
| `sync_board` | Reads the issues and the comments now | tasks, and issues for new tasks |
| `create_issue` | Makes an issue. The first call only shows what it would make. | the issues |
| `move_issue` | Changes the state label. Refused while an agent works on the issue. | the issue |
| `update_jira` | Changes what one board takes from Jira: the JQL query, the columns that the statuses stand for, or the labels of new issues | the tasks, and agents can start |
| `assign_issue` | Assigns the issue to the owner, or takes it from them | the issue |
| `set_feature` | Makes an issue part of a larger feature, with the label `part-of:<branch>`, or takes it out of one | the issue, and the labels of the repository |
| `sync_issue_comments` | Copies the new comments of one issue, both ways | the issue and the task |
| `triage_issue` | Lets an agent read one issue in `needs-triage` and the code, and say "ready" or ask its questions | the task, and a copy of the code on the machine |
| `start_issue` | Starts an agent on a ready issue. With `WORK_ISSUES` off, prepares the chats. Without a number, it also only prepares a chat when the author of the issue cannot merge. | the issue and the machine |
| `stop_issue` | Stops an agent that the board started, also one that waits for its usage limit. The issue goes to `ready-for-human`. | the issue |
| `resume_agents` | Ends the pause of a usage limit now, for all boards of the user | nothing |
| `submit_issue` | Rebases committed work onto the latest base, pushes it, and opens the pull request. If it conflicts, the answer names the files. | the repository |
| `follow_pull_requests` | Finishes merged issues, merges `low-stakes` ones after CI passed, reads the checks and the reviews of open pull requests, makes the chats for the reviews that the owner was asked for, and cleans up | the issues, the repository, the chats of the tasks and the machine |
| `recover_lost_runs` | Finishes runs that died with Open-WebUI | the issues, and it can open pull requests |
| `connect_webhook` | Makes the webhook on the repository's site, or removes it | the repository's settings |
| `show_on_portal` | Lists the screens of the user's Portal, shows the dashboard of all boards on one, or removes it. Without a screen, it changes nothing. With `repo`, the screen opens with that project. | the screen, and a store on the Portal |
| `map_architecture` | Draws the diagram anew | the canvas |
| `update_architecture` | Changes some parts of the diagram | the canvas |

## What `board_status` shows

| Key | Meaning |
| --- | --- |
| `columns` | How many tasks each column has |
| `needs_you` | All that waits for the user, the longest wait first: the tasks with the tag `needs-you` |
| `stopped` | For each issue, why its work stopped, did not start, or why a change of its task failed |
| `jira` | The site, the project, the JQL query, the labels of new issues and the table of the statuses, for a board whose issues are in Jira |
| `outside_the_query` | Open issues with a task that the JQL query of the board does not find. No agent starts on them. |
| `features` | For each branch of a feature, its issues that are not finished |
| `wait_for_this_many_open_issues` | Issues that others block |
| `waiting_for_your_answer` | Agents that asked something or need an approval, with the chat |
| `triage` | For each issue in `needs-triage` or `needs-info` that had a triage: `answer` (`ready` or `questions`) with its `text`, `under_way`, or the `problem`. `outdated`: the title or the text of the issue changed after it. |
| `waiting_for_your_start` | Prepared chats without an answer yet |
| `waiting_for_checks` | Issues in review whose checks still run. They do not need the user yet. |
| `reviews_asked_of_you` | For each issue, the pull requests of other people that the user was asked to review: the link, the `chat`, and what the review `waits` for. Also a worktree of a review that could not be removed. |
| `repair_waits_for_another_agent` | Issues in review whose pull request needs a change. Banjo starts their agent when the one at work is done. |
| `low_stakes_not_merged` | For each `low-stakes` issue in review, why Banjo did not merge its pull request |
| `tasks_without_an_issue` | New tasks whose issue is not made yet, and why |
| `webhook` | `works`, or that no delivery arrived. Without the key, the board has no webhook. |
| `portal` | The screens that got the dashboard, and the `problem` if its last update failed. It is the same for each board: a user has one dashboard. Without the key, there is none. |
| `canvas`, `canvas_missing` | The diagram, or that there is none |
| `not_on_the_canvas` | A change of the architecture that an agent gave and that Banjo could not draw |
| `left_on_your_machine` | What the cleanup could not remove, and why |

## The sites

A board works with a repository on GitHub, GitLab, Forgejo or Gitea. Banjo has no sign-in of its own: it uses the command-line tool of the site, on the board's machine, as the user that the tool is signed in as. That user must be able to change issues and open pull requests.

| Value of `forge` | Site | Tool | Server | How to sign in |
| --- | --- | --- | --- | --- |
| `github` | GitHub | `gh` | Only `github.com` | **Git accounts**, in Open-WebUI's settings of the machine. `gh auth login` in a terminal there does the same. |
| `gitlab` | GitLab | `glab` | `gitlab.com`, or a server of its own | `glab auth login` in a terminal on the machine. Select the server there. |
| `forgejo` | Forgejo and Gitea | `tea` | `codeberg.org`, or a server of its own | `tea login add` in a terminal on the machine, with the address of the server |

`create_board` takes the site from `forge` and `host`. Without them, it looks at the address of the checkout's `origin`, then at the servers that the tools are signed in to, and then at the words `github`, `gitlab`, `forgejo` or `gitea` in the name of the server. If no name says it, and only one of `glab` and `tea` is installed, it takes that one. Otherwise it asks. The board keeps the site.

What does not work, or works in another way:

- **GitHub:** GitHub Enterprise does not work.
- **GitLab:**
    - Banjo has not been tested on a real GitLab server yet, only with the real `glab` against a stand-in. Tell the user this when they ask about GitLab, and recommend a test project first. If something fails there, a mistake of Banjo is likely.
    - Blocking issues need a paid plan. Without one, no issue is in `blocked`, and `create_issue` cannot make one wait.
    - Without a paid plan, an issue has one assignee. If somebody else has it, they keep it.
    - Internal notes do not come to the task.
    - GitLab runs a line such as `/close` in a text as a quick action. Banjo puts a backslash before it in all that it writes there, so nothing runs. To use a quick action, the user writes it on GitLab.
    - A member with the role Guest cannot change the labels of an issue, but can set them on a new one. No agent starts by itself on such an issue, because a Guest cannot merge.
    - A review does not say which commit it is about. A request for changes counts for the last commit when it was made after the last push.
    - A check is the pipeline of the merge request, and its failed jobs.
    - `glab` must be new enough for `glab auth status --all --output json`.
- **Forgejo and Gitea:**
    - There are no sub-issues, so no issue gets the label of a feature from a parent.
    - A repository can have issue dependencies off. Then no issue is in `blocked`.
    - The server does not let an issue close while others block it.
    - Only an admin of the repository can see who can write to it. If the user of `tea` is not one, Banjo trusts only the owner's own comments and reviews: an agent does not get those of other people. An agent also does not start by itself on a review that somebody else asks for.
    - The site does not say whether the last delivery of a webhook arrived.
    - After an update of Banjo, an old webhook does not get new events. `connect_webhook` makes it again.
    - `fj`, Forgejo's own tool, does not work, because it prints only text for people.

## Jira

With the valve `JIRA_ISSUES` on, a board can have its issues in a project in Jira Cloud, or in Jira Data Center or Server on a server of a company. It has only those that its JQL query finds. Branches, pull requests, checks and reviews stay on the repository's site. Banjo uses the REST API with `curl` on the board's machine, so that machine must reach the server.

The sign-in is the one of that machine. The token stays there. The first one of these counts:

1. A personal access token, for Data Center or Server 8.14 and later: the only line of `~/.config/banjo/jira/<server>.token`, such as `jira.example.com.token`.
2. The connection of the command `jira` (ankitpokhrel/jira-cli), when its settings have the same server and `JIRA_API_TOKEN` is set. The variable must be in the environment of Open Terminal or Tether, which can be without the profile of the user's shell. Banjo does not read the keychain, and does not use client certificates.
3. A line in `~/.netrc`: `machine <server> login <user> password <secret>`. In Jira Cloud these are the email and an API token without scopes. On a server of a company they are the user name and the password, if the server takes them.

- **The address** can have a path, such as `jira.example.com/jira`. Without an address, the setup uses the only Jira that the machine has a sign-in for. With several, the user chooses. From `~/.netrc`, it finds only names with `jira` or `.atlassian.net` in them.
- Banjo uses `https`, unless the user gives the address with `http://`. Then others on the network can read the token. For Jira Cloud, Banjo refuses it.

- **The query** is a part of the board. Each sync asks Jira for the keys of the open issues that it finds, and then reads those issues. Each one becomes a task, whoever has it. When an issue leaves the query, its task stays in its column, and no agent starts on it. An agent that works on it goes on.
- **New issues** from the board get the labels that the user chose for that. If the query does not find a new issue, `create_issue` says so.
- **The columns are the statuses of the project**, as the user chose in the setup. When columns share a status, the state label of the issue in Jira tells them apart. The status wins over the label. Without a label, an issue is never in `ready-for-agent` when that shares its status with other columns.
- A move of the board changes the status with a step of the project's workflow, and then the labels. When the workflow has no such step, the move fails, and the task goes back.
- A new issue has the type Task, if the project has it.
- An issue has one assignee. If somebody else has it, they keep it.
- The "is blocked by" links fill `blocked`. An issue gets the label `part-of:` from its parent, such as its epic. Jira Data Center and Server give no epic there, so only sub-tasks get it.
- Jira does not say who can merge. So each ready issue of a user of the Jira site counts, and the comments of those users go to the agent. Issues of customers of a service desk and of apps get a prepared chat, and their comments do not go to the agent. Jira Data Center and Server do not say who is a customer or an app: there, each person counts as a user.
- Comments that only a role or a group can see, and internal notes, do not come to the task. On Data Center and Server, Banjo asks for the internal mark of a service desk, but the documentation of Jira does not promise it: the user must test this on a service desk project.
- Texts change between Markdown and the markup of Jira. Tables and pictures can look different there.
- A status that is new in the project is `needs-triage`, or `done` if Jira counts it as done, until `update_jira` gives it a column.
- The webhook of the repository does not report Jira: the board reads it on its schedule.
- Several boards can share a project, but not with the same query. Banjo cannot see that two queries overlap.
- Support for Jira is experimental. Banjo has been tested only against a stand-in for Jira, not on a real site of either kind. Tell the user this when they ask about Jira, and recommend a test project first.

## Limits that are not valves

- One agent at a time on each board, for runs that the board starts. The exception is an agent that waits.
- At most five new prepared chats in one sync.
- At most six chats, one after the other, work on one issue.
- A triage can take 15 minutes. It does not count as the one agent of the board.
- One review that Banjo starts at a time on each board. It does not count as the one agent of the board. It can take `MAX_RUN_MINUTES`.
- A command on the machine can take five minutes.
- A person's move of a task stays for 60 seconds before a sync puts it back, so that it can reach the issue.
- One board for each repository and user. Several users can each have one: the label `in-progress` keeps the others away from an issue.

## What Banjo needs

- An admin, because the tool, the prompts and the skills are private. The owner needs the permission to use automations.
- Open-WebUI's Tasks on, and its tool sandbox off. Canvases must be on for the diagram, comments for the comments, and both comments and notifications for the entries in the inbox.
- A machine with a checkout of the repository, a coding agent, and the command-line tool of the repository's site, signed in (see [The sites](#the-sites)).
- Tool permissions on in Open-WebUI, only for a triage.
- Open WebUI Portal 0.7 or newer as an MCP server in Open-WebUI, only for a dashboard. The owner needs access to the connection, and the key of the Portal needs write access to all stores.
- With more than one worker, Redis.

## What it does not do

- Show a dashboard on a screen that the user did not choose.
- Start a triage by itself. Open-WebUI cannot force an agent to only read, and anybody can write an issue.
- Merge a pull request without the label `low-stakes`, or push to the base branch or to the branch of a feature. The agent has the user's own access, so a protected base branch is the only real guard.
- Write, approve or send a review on the site. It only helps the user with theirs.
- Assign an issue to another person: Banjo does not know who the users of Open-WebUI are on the site.
- Work on a repository whose code is on another kind of site, such as Bitbucket, or on GitHub Enterprise. Only the issues can be elsewhere: in Jira ([Jira](#jira)), or in another tracker through a command that the setup writes.
