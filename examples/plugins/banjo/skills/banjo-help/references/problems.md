# What the user sees, and why

Call `board_status` first. The text in quotes is what Banjo says, there or on the task. For "what waits for me", give its `needs_you` list.

## No agent starts

Go through these in this order:

1. `WORK_ISSUES` is off. Then an agent never starts by itself. `waiting_for_your_start` has the chats: the user answers **start** there.
2. "No issue has the label ready-for-agent.": the issue is in another column. With two state labels, it is in `needs-triage`.
3. "No ready issue is assigned to you": the user assigns the issue to themselves, or an admin turns on `WORK_ANY_ISSUE`.
4. The issue is in `blocked`, because it waits for an open issue: see `wait_for_this_many_open_issues`. The blocking issue must be closed.
5. "An agent works on #… already": one at a time.
6. "The agent of #… waits for you": answer in its chat, or wait for `WAIT_FOR_ANSWER_MINUTES`.
7. "Agents are paused until …", or "#… goes on first: a usage limit stopped its agent.": the agent reached its usage limit. It goes on by itself after that time. To start it now, for example after they bought more usage, the user asks for `resume_agents`.
8. The last sync was before the change: at most `SYNC_INTERVAL_MINUTES`, or call `sync_board` and `start_issue`. With `SYNC_INTERVAL_MINUTES` at `0`, there is no schedule.
9. The schedule does not run: the function is off, the owner lost the permission to use automations, or the tool sandbox is on. The log of Open-WebUI has the error.

## An issue does not move

| The user sees | Why | What to do |
| --- | --- | --- |
| It is in `blocked` | An open issue blocks it | Close that issue, or remove the **blocked by** link on GitHub |
| It stays in `in-progress` | Its agent works, waits for the user, or is one that the user started: `MAX_RUN_MINUTES` does not end that one | Look at `waiting_for_your_answer`, and open the chat |
| The agent is finished in a chat that the user started or went on in, but there is no pull request | Its last answer does not have the text of the pull request, so Banjo does not take the work as finished. It can end with a question. | Answer the question, or ask the agent in the chat to finish. For finished work, call `submit_issue` with the number. |
| It went from `in-progress` to `needs-info` | Its agent found it too large for one pull request. `stopped` has the smaller issues that it recommends. | Make the smaller issues, or answer in the chat or with a comment on the task what to build |
| A task goes back | An agent works on it, another person than the owner moved it, or GitHub refused | `stopped` has the reason. Stop the agent with `stop_issue`. |
| The tag `needs-you` is missing, or does not go | An agent works on the task, the checks of the pull request run (`waiting_for_checks`), `WORK_ISSUES` is on for a ready issue, or the change was on GitHub or a deleted chat | Wait for the next sync, or call `sync_board` |
| A changed title or text on the task is gone | The issue wins | Change it on GitHub, or write a comment |
| A new task has no number | GitHub did not take the issue, or another person than the owner made the task | See `cards_without_an_issue`. The next sync tries again. |

## The dashboard on a Portal

| The user sees | Why | What to do |
| --- | --- | --- |
| "No Portal found." | No MCP server that is on, answers, and is shared with the owner has the tools of a Portal | An admin adds the Portal in Open-WebUI, with an address that ends with `/mcp`, or gives access to it |
| "No screen …" | The screen is off, or has another name | Open the Portal on the screen, and use a name from the list |
| "Several screens have that name. Use an id" | Two screens have the same name | Give the id from the list |
| "The dashboard is on another Portal." | The dashboard can be on one Portal at a time | Call `show_on_portal` with `remove`, then choose the new screen |
| "The Portal did not do …" | The Portal refused, such as a key without write access to stores, a screen that is not approved, or it is down | The text has the Portal's own reason |
| The dashboard is old | The last update failed, or the schedule does not run | Look at `portal` in `board_status` |
| "You have no board yet." | The dashboard shows boards, and there is none | Make a board with `/banjo` |
| The screen goes back to another project after a reload | The list changes the view only until then | Call `show_on_portal` with the screen and `repo`, so that it opens with that project |
| The screen shows something else | Somebody replaced the page. Banjo does not take the screen back. | Ask for `show_on_portal` with the screen again |

## The work stopped

The issue is in `ready-for-human`. When the user started the agent in a prepared chat, it can still be in `in-progress`.

| Reason | What happened | What to do |
| --- | --- | --- |
| "The work conflicts with the latest …" | The agent did not resolve a conflict with the base | Tell it in its chat what to keep. Or rebase in the worktree, and call `submit_issue` with the number. |
| "There is no branch … on GitHub." | The label `part-of:<branch>` of the issue names a branch that is not there | Push the branch, or correct the label. Then move the issue back. |
| "The issue is part of more than one feature" | It has two labels that start with `part-of:` | Remove one, and move the issue back |
| A question, with choices and a recommendation | The agent could not do the issue as it is written | Answer in the chat, or with a comment on the task. The same agent goes on, and the task moves by itself. The comment is public if the issue is. |
| "Your comment did not reach the agent: …" | The machine or its agent did not answer. The comment is on the issue. | Turn on the machine, and answer in the chat |
| "The work was not done after 6 chats. What is left: …" | The agent handed over again and again | Read the newest chat. Go on there, or make smaller issues. |
| "The agent made no commits." | The agent did nothing, and did not say why in the section for a question | Read the chat, and answer there |
| "The agent left changes that it did not commit." | The worktree has files that are not committed | Ask the agent in the chat to commit and finish |
| "The agent left the issue's branch." | The worktree is on another branch | Ask the agent to go back to `agent/issue-<number>` |
| "The agent was not done after … minutes." | `MAX_RUN_MINUTES` | Go on in the chat, or raise the valve |
| "The agent was stopped with stop_issue." | Somebody stopped it | Go on in the chat, or move the issue back |
| "The agent stopped with an error: see its chat." | The coding agent failed | Read the chat, then move the issue back |
| "The chat was deleted." | Somebody deleted the chat during the run | Move the issue back |
| "Open-WebUI stopped while the agent worked." | A restart or an update of Open-WebUI | Move the issue back: the worktree is still there |
| "Open-WebUI stopped while the agent waited for …" | The same, during a question. The text has the question. | Write the answer as a comment, and move the issue back |
| "The pull request was closed without a merge." | A person closed it | Write a comment that says what is wrong, and move the issue back |
| "The commits are pushed to …, but GitHub did not open a pull request" | GitHub refused the pull request | Read the rest of the text, then call `submit_issue` |

An answer goes on with the same work, in the same chat, and moves the issue to `in-progress`. To move the issue to `ready-for-agent` starts a new chat, which goes on from the worktree and gets the comments.

## The pull request needs a change

The issue is in `in-review`, and `needs_you` has the reason, with the kind `failure`.

With `WORK_ISSUES` on, Banjo starts the agent by itself, and the issue does not need the user. It needs them when `MAX_REPAIRS` tries in a row (default 1) did not help, when the agent found nothing to change, or when the issue is not assigned to them. An issue in `repair_waits_for_another_agent` starts when the agent at work is done.

| Reason | What to do |
| --- | --- |
| "The check … failed" | Answer **start** in the chat of the task, and the agent repairs it. For a check that failed by chance, run it again on GitHub. |
| "… asked for changes" | Answer **start** in the chat, or say there what to do differently |
| "Its checks cannot be read with the sign-in of `gh`" (the kind is `review`) | Look at the checks on GitHub. To let Banjo read them, sign out of GitHub under **Git accounts**, in Open-WebUI's settings of the machine. Then sign in again with the one-time code. |

If the chat has no message with the problem, load its page again. Banjo adds none after a question of the agent that has no answer yet.

## A review chat does not come

Somebody asked the user to review a pull request. `reviews_asked_of_you` in `board_status` says what it waits for.

| The user sees | Why | What to do |
| --- | --- | --- |
| The pull request is not in the list | It names no issue of the board, the request went to a team, `REVIEW_PULL_REQUESTS` is off, or the last sync was before the request | Ask the author to add `Closes #<number>`, ask for a review by name, or call `sync_board` and `follow_pull_requests` |
| "Its checks still run." or "No check ran yet." | Banjo waits for all checks, at least a minute for each commit, and 15 minutes when there are none | Wait |
| "Not all checks passed: …" | The author must repair them first. A canceled check counts as failed. | Wait for a new commit, or run the check again on GitHub |
| "It is a draft." | The author is not done | Wait until it is ready for review |
| "An agent reads another pull request first." or "Agents are paused until …" | One review at a time, or a usage limit | Wait |
| "The worktree … stays: …" | Somebody changed or committed something where the agent read | Keep or remove the change by hand. The next sync goes on. |
| The chat waits for **start**, with `WORK_ISSUES` on | The author cannot write to the repository | Look at the change, then answer **start** |

## The triage

| The user sees | Why | What to do |
| --- | --- | --- |
| "A triage needs Open-WebUI's tool permissions." | Without them, Open-WebUI approves all that the agent asks for | An admin turns them on, or sets `ENABLE_TOOL_PERMISSIONS=true` |
| "… is in …, not in needs-triage." | Only issues in that column get a triage | Move the issue there first |
| `unchanged` | The issue did not change since the last triage | Change the text, or write a comment, and ask again |
| "The agent gave no answer: see its chat." | It ended without "ready" and without questions, or somebody stopped it | Read the chat, and ask again |
| "Open-WebUI stopped during the triage." | A restart. The status says this about 25 minutes after the start. | Ask again |

## The machine and GitHub

| The user sees | What to do |
| --- | --- |
| "The GitHub CLI is not signed in" or "is not installed" | Install `gh` on the board's machine. Then sign in to GitHub under **Git accounts**, in Open-WebUI's settings of that machine. `gh auth login` in a terminal there does the same. |
| "The board's machine did not answer." | Turn on the machine, and look at its connection in Open-WebUI |
| "… was not done after 5 minutes." | A `git` or `gh` command hung: run it by hand on the machine |
| "… is not a checkout of …" | The `origin` of the folder is another repository |
| `webhook` says that no delivery arrived | Look at **Settings > Webhooks > Recent Deliveries** in the repository. A redirect or a 401 comes from a proxy that asks for a sign-in. After a 404 with more than one worker, restart Open-WebUI. |
| `left_on_your_machine` | It names what stays. Commit and push it, or remove it by hand. |

## Open-WebUI

| The user sees | What to do |
| --- | --- |
| "Tasks are off in Open-WebUI" | An admin turns on Tasks in the settings |
| "You need the permission to use automations" | An admin gives it to the user |
| The folder shows a list and no columns | In the folder's **Tasks**, choose **Board** under **Display options** |
| Comments do not arrive | An admin turns on comments in the settings |
| The inbox has no entry for a question | An admin turns on comments and notifications in the settings |
| A list on Home says "Open this artifact to allow its tools." | Click it, and allow the tool |
| A list on Home says that `builtin.search_tasks` is not available | An admin turns on Tasks in the settings |
| A list on Home does not show a task | The task is assigned to another person, is in another column, or is in a folder that the user cannot open |
| The tool or the prompts are not there | The user is not an admin, or the function is off |
