# Meet Banjo 1.0: label an issue, review a pull request

You've got a coding agent, and it's good. You've also got a list of small issues that it could fix. So you open a chat, paste an issue, wait, make a branch, push, write the pull request, and go back for the next one.

At some point you notice that the agent isn't the slow part. You are.

[Banjo](https://zmnatz.github.io/open-webui-plugin-protocol/examples/banjo/) is a task herder, and its mascot is an Australian shepherd: merle coat, copper eyebrows, one brown eye and one blue. Aussies are working dogs. Give one a flock and it does the running, so the shepherd doesn't have to.

Your issues are the flock. You're the shepherd. Put the label `ready-for-agent` on an issue, and go do something else. Next time you look, there's a pull request at the gate.

You may have met it as a puppy: this was Repo Board until now. It's grown up, it has a new name, and it's 1.0.

One thing up front: Banjo isn't an AI. It has no model and doesn't write a line of your code. Your coding agent does that. Banjo does the herding: it gets each issue to the agent, and the result back to you.

## How it works

You probably have most of the pieces already. Banjo ties them together:

- **Open-WebUI is where you see it all.** The board, the tasks, the chats and the inbox are its own. So is the connection to your machine, and the GitHub sign-in. Banjo adds the columns, and starts the chats.
- **Your coding agent does the thinking.** It reads the code, makes the change, runs the tests and asks when it's stuck. It's the agent you already use, on your own account.
- **Your machine does the work.** The agent runs there, next to your checkout. Banjo gives each ticket its own git worktree, so they don't get in each other's way, or in yours.
- **You make the calls.** What gets built, and what gets merged.

Each repository gets a folder in Open-WebUI, shown as a board. The columns are the labels on your issues: needs triage, needs info, ready for agent, in progress, in review, and so on. Every open issue that's yours, or that you're asked to review, is a task. Where your site has blocking issues, one that's blocked by another sits in its own **Blocked** column until that one is closed.

It works with repositories on GitHub, GitLab, Forgejo and Gitea. Each site has its own command-line tool: `gh` on GitHub, `glab` on GitLab, and `tea` on Forgejo or Gitea. The [compatibility table](https://zmnatz.github.io/open-webui-plugin-protocol/examples/banjo/#compatibility-with-each-site) lists what each site can do and the limits.

The labels are the truth. Drag a task and the label changes on the site. Change the label there and the task moves.

Every few minutes, the plugin looks for an issue that's ready. If your site can reach your Open-WebUI, connect the webhook and it doesn't have to look: the site tells it. Then it:

1. makes a git worktree, so your own checkout is never touched;
2. starts your coding agent there, in a chat that belongs to the task;
3. checks that the work is really committed;
4. rebases the work onto the latest version of your main branch, and gets the agent to sort out any conflicts;
5. pushes the branch and opens a pull request, with a description that the agent wrote by your repository's own guidelines;
6. waits for you.

Once you've merged, it closes the issue and cleans up after itself: the worktree, the caches and the Docker objects that belong to that issue, and nothing else on your machine.

It uses `git` and the CLI for your site (`gh`, `glab` or `tea`), signed in as you. There's no bot account and no token to paste into Banjo.

## What you get

### New since Repo Board concept

Repo Board was a board that could start an agent. Banjo looks after the whole flock:

- **It comes and gets you.** An agent with a question used to just stop. Now it waits, you get an entry in your inbox, and a comment on the task is all it takes to answer.
- **It knows more pastures.** Repo Board only knew GitHub. Banjo also works with GitLab, Forgejo and Gitea, and there's experimental support for issues in Jira.
- **It goes back for strays.** A red check or a request for changes can go back to the agent, and the fix lands on the same pull request.
- **It knows when to lie down.** Hit your usage limit, and the board rests until the limit resets. Repo Board ran the next issue into the same wall.
- **It splits up a big flock.** A large issue can take several chats, one after the other, and you still get one pull request.
- **It checks the field first.** Ask for a triage, and an agent tells you what an issue leaves open. Issues that wait for others get a **Blocked** column.
- **It helps with the neighbours' sheep.** When somebody asks for your review, an agent reads the pull request first and tells you what matters.
- **It opens the gate for the easy ones.** Label an issue `low-stakes`, and its pull request merges once CI passes.
- **You can see it from the kitchen.** There are widgets for Home, and a pasture for a spare screen, with Banjo on it and a sheep for each issue.

It's also pickier about who it listens to. Your board only has issues that concern you: you wrote them, they're assigned to you, or you're asked to review their pull request. And an agent only starts by itself when the issue's author can merge into the repository.

Each of these is explained below.

### Getting work onto the board

**Got an idea? Add a task.** It turns into an issue on your site, assigned to you. New tasks land in **Needs triage**, so jotting something down never starts an agent. Or, halfway through a chat, just ask for an issue about what you found. The agent checks the column and labels with you before it creates anything. Then that chat moves onto the task and does the work, so you don't have to explain it all again.

**A bigger idea? Get grilled first.** Type `/banjo-plan` and your agent interviews you, using Matt Pocock's skills if you have them, until there's nothing left to decide. Then it breaks the plan into tickets and shows you the lot. Say yes and they're on the board. Where your site has blocking issues, tickets that build on each other wait their turn in **Blocked**, so you can queue up a whole plan and it moves along as you merge.

**Building something bigger?** Give the feature a branch of its own, and put the label `part-of:feat/night` on its issues. Agents start from that branch, and their pull requests go into it, so your main branch stays clean until the whole thing is done. The task carries the same tag in Open-WebUI, so you can see what belongs together in both places. Forgot the label? If an issue clearly belongs to a feature, the agent asks before it builds on the wrong branch.

**Comments go both ways.** Yours on the task end up on the issue, and the issue's comments show up on the task.

**No waiting around.** Ask for the webhook in a chat, and a label you change on the site moves the task seconds later. The board still checks once an hour, in case a message got lost. Running Open-WebUI only at home? Skip it, and the board keeps looking every few minutes.

**Issues live somewhere else?** The setup can write a small command for the tracker that your repository names, and use it instead. Your code and pull requests still need to be on GitHub, GitLab, Forgejo or Gitea.

### While the agents work

**Every agent has a chat you can open.** The ticket is right at the top, so you can see what it's about. Watch it work, or read back later why it did what it did. Does it have a question? It waits for you: answer in the chat, and it carries on where it was. Did it stop altogether? Ask for the status of your boards, and you'll see what it wants to know, with the choices and its own pick. Reply in its chat, or just write a comment on the task. The same agent picks it up, and the task moves back to **In progress** on its own. No dragging.

**Red checks don't become your homework.** When a check fails, or a teammate asks for changes, the task points you at the check or the review, and at what the reviewer asked for. With `WORK_ISSUES` on, the agent goes back and fixes it on the same pull request. If one try doesn't do it, it calls you. With it off, the details are laid out in the agent's chat, and it waits for your "start".

**Big issue? It takes more than one chat.** An agent forgets things when a chat gets too long. So it sizes up the issue first, and when it's a lot, does one step, writes down what's done and what's left, and hands over to a fresh chat. They take turns, and you still get one task and one pull request. Too big even for that? It builds nothing. The task goes to **Needs info**, and you get a list of smaller issues that it suggests.

**Hit your usage limit? It waits.** When your agent says "You've hit your 5-hour limit", the board pauses instead of throwing the next issue at the same wall. Once the limit resets, the agent picks up where it stopped, in the same chat. Bought more usage? Write "go on" in that chat, and you don't have to wait.

### Knowing what's yours

**One look tells you what's yours.** Every task that's waiting for you gets the tag `needs-you`: an agent to start, a question, an approval, something that failed, a pull request to review. A pull request only counts once its checks have passed, so you're never called over to watch a spinner. Filter your tasks by it and you have your to-do list. Deal with one, and the tag goes away.

**It calls you, so you don't have to check.** When an agent has a question, needs your approval or gives up, there's a new entry in your Open-WebUI inbox. The task has a comment with the question or the reason, and a link straight to the chat. That comment stays in Open-WebUI. Got a question there? Reply right on the task, and the agent carries on with your answer. Your reply does go to the issue too, so keep private answers in the chat.

**It's on your Home screen, too.** Banjo comes with three small widgets: what needs you, what's in work, and what's waiting for triage. Add the ones you like to Home, and your day starts with the list instead of a search for it. Everybody sees their own tasks, from all their boards.

**Put it on the wall.** Got a spare tablet running [Open WebUI Portal](https://github.com/open-webui/portal)? Ask Banjo to show your boards on it. All your projects share one dashboard, and a dropdown takes you to just one. It's a pasture: your open issues are sheep with numbers, they walk toward the gate as the work moves on, and Banjo holds up the ticket that needs you first. Below that you'll see what needs you, what the agents are up to, what just came in and who's waiting for your review, and it keeps itself up to date. It only takes over a screen that you pick, and it shows titles only, so an agent's question doesn't end up on the living room wall.

**A map of your system.** The board comes with an architecture diagram on a canvas, drawn from your code. Each ticket in work sits on the part it changes: yellow while an agent works, red when it needs you, whether that's a question or a review. When the ticket is done, it disappears.

**Wondering what it's up to? Ask.** A lot happens while you're not looking. Type `/banjo-help` and ask "why hasn't anything started on issue 12?" The model in your chat looks at your board and tells you, and it won't touch anything. Found a bug in Banjo itself? It'll help you write that up too.

## A few ways to use it

**Clear the small stuff.** You've got eight little bugs that never make it to the top of the list. Read them, label them, get on with your day. They come back one by one as pull requests.

**Keep your hand on the wheel.** Don't want agents starting on their own? Leave `WORK_ISSUES` off. Each ready issue gets a chat with the task laid out. Open it, say "use the existing date helper, and start", and off it goes.

**Find the holes before an agent does.** Not sure an issue says enough? Ask for its triage. An agent reads the issue and your code, and either says "ready" or puts its questions on the task. They stay on your board, not on the site, and nothing moves until you move it.

**Turn "we should really have dark mode" into work.** Run `/banjo-plan`, answer the awkward questions, and you've got four tickets in the right order instead of one vague one. Merge the first, and the second can start.

**Get a head start on a review.** A colleague asks you to review their pull request. Once the checks are green, its task has a chat with the links and the description on top. An agent reads the change and tells you what matters: does it do what the issue asks, does the design fit, what could go wrong. It skips the lint. The review itself stays yours.

**Park a thought.** You're deep in one thing and spot another that's broken. Ask for an issue right there in the chat, or add a task. It'll be in **Needs triage** when you're ready.

**Unstick an agent from the sofa.** An agent is waiting because the issue didn't say which languages you need. Answer in its chat from any browser, and it gets going again. Your laptop bag stays shut, as long as the machine that does the work is on.

**Share one agent with your team.** Anyone who can assign issues in the repository can hand work to it: they assign one to you and label it. It runs on your machine, as you, so do this with people you trust.

**Find your way around a codebase.** Even with no agent running, you get a map of the system that shows where today's work is happening.

It's a poor fit for issues where nobody has decided what should happen. An agent will happily build the wrong thing. Plan those first, or ask for a triage to see what's missing.

## What it doesn't change

- **Merging is yours**, unless you label an issue `low-stakes`. Then the board merges its pull request after CI passes. With no CI, it asks you to set it up.
- **One at a time.** Each board starts one agent at a time. The next issue starts once the pull request is open, though, so label only as many as you feel like reviewing. The one exception: if an agent has been waiting 15 minutes for your answer, the next issue starts, so one question doesn't cost you the night. Answer while that one is busy, and you'll have both at work for a bit.
- **Nothing starts by surprise.** Until you turn on `WORK_ISSUES`, an agent only starts when you say so in its chat. Even then, it only starts by itself on issues from people who can merge into the repository. For anyone else's, you get the chat and the say. Only issues assigned to you count. Assign a task to yourself and the issue on the site follows.
- **Each site keeps its own limits.** GitHub Enterprise doesn't work. GitLab support hasn't been tested on a real GitLab server yet, so try it on a test project first. GitLab needs a paid plan for blocking issues, has one assignee on its free plan, and won't say which commit a review was for, so Banjo works it out. Forgejo and Gitea have no sub-issues, and Banjo trusts comments and reviews of other people there only when its user is an admin of the repository. Forgejo won't say whether the last webhook arrived.

Do take this one seriously, though: an agent runs commands on your machine, with your access, based on the text of an issue. Read an issue before you label it, and protect your main branch. The same goes for a triage. Banjo gives that agent a throwaway copy of your code and turns down everything it asks permission for, but Open-WebUI has no real read-only mode for agents. That's why a triage only ever starts when you ask, and why it needs tool permissions turned on in the admin settings.

## Code in folders is standard in owpp

This is a big plugin: a schedule, event handlers, a tool with over a dozen methods, two skills and a few prompts. Open-WebUI wants a function to be one file. Nobody wants to edit that file.

With [owpp](https://zmnatz.github.io/open-webui-plugin-protocol/), any plugin can keep its handlers in `events/` and the rest in `shared/`, one small file per subject:

```
banjo/
  function.py      # the valves, and which handlers there are
  tool.py
  events/          # cards.py, comments.py, webhooks.py, ...
  shared/          # machine.py, forge.py, tracker.py, ...
```

**owpp turns it into the single file that Open-WebUI needs.** The [bundling docs](https://zmnatz.github.io/open-webui-plugin-protocol/bundling/#code-in-folders) have the details.

## The valves

| Valve | Default | What it does |
| --- | --- | --- |
| `WORK_ISSUES` | off | Starts agents by itself, on ready issues and on pull requests with red checks. While it's off, every one of them gets the work laid out in a chat, and the agent waits for your "start". |
| `ASSIGN_NEW_ISSUES` | on | Assigns the issues you make on the board to you, unless you pick somebody else for the task. |
| `MERGE_LOW_STAKES` | on | Merges the pull request of an issue labelled `low-stakes` once CI passes. Turn it off, and the board never merges. |
| `MAX_RUN_MINUTES` | `120` | Stops an agent that takes longer, and hands the issue to you. Time spent waiting for you doesn't count. |
| `WAIT_FOR_ANSWER_MINUTES` | `15` | How long an agent can wait for your answer before the next issue starts. |
| `MAX_REPAIRS` | `1` | How many times in a row an agent goes back to fix a pull request before it calls you. |
| `REVIEW_PULL_REQUESTS` | on | Gives you a chat with an agent for each review somebody asks you for, once the checks pass. |
| `JIRA_ISSUES` | off | Experimental. Lets a board take its issues from a project in Jira, in the cloud or on your own server. |
| `SYNC_INTERVAL_MINUTES` | `5` | How often to look at the issues when there's no webhook. |

## Try it

You'll need:

- Open-WebUI 0.14.3 or newer, and an admin account.
- **Tasks** turned on in the admin settings (they're off by default), Canvas on (it is by default), and the tool sandbox off.
- A machine connected to Open-WebUI that has a checkout of your repository, a coding agent, and the CLI for your site: [`gh`](https://cli.github.com) on GitHub, [`glab`](https://gitlab.com/gitlab-org/cli) on GitLab, or [`tea`](https://gitea.com/gitea/tea) on Forgejo or Gitea. Sign in with that tool on the machine: on GitHub under **Git accounts** in Open-WebUI's settings (if the Git panel already shows your pull requests, you're done); on GitLab with `glab auth login`; on Forgejo or Gitea with `tea login add`. The [sign-in section](https://zmnatz.github.io/open-webui-plugin-protocol/examples/banjo/#sign-in-to-the-site) explains each one.

You **don't need owpp** to use this. It's a regular Open-WebUI function once it's built:

1. Download the [finished, single-file version](https://zmnatz.github.io/open-webui-plugin-protocol/examples/downloads/banjo.py).
2. In **Admin Panel > Functions**, create a new function with the id `banjo`, paste it in and save.
3. Turn it on.
4. Start a chat with your coding agent, turn on the **Banjo** tool, and type `/banjo`. It looks around, shows you the plan, and waits for your yes.
5. Open the new folder's **Tasks**, and pick **Board** under **Display options**.
6. Pick a small issue that's assigned to you, and drag its task to **Ready for agent**. In a few minutes it has a chat. Open it and answer "start".
7. Happy with what you see? Turn on `WORK_ISSUES` in the function's valves, and agents start by themselves.

Start with a repository where a silly pull request does no harm. Every sheepdog starts with a small flock.

### Coming from Repo Board?

Open-WebUI sees Banjo as a new plugin, so your boards, valves and webhooks don't move over by themselves. Your issues and labels are on your site, so those are safe.

1. Let the agents finish, and merge or close their pull requests. Banjo doesn't know the old boards' chats.
2. Ask in a chat to remove the webhook of each board, if you have any.
3. Delete the function `repo_board` in **Admin Panel > Functions**. Its tool, prompts and skill go with it.
4. Install Banjo as above, with the id `banjo`, and set its valves again.
5. Type `/banjo` to make each board again, in a new folder. Then delete the old folder.

The prompts, the skill and a few other names changed too. The [upgrade guide](https://zmnatz.github.io/open-webui-plugin-protocol/upgrading/#from-repo-board-to-banjo) lists them.

### Or deploy it with owpp

This is optional, but handy if you like your functions in git and updates that aren't copy and paste.

1. In your plugin repo, [set your instance URL and API key](https://zmnatz.github.io/open-webui-plugin-protocol/environment-variables/#the-instance).
2. Grab the plugin: `uvx owpp import https://github.com/zmnatz/open-webui-plugin-protocol/tree/main/examples/plugins/banjo`
3. Do a dry run: `uvx owpp deploy --only banjo --dry-run`
4. Looks good? Run it again without `--dry-run`.

## Links

- [GitHub repository](https://github.com/zmnatz/open-webui-plugin-protocol)
- [Documentation](https://zmnatz.github.io/open-webui-plugin-protocol/)
- [Banjo documentation](https://zmnatz.github.io/open-webui-plugin-protocol/examples/banjo/)
- [Source code of the plugin](https://github.com/zmnatz/open-webui-plugin-protocol/tree/main/examples/plugins/banjo)
- [GitHub CLI](https://cli.github.com)
- [GitLab CLI](https://gitlab.com/gitlab-org/cli)
- [tea, for Forgejo and Gitea](https://gitea.com/gitea/tea)
- [Get started with owpp](https://zmnatz.github.io/open-webui-plugin-protocol/getting-started/)
- [Report a problem](https://github.com/zmnatz/open-webui-plugin-protocol/issues)
