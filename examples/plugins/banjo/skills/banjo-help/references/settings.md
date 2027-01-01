# What the user can set and call

## The valves

An admin changes them in **Admin Panel > Functions > Banjo: Task Herder**. They apply to all boards of all users. To save them also starts a sync.

| Valve | Default | What it does |
| --- | --- | --- |
| `WORK_ISSUES` | off | On: starts an agent on each ready issue and on each pull request that needs a change, one at a time. Off: prepares a chat for each, in which the user starts the agent. |
| `WORK_ANY_ISSUE` | off | On: works each ready issue, whoever has it. Off: only those of the board's owner, unless the board was made for all issues. |
| `ASSIGN_NEW_ISSUES` | on | On: assigns an issue that a board makes to its owner, if the task has no other assignee. Off: to nobody, unless the owner assigned the task to themselves. |
| `MERGE_LOW_STAKES` | on | On: merges the pull request of an issue with the label `low-stakes` after CI passed. Off: Banjo never merges. |
| `MAX_RUN_MINUTES` | `120` | How long an agent that the board started can work in one chat. Then the issue goes to `ready-for-human`. |
| `WAIT_FOR_ANSWER_MINUTES` | `15` | How long an agent that waits for the user keeps the next issue from starting. |
| `MAX_REPAIRS` | `1` | With `WORK_ISSUES` on: how many times in a row Banjo starts an agent on a pull request that needs a change. With `0`, the user always starts it. |
| `REVIEW_PULL_REQUESTS` | on | On: makes a chat for each pull request of another person that the owner was asked to review, after all its checks passed. Off: makes none, and removes those without an answer. |
| `SYNC_INTERVAL_MINUTES` | `5` | How often the schedule reads the issues. `0`: only at the start, when the function is turned on, and when the valves are saved. The environment variable `BANJO_SYNC_MINUTES` changes the default. |

The other valves there come from owpp, which builds the plugin. `INSTALL_TOOLS`, `INSTALL_SKILLS`, `INSTALL_ARTIFACTS` and `INSTALL_PROMPTS` switch off what the function installs: without the tool, no board works. `SHARE_WITH_ADMINS` and `ACCESS_GROUPS` share the tool, the skills and the prompts with the other admins or with groups.

## The tool's methods

The schedule calls the same methods as a chat, so a step does the same from both.

| Method | What it does | It changes |
| --- | --- | --- |
| `board_status` | The boards as of the last sync: columns, reasons, agents that wait, what is left on the machine | nothing |
| `find_repos` | Searches for repositories on GitHub | nothing |
| `read_architecture` | The parts and the connections of the diagram | nothing |
| `create_board` | Makes a board, in a new folder or in one that the user has | Open-WebUI, and it can start agents |
| `sync_board` | Reads the issues and the comments now | tasks, and issues for new tasks |
| `create_issue` | Makes an issue. The first call only shows what it would make. | the issues |
| `move_issue` | Changes the state label. Refused while an agent works on the issue. | the issue |
| `assign_issue` | Assigns the issue to the owner, or takes it from them | the issue |
| `set_feature` | Makes an issue part of a larger feature, with the label `part-of:<branch>`, or takes it out of one | the issue, and the labels of the repository |
| `sync_issue_comments` | Copies the new comments of one issue, both ways | the issue and the task |
| `triage_issue` | Lets an agent read one issue in `needs-triage` and the code, and say "ready" or ask its questions | the task, and a copy of the code on the machine |
| `start_issue` | Starts an agent on a ready issue. With `WORK_ISSUES` off, prepares the chats. | the issue and the machine |
| `stop_issue` | Stops an agent that the board started, also one that waits for its usage limit. The issue goes to `ready-for-human`. | the issue |
| `resume_agents` | Ends the pause of a usage limit now, for all boards of the user | nothing |
| `submit_issue` | Rebases committed work onto the latest base, pushes it, and opens the pull request. If it conflicts, the answer names the files. | the repository |
| `follow_pull_requests` | Finishes merged issues, merges `low-stakes` ones after CI passed, reads the checks and the reviews of open pull requests, makes the chats for the reviews that the owner was asked for, and cleans up | the issues, the repository, the chats of the tasks and the machine |
| `recover_lost_runs` | Finishes runs that died with Open-WebUI | the issues, and it can open pull requests |
| `connect_webhook` | Makes the webhook on GitHub, or removes it | the repository's settings |
| `show_on_portal` | Lists the screens of the user's Portal, shows the dashboard of all boards on one, or removes it. Without a screen, it changes nothing. With `repo`, the screen opens with that project. | the screen, and a store on the Portal |
| `map_architecture` | Draws the diagram anew | the canvas |
| `update_architecture` | Changes some parts of the diagram | the canvas |

## What `board_status` shows

| Key | Meaning |
| --- | --- |
| `columns` | How many tasks each column has |
| `needs_you` | All that waits for the user, the longest wait first: the tasks with the tag `needs-you` |
| `stopped` | For each issue, why its work stopped, did not start, or why a change of its task failed |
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
- A machine with a checkout of the repository, a coding agent, and `gh`, signed in to GitHub. The sign-in is the one under **Git accounts**, in Open-WebUI's settings of the machine.
- Tool permissions on in Open-WebUI, only for a triage.
- Open WebUI Portal 0.7 or newer as an MCP server in Open-WebUI, only for a dashboard. The owner needs access to the connection, and the key of the Portal needs write access to all stores.
- With more than one worker, Redis.

## What it does not do

- Show a dashboard on a screen that the user did not choose.
- Start a triage by itself. Open-WebUI cannot force an agent to only read, and anybody can write an issue.
- Merge a pull request without the label `low-stakes`, or push to the base branch or to the branch of a feature. The agent has the user's own access, so a protected base branch is the only real guard.
- Write, approve or send a review on GitHub. It only helps the user with theirs.
- Assign an issue to another person: Banjo does not know who the users of Open-WebUI are on GitHub.
- Work on a repository whose code is not on GitHub. Its issues can be in another tracker, through a command that the setup writes.
