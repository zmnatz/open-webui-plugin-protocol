# Banjo changelog

## Unreleased

**This is Banjo 1.0.** It was Repo Board before, and it ships with owpp 0.14.0. The README shows [what is new](README.md#new-since-repo-board-concept) ([#448](https://github.com/zmnatz/open-webui-plugin-protocol/issues/448)).

### Act on these

- **Repo Board is now Banjo, with the id `banjo`.** Open-WebUI sees a new plugin, so your boards, valves and webhooks do not move to it. The prompts, the skill, three tool methods, the variables and the webhook address have new names too. Follow [the steps](../../../docs/upgrading.md#from-repo-board-to-banjo), which list all names ([#352](https://github.com/zmnatz/open-webui-plugin-protocol/issues/352), [#375](https://github.com/zmnatz/open-webui-plugin-protocol/issues/375)).
- **A board has only the issues that concern you:** those that you created, those that are assigned to you, and those of a pull request that you are asked to review. An agent starts only on an issue that is assigned to you. The valve `WORK_ANY_ISSUE` and the option `only_assigned_to_me` of `create_board` are gone ([which issues come to the board](README.md#which-issues-come-to-the-board), [#445](https://github.com/zmnatz/open-webui-plugin-protocol/issues/445)).
- **An agent starts by itself only on an issue of a person who can merge into the repository.** For any other issue, you start the agent in its chat ([who can start an agent](README.md#who-can-start-an-agent), [#418](https://github.com/zmnatz/open-webui-plugin-protocol/issues/418)).

### More places for your work

- **GitLab, Forgejo and Gitea.** Banjo uses `glab` or `tea`, as it uses `gh` for GitHub. It has not been tested on a real GitLab server yet, so try it on a test project first. The [compatibility table](README.md#compatibility-with-each-site) has the limits of each site ([#397](https://github.com/zmnatz/open-webui-plugin-protocol/issues/397), [#416](https://github.com/zmnatz/open-webui-plugin-protocol/issues/416), [#417](https://github.com/zmnatz/open-webui-plugin-protocol/issues/417)).
- **Issues in Jira, experimental.** Turn on the new valve `JIRA_ISSUES`. It works with Jira Cloud, Data Center and Server, and a JQL query chooses the issues. It has not been tested on a real Jira site yet. The new tool methods are `read_jira_stages` and `update_jira` ([issues in Jira](README.md#issues-in-jira), [#443](https://github.com/zmnatz/open-webui-plugin-protocol/issues/443)).
- **Sign in to GitHub in Open-WebUI, without a terminal.** Banjo uses the sign-in under **Git accounts**. `gh auth login` still works ([sign in to the site](README.md#sign-in-to-the-site), [#403](https://github.com/zmnatz/open-webui-plugin-protocol/issues/403)).

### Banjo calls you

- **An agent can ask you something, and wait.** Answer in its chat, or with a comment on its task, and the same agent goes on. An answer in a comment is also published on the issue. The wait does not count for `MAX_RUN_MINUTES`. After `WAIT_FOR_ANSWER_MINUTES` (new, default 15), the next ready issue can start ([the agent asks you](README.md#the-agent-asks-you), [#358](https://github.com/zmnatz/open-webui-plugin-protocol/issues/358), [#359](https://github.com/zmnatz/open-webui-plugin-protocol/issues/359), [#362](https://github.com/zmnatz/open-webui-plugin-protocol/issues/362)).
- **The tag `needs-you` is on each task that waits for you.** The status of your boards has the same list, `needs_you`, with the longest wait first ([find what needs you](README.md#find-what-needs-you), [#360](https://github.com/zmnatz/open-webui-plugin-protocol/issues/360)).
- **A question, an approval or a failure comes to your inbox.** The task also gets a comment from Banjo, which never goes to the site ([the board calls you](README.md#the-board-calls-you), [#361](https://github.com/zmnatz/open-webui-plugin-protocol/issues/361), [#409](https://github.com/zmnatz/open-webui-plugin-protocol/issues/409)).
- **Your tasks on Home.** Three lists with widgets show what needs you, what is in work and what to triage ([your tasks on Home](README.md#your-tasks-on-home), [#399](https://github.com/zmnatz/open-webui-plugin-protocol/issues/399)).
- **A dashboard for all your projects on a screen of Open WebUI Portal.** Each open task is a sheep on Banjo's pasture. The new tool method is `show_on_portal` ([a dashboard on a Portal](README.md#a-dashboard-on-a-portal), [#420](https://github.com/zmnatz/open-webui-plugin-protocol/issues/420), [#433](https://github.com/zmnatz/open-webui-plugin-protocol/issues/433)).

### Before the work

- **Triage an issue.** An agent reads the issue and the code, and answers "ready" or with its questions. It starts only when you ask, and needs Open-WebUI's tool permissions. The new tool method is `triage_issue` ([triage an issue](README.md#triage-an-issue), [#363](https://github.com/zmnatz/open-webui-plugin-protocol/issues/363)).
- **Issues that wait for other issues have a column of their own, Blocked** ([blocked issues](README.md#blocked-issues), [#368](https://github.com/zmnatz/open-webui-plugin-protocol/issues/368)).
- **Features on a branch of their own.** With the label `part-of:<branch>`, the work starts from that branch, and the pull request goes into it. The new tool method is `set_feature` ([features](README.md#features-on-a-branch-of-their-own), [#398](https://github.com/zmnatz/open-webui-plugin-protocol/issues/398)).

### During the work

- **A large issue can take several chats**, one after the other, for one pull request. An issue that is too large for that goes to **Needs info**, with the smaller issues that the agent recommends ([large issues](README.md#large-issues), [#434](https://github.com/zmnatz/open-webui-plugin-protocol/issues/434)).
- **A usage limit pauses the board.** When the limit resets, the agent goes on in the same chat. The new tool method `resume_agents` ends the pause earlier ([usage limits](README.md#usage-limits), [#380](https://github.com/zmnatz/open-webui-plugin-protocol/issues/380)).
- **The chat of an issue opens with the ticket.** The instructions for the agent are in a closed section above it ([#357](https://github.com/zmnatz/open-webui-plugin-protocol/issues/357)).

### Pull requests

- **A pull request starts up to date with its base branch.** The agent resolves conflicts before it opens ([up to date with the base](README.md#up-to-date-with-the-base), [#386](https://github.com/zmnatz/open-webui-plugin-protocol/issues/386)).
- **The agent can repair a failed check or answer a review.** It starts by itself with `WORK_ISSUES` on. The new valve `MAX_REPAIRS` (default 1) says how many times in a row. A pull request needs you only when its checks passed ([the pull request needs a change](README.md#the-pull-request-needs-a-change), [#364](https://github.com/zmnatz/open-webui-plugin-protocol/issues/364), [#388](https://github.com/zmnatz/open-webui-plugin-protocol/issues/388)).
- **The board merges the pull request of an issue labelled `low-stakes` after CI passes.** To stop all merges, turn off the new valve `MERGE_LOW_STAKES` ([low stakes](README.md#low-stakes), [#370](https://github.com/zmnatz/open-webui-plugin-protocol/issues/370)).
- **Banjo helps you review the pull requests of other people.** When somebody asks you for a review and all checks passed, you get a chat for an agent that reads the change. To get none, turn off the new valve `REVIEW_PULL_REQUESTS` ([review a pull request](README.md#review-a-pull-request-of-another-person), [#412](https://github.com/zmnatz/open-webui-plugin-protocol/issues/412), [#417](https://github.com/zmnatz/open-webui-plugin-protocol/issues/417)).

### Diagram, help and docs

- **The architecture diagram is easy to read, also for people who do not write code.** Arrows go around the parts, each part can say what it does, and the tickets are in a list under the diagram. To give an older diagram these texts, type `/banjo-map` ([the architecture diagram](README.md#the-architecture-diagram), [#372](https://github.com/zmnatz/open-webui-plugin-protocol/issues/372), [#405](https://github.com/zmnatz/open-webui-plugin-protocol/issues/405)).
- **Ask Banjo how it works.** Type `/banjo-help` and a question, such as why no agent starts on an issue ([ask Banjo](README.md#ask-banjo), [#367](https://github.com/zmnatz/open-webui-plugin-protocol/issues/367)).
- **The docs say what Banjo is, and what it is not.** Banjo orchestrates, and your coding agent does the work ([who does what](README.md#who-does-what), [#439](https://github.com/zmnatz/open-webui-plugin-protocol/issues/439)).
- Banjo says **task**, as Open-WebUI does, for what it called a card. In the status, `cards_without_an_issue` is now `tasks_without_an_issue` ([#390](https://github.com/zmnatz/open-webui-plugin-protocol/issues/390)).

### Fixes

- New chats in the folder of a board start in the checkout of the repository, also in a folder that you turned into a board ([where the chats of a board start](README.md#where-the-chats-of-a-board-start)).
- A commit or a run of an agent no longer fails because Banjo looks at the files at that moment.
- A task no longer goes back to **In progress** after its pull request opened.
- The same step from a chat and from an event no longer runs two times at the same moment ([#442](https://github.com/zmnatz/open-webui-plugin-protocol/issues/442)).

## 0.2.1 (2026-12-30)

- **The board can follow GitHub at once.** Ask for the webhook in a chat with the tool. GitHub then reports each change of an issue, a comment or a pull request, and the schedule reads GitHub only once an hour. It is off until you ask for it, and Open-WebUI must be reachable from the internet ([webhook](README.md#webhook), [#349](https://github.com/zmnatz/open-webui-plugin-protocol/issues/349)).
- The new tool method `connect_webhook` makes the webhook and removes it.
- **A chat does not wait for the schedule any more.** Your answer in a prepared chat moves the card at once, and the pull request opens when the agent has finished. This needs no webhook.
- The function has a new address without a sign-in, `/repo_board/github/<folder>`. It accepts only requests that GitHub signed for that board.

## 0.2.0 (2026-12-30)

- **Assign a card to yourself, and the issue is assigned to you.** Before, only the card changed, and no agent started until you also assigned the issue on GitHub. Unassigning works in the same way ([assign an issue](README.md#assign-an-issue), [#339](https://github.com/zmnatz/open-webui-plugin-protocol/issues/339)).
- **A card shows when its issue is assigned to you.** The issue wins: if you assigned a card to yourself before this version, but not its issue, the first sync removes that. Assign the card again.
- A new card that is assigned to you makes an issue that is assigned to you, also with `ASSIGN_NEW_ISSUES` off. One that is assigned to another person makes an issue that is assigned to nobody.
- The new tool method `assign_issue` does the same from a chat.
- For a board with [a tracker of its own](README.md#another-tracker), add `assign` to the tracker's command ([what it must do](skills/banjo/references/own-tracker.md#what-it-must-do)). Until then, a card that you assign goes back.
- **The board removes what the work on an issue leaves on your machine.** After a merge, a close without a merge or a close of the issue, the worktree, the issue's own caches and temporary files, and its Docker objects go. Work that is not pushed stays, and the status says so. A cleanup that fails is tried again ([#342](https://github.com/zmnatz/open-webui-plugin-protocol/issues/342)).

## 0.1.1 (2026-12-30)

- **The chat of an issue no longer shows raw markup.** The text of the pull request, the diagram, the issue and its comments are now folded sections. Chats from before this update keep the old markup, and still work ([#338](https://github.com/zmnatz/open-webui-plugin-protocol/issues/338)).

## 0.1.0 (2026-12-27)

First version.
