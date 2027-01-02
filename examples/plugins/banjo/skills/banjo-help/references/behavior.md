# What Banjo does by itself

The issue is the source of truth, and the task shows it. Banjo acts as the owner of the board: with their Open-WebUI account, and with the sign-in that `git` and the command-line tool of the repository's site (`gh`, `glab` or `tea`) have on their machine. In these pages, "the site" is GitHub, GitLab, Forgejo or Gitea, and a pull request is a merge request on GitLab. What is different on each one is in [settings.md](settings.md#the-sites). It merges a pull request only for an issue with the label `low-stakes`.

## When it does something

| What happens | What Banjo does | When |
| --- | --- | --- |
| The schedule's turn | All steps below, for each board | Every `SYNC_INTERVAL_MINUTES`. With a webhook that works, it reads the site only once an hour, and finishes work that is here at each turn. |
| The site sends a delivery to the webhook | All steps below, for that board | At once |
| The owner moves a task | Changes the label of the issue | At once |
| The owner assigns a task to themselves, or takes it from themselves | Does the same to the issue | At once |
| The owner adds a task | Makes an issue from it | At once |
| The owner writes a comment on a task | Sends it to the issue. If the agent of the task has an open question, the comment also answers it. | At once |
| Somebody writes in the chat of a task, or its agent finishes an answer | Moves the task, or opens the pull request. When the owner writes there, a task in `ready-for-human` goes to `in-progress`. Updates the tag `needs-you`, also when an agent that the user started there asks something or stops. | At once |
| Open-WebUI starts, the function is turned on, or an admin saves its valves | All steps, for all boards | At once |
| The plugin is updated | All steps, for all boards | At the next turn |

The steps, in this order:

1. Read the open issues in the owner's scope, put each task in the column of its label, make issues from new tasks, and copy comments.
2. Make the chats for the reviews that the owner was asked for. Follow the pull requests: finish the issues of merged ones, clean up, and read the checks and the reviews of the open ones. With `WORK_ISSUES` on, start the agent on one that needs a change.
3. Recover runs that died with Open-WebUI, and go on with a run that a usage limit stopped, after the limit.
4. Open the pull requests of work that an agent finished in its chat with the user.
5. Start the next ready issue. With `WORK_ISSUES` off, prepare the chats instead.

New chats in the board's folder start in the checkout. A sync sets the folder's machine and directory again if it has no directory, or one that only contains the checkout, such as the home folder. A directory inside the checkout or elsewhere stays, and so does another machine: the user changes it in the folder's settings.

## Which issues come to the board

By default, the board pulls only the open issues in the owner's scope:

- The owner created the issue.
- The issue is assigned to the owner.
- The owner is a requested reviewer of a pull request that names the issue.

Other open issues stay on the site. With `WORK_ANY_ISSUE` on, or when the board was made for all issues, all open issues come to the board. A repository with another tracker keeps the issues that the tracker's command lists.

## The columns

| Column | An issue is in it when it |
| --- | --- |
| `needs-triage` | is open, and has this label, no state label, or more than one |
| `needs-info` | is open, and has only this state label. Banjo also puts an issue here when its agent found it too large. |
| `blocked` | is open, waits for another open issue, and is not in progress or in review. There is no label for it. |
| `ready-for-agent` | is open, and has only this state label. An agent can start. |
| `ready-for-human` | is open, and has only this state label. Banjo also puts an issue here when an agent stopped. |
| `in-progress` | is open, and has only this state label. Banjo sets it when an agent starts. |
| `in-review` | is open, and has only this state label. Banjo sets it when the pull request is open. |
| `done` | is closed, and is not in `wontfix`. There is no label for it. |
| `wontfix` | is open, and has only this state label, or is closed with this label. On GitHub, also when it is closed as not planned or as a duplicate. |

- A move to `done` closes the issue. A move to `wontfix` sets the label, and does not close the issue on its site. A move from a finished column to an open one opens the issue again.
- A task in `blocked` goes to the column of its label when no open issue blocks it any more. A move of the task changes that label, and the task goes back to `blocked`. Nobody can move a task into `blocked`: the user adds or removes the link on the site: **blocked by** on GitHub and GitLab, and a dependency on Forgejo and Gitea.
- A move keeps all labels that are not states.
- Only the owner's moves count. The task goes back when another person moved it, when an agent works on the issue, or when the site refuses.
- A change of the title or the text on the task is overwritten. A person changes them on the site.
- A new task becomes an issue only when the owner adds it in the board's folder. Without a chosen column, it goes to `needs-triage`, and so does one in a column of work that is under way or finished. A task of another person stays without an issue.

## Features on a branch of their own

The label `part-of:<branch>` on an issue, such as `part-of:feat/night`, says that it is part of a larger feature, which is built on that branch. The task has a tag with the same name, and its first line says it.

- The work starts from that branch, and the pull request goes into it. Rebases, a triage and a `low-stakes` merge use it too. After that merge, the issue is `done`.
- The label comes from a person on the site, from `set_feature`, from `feature` in `create_issue`, or from the tag on a new task. At a sync, a sub-issue without one gets the label of its open parent, if nobody works on it yet. To take it out, remove the link to the parent too. Forgejo and Gitea have no sub-issues.
- A tag that somebody changes by hand on the task of an issue goes back. The label decides.
- The agent of an issue without the label hears which features there are. If the issue clearly belongs to one, it stops with a question. The user adds the label, and moves the issue to `ready-for-agent` again.
- A change of the label before the pull request opens moves the work to the new branch, without the commits of the old one. An open pull request keeps its base: a person changes that on the site.
- No work starts with two such labels, or when the branch is not on the site.
- Banjo does not make the branch of a feature, and does not open the pull request that brings a complete feature into the base branch. The user does.

## The triage

Only a person starts it, with `triage_issue` in a chat, for one issue in `needs-triage`. The schedule never does.

- An agent reads the issue, the comments that a worker gets too, and a copy of the base branch at `<checkout>-triage/issue-<number>`, which is not a Git repository. It ends with "ready", or with its questions.
- Its permission mode is Ask, and Banjo refuses each request for approval at once. So it needs Open-WebUI's tool permissions. This is not a full guard: some agents do not ask, and the user's own settings for the agent can allow commands.
- The answer is on the task, above the text of the issue, while the issue is in `needs-triage` or `needs-info`. It is also in `board_status`. It does not go to the site.
- The issue does not move. A person moves it.
- A second call gives the same answer, until the title, the text or a comment that the agent reads changes. A run without an answer does not count.

## How an agent starts

An issue can start when all of these are true:

- Its column is `ready-for-agent`.
- It is assigned to the owner of the board. This does not count with `WORK_ANY_ISSUE` on, or when the board was made for all issues.
- No open issue blocks it (the links on the site, see "The columns").
- With `WORK_ISSUES` on: no other agent works on this board. One that has waited for the user longer than `WAIT_FOR_ANSWER_MINUTES` does not count.

- With `WORK_ISSUES` on: the author of the issue can merge into the repository. Banjo asks the site each time:
    - on GitHub, the permission of the author is `write` or `admin`. Maintain counts, and Triage does not.
    - on GitLab, they are a Maintainer or Owner. A Developer counts when the target branch is not protected, or lets developers merge.
    - on Forgejo and Gitea, they can write to the repository. Banjo knows it only when the user of `tea` is an admin of the repository.
    - The owner of the board always counts. An imported issue on GitLab, Forgejo or Gitea never does. Another tracker does not tell it, so all its issues count.

An issue whose author does not count gets a prepared chat, as with `WORK_ISSUES` off, and has the tag `needs-you`. The user reads the issue, and answers **start** there. `start_issue` with the number of the issue starts it too. The same rule applies to a pull request that needs a change.

The oldest issue starts first. Each board has its own turn: two boards can each have an agent at work.

**With `WORK_ISSUES` off** (the default), no agent starts by itself. Each issue that can start gets a chat on its task, which shows as unread. The agent starts when the user answers **start** there. A sync prepares at most five new chats. A chat that the user deleted comes back only after `start_issue` with the issue's number. The user can start several at the same time.

**With `WORK_ISSUES` on**, Banjo sets the label `in-progress`, and starts the agent, if the author can merge.

In both cases, the agent works in a worktree at `<checkout>-worktrees/issue-<number>`, on the branch `agent/issue-<number>`, from the latest commit of the board's base branch, or of the branch of the issue's feature. The user's own checkout does not change. A ticket that was made in a chat with a coding agent on the board's machine is worked in that chat.

## What the agent gets

- The issue's title, link and text.
- The owner's comments, and those of people whom Banjo trusts. On a public repository, other people's comments are not given to it. The trusted people are:
    - on GitHub, the owner, the members and the collaborators of the repository
    - on GitLab, the members with the role Developer or higher
    - on Forgejo and Gitea, those who can write to the repository. Banjo knows them only when the user of `tea` is an admin of the repository. Otherwise it trusts only the owner.
- Instructions: follow the repository's `AGENTS.md` or `CLAUDE.md`, test, review, commit, do not push, and end with the text of the pull request. The user sees them in the closed section at the top of the chat.
- The architecture diagram as data.
- In a later chat of a large issue: the last handoff, and links to the chats before it.

It has the tool permission mode that the owner has in Open-WebUI. Banjo does not widen it.

## While it works

- The agent can ask a question, or wait for the approval of a tool. The issue stays in `in-progress`, and `board_status` shows it under `waiting_for_your_answer`, with the link to the chat. The user answers there, or answers a question with a comment on the task, and the same agent goes on. No time limit ends the wait.
- After `WAIT_FOR_ANSWER_MINUTES`, the next ready issue can start. After the answer, both agents work.
- A run ends after `MAX_RUN_MINUTES`. The time that it waited for the user does not count. This applies only to runs that the board started.

## Large issues

The agent judges the size of each issue before it builds. Most fit in one chat.

- **Too much for one chat, but not for one pull request:** the agent does one step, commits it, and ends its answer with the section **Handoff**, which says what is done and what is left. Banjo then starts the next chat on the same task, with a new agent, in the same worktree and on the same branch. The chats run one after the other. The last one ends with the text of the one pull request.
- The next chat starts by itself, also with `WORK_ISSUES` off. Between two chats of a run that the board started, no other issue starts. The task does not need the user, and the site shows nothing of the steps.
- At most six chats work on an issue. After that, it goes to `ready-for-human`. `MAX_RUN_MINUTES` applies to each chat that Banjo starts.
- Banjo follows only the newest chat of the task. The user writes there.
- **Too much for one pull request, or a person must break it down or decide first:** the agent builds nothing, and ends with the section **Too large for one issue**. Banjo moves the issue to `needs-info`, and calls the user with the recommendation, as a `question`. The issue gets a short public comment without the recommendation. If it has a pull request already, it goes to `ready-for-human` instead.
- After that, the user makes smaller issues (`/banjo-plan` helps), or makes the issue smaller and moves it to `ready-for-agent`. An answer in the chat or with a comment on the task lets the same agent go on, and the task goes to `in-progress`.
- The agent decides on the size. Banjo does not measure how full a chat is.

## At a usage limit

A coding agent can reach the usage limit of its account, such as the 5-hour window of Claude. Banjo then pauses that agent on its machine, for all boards of the owner that use it.

- The issue that it stopped stays in `in-progress`. It gets no comment, and it does not need the user. `board_status` has the message of the agent in `stopped`, and the end of the pause in `paused`.
- No other issue starts, and no repair of a pull request. Tasks, comments and pull requests go on.
- Banjo reads the time in the message. Without a time and a time zone, it tries again after an hour.
- After that time, the next turn of the schedule asks the agent to go on, in the same chat and worktree. If the limit is still there, the pause starts again.
- To go on earlier, the user writes **go on** in the chat of the stopped task, or asks for `resume_agents`. An answer that the agent finishes in the chat of a task ends the pause.
- To give up on the issue, the user asks for `stop_issue`.
- With `WORK_ISSUES` off, or in a chat where the user started the agent, Banjo does not go on by itself: the user does that in the chat.

## How it ends

1. The agent ends its answer with the text of the pull request. In a chat where the user started the agent, or went on with it, this text is the sign that the work is finished: without it, Banjo does nothing. A run that the board started is also finished without it, unless the agent ended with a question, a handoff or **Too large for one issue**.
2. Banjo checks the worktree: all files are committed, the branch is the right one, and it has at least one commit.
3. It rebases the commits onto the latest base. If they conflict, it asks the agent in the same chat to resolve that, two times at most. After that, or when the agent asks something, a person gets the issue. An open pull request is not rebased.
4. It pushes the branch, and opens a pull request into the base branch, or into the branch of the issue's feature. It adds `Closes #<number>` if the text has no such words, and a line that says that an AI wrote it.
5. It sets `in-review`. Later commits of a finished answer in the same chat go to the same pull request.
6. It reads the checks and the reviews at each sync, and waits for the user (see below).
7. After the merge, it closes the issue, also when the base branch is not the default one.

When a run that the board started fails or is stopped, the issue goes to `ready-for-human`, and gets a short public comment without the reason. When the user started the agent in a prepared chat, the issue stays in its column, and they go on in the chat. A pull request that is closed without a merge also sends its issue to `ready-for-human`. In all cases, the reason is in `board_status`, under `stopped`.

An agent that cannot do an issue ends its answer with the section **A question for you**, and stops. This is not the same as an agent that waits. In a run that the board started, no pull request opens, commits stay in the worktree, and the question is the reason in `stopped`. The public comment does not have it. If the answer also has the text of the pull request, the pull request opens, and the question is only in the chat.

To answer a question, the user writes in the chat or a comment on the task (see "Comments"). The task goes to `in-progress`, and the same agent goes on in the same chat. Nobody drags the task.

To try again, move the issue to `ready-for-agent`. The agent gets a new chat, the same worktree and the new comments.

If Open-WebUI restarts during a run, Banjo sees that after about five minutes. It opens the pull request if the work was finished. Otherwise a person gets the issue.

## Whose turn it is in `in-review`

| The pull request | The task |
| --- | --- |
| Checks still run, or the last push was less than a minute ago and there are no checks yet | Does not need the user. `board_status` lists it under `waiting_for_checks`. |
| A check failed, or a reviewer asked for changes to the last commit | Goes to `in-progress` when Banjo starts the agent on it. Otherwise it needs the user, with the kind `failure`, and the reason has the names and the links. |
| All checks passed, or there are none | Needs the user, with the kind `review` |

- For a failed check or a requested change, Banjo adds a message for the agent to the chat of the task. The new commits go to the same pull request.
- With `WORK_ISSUES` on, Banjo sets `in-progress` and starts the agent on that message. It waits while another agent works on the board (`repair_waits_for_another_agent`), and comes before the next ready issue. When the agent is done, the issue goes back to `in-review`. When it stops before that, the issue goes to `ready-for-human`.
- Banjo starts it at most `MAX_REPAIRS` times in a row (default 1). The count starts again when the pull request is ready for a review. A higher value also starts an offer that waits. It does not start it again for the same problem when the agent made no commit. It also does not start it on an issue that is not the owner's, unless the board works all issues or `WORK_ANY_ISSUE` is on.
- With `WORK_ISSUES` off, after `MAX_REPAIRS` tries, on an issue that is not the owner's, or when its author cannot merge, the message is an offer: the user answers **start** there.
- The message has the name and the link of a failed check, never its output. It has the text of a review and its comments on lines only from the people whose comments the agent gets (see "What the agent gets"). A request for changes of another person does not hold the pull request: the reason of the `review` has its link.
- After new commits, an older request for changes does not hold the pull request either. The reason names it.
- While the user did not answer an offer, the message changes with the pull request. When nothing is wrong any more, it says so. Banjo adds nothing while an agent works in the chat, or after a question that waits for an answer.
- A canceled check counts as failed, unless there is a newer run of it.

### A review that the owner was asked for

This is for a pull request of another person, on each site. On GitLab, the author can be a reviewer too, and that does not count. With `REVIEW_PULL_REQUESTS` on, Banjo makes a review chat on the task of the issue when all of these are true:

- The owner of the board is a requested reviewer, and did not give the review yet. GitLab, Forgejo and Gitea list a reviewer also after the review: Banjo reads there whether the request is still open. A request to a team does not count.
- The pull request is open and not a draft.
- No check failed or still runs, and Banjo has known the commit for a minute. Without any check, it waits 15 minutes, and then takes it that the repository has no CI.
- The pull request is for an issue with a task on the board: its branch is `agent/issue-<number>`, or its text has words that close an issue on its site, such as `Closes #12`, and on GitLab also `Implements #12`. With another tracker, its branch, title or text has the key.
- If the owner neither created nor is assigned to the issue, somebody @mentioned the owner in a comment on the issue or replied to one of their comments. Until then, the issue is on the board, and Banjo makes no review chat.

What happens then:

- The chat starts with the links to the issue and the pull request, and the text of the pull request. Then come the issue and the instructions, which ask for a review at a high level: the issue, the design, the standards, the risks, the tests. They leave out format, lint and other small remarks.
- With `WORK_ISSUES` off, the user answers **start**. With it on, the agent starts by itself, but only when the author of the pull request is one of the trusted people (see "What the agent gets"). For others the user starts it, because the agent reads their text and code on the user's machine.
- A review that Banjo starts waits for the end of a usage limit, and for another review. It does not wait for an agent that works on an issue.
- The agent reads in a worktree at `<checkout>-reviews/pull-<number>`, with the permission mode Ask. In a run that Banjo started, each request for approval is refused. This is not a full guard.
- When a usage limit, an error or a restart stops a review, the user writes **go on** in its chat. The review does not go on by itself.
- Nothing goes to the site, and the issue does not move. The user writes the review on the site. After that, or when nobody asks for it any more, the task does not need them for it.
- There is one chat for each request. New commits start no other one, but a chat without an answer is replaced. A new request after a review makes a new chat.

### Low stakes

With `MERGE_LOW_STAKES` on, Banjo merges the pull request of an issue with the label `low-stakes`. Everybody who can label an issue can add the label.

- At least one check must have passed, and none can have failed or still run. A skipped check is not a passed one. The commit must be five minutes old for Banjo.
- It uses a squash merge, or else another way that the repository allows. When the site refuses the merge, for example because of a conflict, the issue gets a comment with the reason.
- It does not merge a draft, a change of the files that configure CI, a pull request with a request for changes, or a branch that differs from the worktree.
- The files that configure CI are:
    - on GitHub, `.github/workflows/` and `.github/actions/`
    - on GitLab, the project's CI configuration file, `.gitlab-ci.yml`, and each YAML file with `gitlab-ci` in its path or in a folder `.gitlab/`, `ci/` or `.ci/`
    - on Forgejo and Gitea, `.forgejo/`, `.gitea/`, `.github/workflows/`, `.github/actions/` and `.woodpecker`
- Without CI, it ignores the label after 15 minutes, says so on the issue, and a person merges.
- While it waits for CI to merge, the task does not need the user. `low_stakes_not_merged` says why it did not merge.
- With `WORK_ISSUES` on, a failed check also starts the agent, as above.

## What needs the user

Each task that waits for the board's owner has the tag `needs-you`. `board_status` lists them under `needs_you`, the longest wait first, with the kind, the question or the reason, the minutes, and the link to where the user acts.

| Kind | The task | The tag goes when the user |
| --- | --- | --- |
| `start` | is in `ready-for-agent`, and the user starts its agent | starts the agent, moves the task, or deletes the prepared chat |
| `question` | has an agent that asks something, that ended its reply before the work was done, or that found the issue too large | answers in the chat or with a comment on the task, or moves the task |
| `approval` | has an agent that needs approval for a tool | approves or refuses it |
| `failure` | has an agent that stopped before the work was done, or a pull request with a failed check or a request for changes | writes in its chat, or moves the task |
| `review` | is in `in-review`, and its checks passed or it has none | merges the pull request, or asks the agent for a change. A close without a merge makes it a `failure`. |
| `review` | has a pull request of another person that the owner was asked to review, and its review chat is there | gives the review on the site. The tag goes at the next sync. |

- A task does not have the tag while its agent works, or while the checks of its pull request run.
- An issue that a person put in `ready-for-human`, and that no agent worked, does not have it.
- With `WORK_ISSUES` on, a ready issue waits for the board, so it does not have it. It has it when its author cannot merge.
- The tag changes at once when the user acts in Open-WebUI. After a change on the site, or a deleted chat, it changes at the next sync.
- Banjo sets and removes only this tag and the one that starts with `part-of:`. A change of it by hand on an issue's task does not stay. Other tags stay. The issue gets no label for `needs-you`.

For a `question`, an `approval` or a `failure`, Banjo also calls the user:

- It writes one comment on the task, with the question or the reason and a link to the chat, and adds one entry to their inbox in Open-WebUI. More syncs do not repeat it. A deleted comment does not come back.
- The comment and the entry are from "Banjo". The comment never goes to the issue. People who can open the folder can read it.
- For that name, Banjo makes an account at its first call. It is archived and has no password, so nobody can sign in with it. In the list of users, an admin sees it with the other archived users. If an admin deletes it, its old comments show "Unknown User", and the next call makes it again. Comments from a version before this keep "Unknown User".
- A reply of the user on the task is published on the issue. It answers a `question`, but approves nothing. The chat is the place for private details.
- While the user talks with an agent in its chat, only the first reply without a section for its question brings a comment.
- A failed check or a request for changes on the last commit is a `failure`, so it brings one. A talk in the chat about the same problem does not bring another one.
- A `start` and a `review` bring none. Neither does an issue in `ready-for-human` without a known reason.
- Without comments in Open-WebUI there is no comment and no entry. Without notifications there is only the comment. The tag and `needs_you` work all the same.
- The first sync after an update from a version without this calls the user for each task that waits already.

## The lists for Home

Banjo installs three artifacts, each with a Home widget: **Banjo: needs you** (the tag `needs-you`), **Banjo: in work** (`in-progress` and `in-review`) and **Banjo: triage** (`needs-triage` and `needs-info`).

- The user opens one in **Library > Artifacts**, allows its tool `builtin.search_tasks`, and selects **Add to Home** in its menu.
- It shows the tasks of the person who looks: those in folders that they can open, assigned to them or to nobody. It reads Open-WebUI's tasks, not the machine or the site, so it is as new as the last sync. An open list looks again each minute.
- A task in it is not a link, because Open-WebUI lets no page with a tool open one. A `+` after the number means that there can be more tasks.
- From a column with the name "In progress", it shows only titles that start with an issue number. Ordinary folders have that column too.
- Only admins can open the lists, unless `ACCESS_GROUPS` names a group.

## The dashboard on a Portal

It is off until the user asks for `show_on_portal`. Open WebUI Portal shows pages on tablets and other screens, and Open-WebUI reaches it as an MCP server. Banjo knows it by its tools, and not by its name.

- The user chooses a screen that is on. The dashboard replaces what the screen shows. More screens of the same Portal can have it too. The dashboard can be on one Portal at a time.
- A user has one dashboard, for all their boards. A new board comes to it by itself. There is no dashboard with only some of the boards.
- With more than one board, it opens with `All projects`, and a list at the top of the screen goes to one project. In `All projects`, the numbers count all, and each task and sheep has the name of its project, with the owner when two repositories have the same name. The list changes only its own screen, until a reload. With `repo`, `show_on_portal` makes a screen that opens with that project, such as for a TV without touch. With one board, there is no list.
- The page is a pasture with Banjo the sheepdog. Each open task in `incoming`, `work` or `needs` is a sheep with its number in one of four zones: `Incoming` (`needs-triage`, `needs-info`, `blocked`), `Ready` (`ready-for-agent`, `ready-for-human`), `In progress` and `In review`. A sheep walks to its zone when its column changes, and leaves through the gate when its task is done or gone. The gate shows the count of `done`.
- Each zone shows at most 4 sheep, and its number counts all tasks in its columns. A task that needs the user has a red tag with `!`, and Banjo holds the number of the first task in `needs`. A task whose agent is at work hops, a task whose checks run has a turning mark, and a `blocked` task sleeps. The sky is night, dusk or day by the hour of the clock on the screen.
- Under the pasture are four lists: what needs the user, the work (`in-progress` and `in-review`), the new issues (the columns before `in-progress`, including `blocked`, without the tasks that need the user), and the reviews that the user was asked for. Each list has at most 30 entries, and the number of all. The new issues start with the newest. In `All projects`, the projects take turns in the lists, and what needs the user starts with the longest wait of all. The `Reviews asked of you` list hides when it is empty, and long lists turn their pages every 9 seconds.
- It shows the titles of all boards, also of private repositories, and not the questions of agents or the reasons of a failure, because everybody near the screen can read it.
- Banjo updates it after each step that can change a task, and at each turn of the schedule. It changes only a store on the Portal, which the page reads. So it never takes back a screen that shows something else by now. To get the dashboard back, the user asks for it again.
- The time on it is from the last update of any board, and turns orange after two hours without one.
- No step waits for the Portal. If it does not answer, `portal` in `board_status` has the `problem`, and the next update tries again.
- To remove it empties the store, and clears the screens that still show it. `not_cleared` names those that could not be cleared: a page that is still there shows "No board". When the Portal does not answer, nothing is removed, and the user asks again later. Only an admin of the Portal can delete the store. One project cannot be removed alone. When the user deletes the folder of a board, the project leaves the dashboard at the next turn of the schedule.

## Comments

- Each comment on an open issue comes to its task, with its author. A later edit comes too.
- Only the owner's own comments go from the task to the issue, under their name. Everybody who can see the issue can read them. An edit or a deletion on the task does not reach the site.
- When a task needs the user with the kind `question`, the owner's comment on it is the answer. A run that waits goes on with it. For an agent that stopped, it is the next message in its chat. The task goes to `in-progress`, also from `in-review`, and also with `WORK_ISSUES` off.
- The first comment is the answer. Another one while the agent works goes only to the issue. A comment of another person, or one written on the site, is no answer.
- The comments with which Banjo calls the user stay in Open-WebUI.
- Comments must be on in Open-WebUI. Comments on the tasks from before the board had this feature stay in Open-WebUI.

## The webhook

It is off until the user asks for `connect_webhook`. The site must reach Open-WebUI with `https`: `github.com`, `gitlab.com` and `codeberg.org` from the internet. The user of the site's tool must be an admin of the repository. Banjo accepts only requests that show that board's secret: GitHub, Forgejo and Gitea sign the request with it, and GitLab sends it as a token. It takes no data from the request, and reads the site itself. A proxy must let `POST` requests through to `/banjo/github/`, `/banjo/gitlab/` or `/banjo/forgejo/`.

| Site | The webhook reports |
| --- | --- |
| GitHub | issues, comments, **blocked by** links, sub-issues, pull requests, reviews and the end of checks |
| GitLab | issues, comments, merge requests and pipelines |
| Forgejo and Gitea | issues, comments, pull requests, reviews and the end of Actions runs, as far as the server knows these events |

What the webhook does not report shows after the hourly look. While a pull request waits for its checks or for a change, or a review that the owner was asked for waits, the schedule also reads the site at each turn. On GitHub and GitLab, the hourly look adds events that an older webhook does not have. On Forgejo and Gitea, the user asks for `connect_webhook` again.

If the hourly look finds that the last delivery failed, or that the webhook is gone, the schedule reads the site every `SYNC_INTERVAL_MINUTES` again, until a delivery arrives. GitLab says it only after it turned the webhook off for failures. Forgejo and Gitea do not say whether a delivery arrived: there, only a webhook that is gone or not active counts.

## The architecture diagram

- A canvas in the board's folder. Tickets show as ✋ red (needs the user, also when in progress or in review, with the kind), ▶ yellow (an agent is at work, or in progress) or 👁 purple (in review, and does not need the user now). A ticket in `ready-for-agent` is not on it.
- A ticket touches the parts whose files its worktree changed. Before the first change, the paths in the text of the issue count.
- It changes at each sync, and every 30 seconds while an agent works.
- An agent says at the end of its work what changed in the architecture. Banjo draws that before the merge.
- What people add to the canvas stays.
- Banjo also keeps a block in the instructions of the folder, between `<banjo>` and `</banjo>`. All chats in the folder get it. The rest of the instructions stays.

## What it removes

- After each run: the caches at `<checkout>-caches/issue-<number>`, and the temporary files at `/tmp/banjo-<hash>-<number>`.
- After a merge, a close of the pull request or a close of the issue: also the worktree, and the Docker objects that have the issue's name or label. The local branch goes only after a merge.
- It keeps a worktree with files that are not committed or commits that are not pushed. `board_status` says so under `left_on_your_machine`, and the next sync tries again.
- After a pull request that the owner was asked to review is closed: the worktree of the review at `<checkout>-reviews/pull-<number>`, unless it has changes. `reviews_asked_of_you` then says so.
- After an issue leaves `needs-triage`: the copy of the code that its triage read.
- It never removes shared caches, and never runs a `prune`.
- When the user deletes the folder, the board stops. The webhook on the site stays: remove it first with `connect_webhook`.
