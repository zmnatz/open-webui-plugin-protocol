# Banjo changelog

## Unreleased

- **Repo Board is now Banjo, everywhere.** The function has the full name **Banjo: Task Herder**, and its tool is **Banjo**. The id of the plugin, its function and its tool is `banjo`. Before, it was `repo_board`. Open-WebUI sees a new plugin, so your boards, valves and webhooks do not move to it ([#352](https://github.com/zmnatz/open-webui-plugin-protocol/issues/352), [#375](https://github.com/zmnatz/open-webui-plugin-protocol/issues/375)). To change to it:
    1. Let the agents finish, and merge or close their pull requests. Banjo does not know the chats and the pull requests of the old boards.
    2. Ask in a chat to remove the webhook of each board.
    3. Delete the function `repo_board` in **Admin Panel > Functions**. Its tool, prompts and skill go with it. A full `owpp deploy` also deletes it, if it deployed it.
    4. Deploy `banjo`, and set its valves again.
    5. Type `/banjo` to make each board again, in a new folder. Then delete the old folder.
- **Other names changed too.** If you use one of them yourself, change it:
    - The skill `repo-board` is now `banjo`.
    - The variable `REPO_BOARD_SYNC_MINUTES` is now `BANJO_SYNC_MINUTES`.
    - The command of [a tracker of your own](README.md#another-tracker) gets `BANJO_TITLE`, `BANJO_BODY` and `BANJO_ASSIGN`. Before, these started with `REPO_BOARD_`.
    - The webhook's address starts with `/banjo/github/`. A proxy that lets only `/repo_board/github/` through needs the new path.
    - The temporary folders start with `/tmp/banjo-`, and the Docker objects have the label `com.open-webui.banjo`.
- **The prompts have new names:** `/banjo`, `/banjo-plan` and `/banjo-map`. Before, they were `/repo-board`, `/repo-board-plan` and `/repo-board-map`.
- Three tool methods have new names: `create_board`, `sync_board` and `board_status`. Before, they were `create_repo_board`, `sync_repo_board` and `repo_board_status`. Change them if your own prompts or skills name them.
- **The chat of an issue opens with the ticket.** Its first message shows the number, the title, the link, the text and the comments. The instructions for the agent are in one closed section above them ([#357](https://github.com/zmnatz/open-webui-plugin-protocol/issues/357)).
- **An agent can ask you something, and wait.** Before, a question or an approval ended a run that the board started. Now you answer in the chat, and the same agent goes on. The status of your boards shows which agents wait, and for what ([the agent asks you](README.md#the-agent-asks-you), [#358](https://github.com/zmnatz/open-webui-plugin-protocol/issues/358)).
- The time that an agent waits does not count for `MAX_RUN_MINUTES`.
- The new valve `WAIT_FOR_ANSWER_MINUTES` (default 15) lets the next ready issue start when an agent has waited that long. After your answers, more than one agent can work at the same time.
- If Open-WebUI restarts while an agent waits, a person gets the issue, with the question as the reason.
- **When an agent stops because it cannot do an issue, the status of your boards gives its question,** with the choices and what the agent recommends. Before, it only said "The agent made no commits." The comment on the issue stays general ([the agent stops with a question](README.md#the-agent-stops-with-a-question), [#359](https://github.com/zmnatz/open-webui-plugin-protocol/issues/359)).
- A run that ends with such a question opens no pull request, also when the agent made commits. If the reply has the text of a pull request too, the pull request opens.
- **One mark for every card that needs you.** The tag `needs-you` is on each card that waits for a start, an answer, an approval, a look at a failure, or a review. It goes when you have acted. Filter the tasks by it. Your other tags stay ([find what needs you](README.md#find-what-needs-you), [#360](https://github.com/zmnatz/open-webui-plugin-protocol/issues/360)).
- The status of your boards has a new list, `needs_you`, with the longest wait first and the link to where you act.
- On the architecture diagram, ✋ now means "needs you", also for an issue in progress or in review. Before, it was only for an issue whose agent stopped.
- When an agent that you started in a prepared chat asks something or stops, the card now shows it.
- **Chats in a board's folder start in the project's folder.** Before, a folder that you turned into a board could keep your machine's default folder ([where the chats of a board start](README.md#where-the-chats-of-a-board-start)).
- **Ask Banjo how it works.** Type `/banjo-help` and a question, such as why no agent starts on an issue. The new skill `banjo-help` answers from what the plugin really does, and from the status of your boards. It can also help you write an issue about Banjo itself ([ask Banjo](README.md#ask-banjo), [#367](https://github.com/zmnatz/open-webui-plugin-protocol/issues/367)).
- **Know the open questions before the work starts.** Ask in a chat for the triage of an issue in **Needs triage**. An agent reads the issue and the code, and answers "ready" or with its questions. The answer is on the card and in the status of your boards, and never on the site. Only you move the issue ([triage an issue](README.md#triage-an-issue), [#363](https://github.com/zmnatz/open-webui-plugin-protocol/issues/363)).
- **The board calls you.** When an agent asks something, needs an approval or stops, its card gets a comment with the question or the reason, and your inbox in Open-WebUI gets an entry. The comment never goes to the site ([the board calls you](README.md#the-board-calls-you), [#361](https://github.com/zmnatz/open-webui-plugin-protocol/issues/361)).
- When you went on in the chat of an issue that stopped, the status and the tag no longer show the old reason for the new reply.
- **An answer continues the work.** When an agent asks you something, answer with a comment on its card. The same agent goes on in the same chat. The comment is also published on the issue ([answer with a comment](README.md#answer-with-a-comment), [#362](https://github.com/zmnatz/open-webui-plugin-protocol/issues/362)).
- When you answer in the chat of an issue in **Ready for human**, or with a comment, the card goes to **In progress** at once. Before, it stayed there until the pull request opened, or you had to drag it.
- The new tool method `triage_issue` starts a triage. It needs Open-WebUI's tool permissions. The schedule never starts one, because Open-WebUI cannot force an agent to only read.
- **A pull request needs you only when its checks passed.** While they run, the card does not have the tag `needs-you`, and the status lists it in `waiting_for_checks`. When a check fails or a reviewer asks for changes, the card gives that as the reason ([the pull request needs a change](README.md#the-pull-request-needs-a-change), [#364](https://github.com/zmnatz/open-webui-plugin-protocol/issues/364)).
- **The agent can repair a failed check or answer a review.** The chat of the card gets the names and the links of the failed checks, and the text of the reviewer. With `WORK_ISSUES` on, the card goes to **In progress**, and the agent starts by itself. If that does not help, the board calls you. The new valve `MAX_REPAIRS` (default 1) allows more tries in a row. With `WORK_ISSUES` off, answer **start** there. Only the text of people who can write to the repository goes to the agent ([the pull request needs a change](README.md#the-pull-request-needs-a-change), [#388](https://github.com/zmnatz/open-webui-plugin-protocol/issues/388)).
- The webhook also reports reviews and the end of checks.
- **A commit of an agent no longer fails because Banjo looks at the files at that moment.** Git then said that another process is running in the repository.
- **A run no longer stops when the agent writes a file while Banjo looks at the files.** The issue then went to Ready for human with the reason "list index out of range".
- **A card no longer goes back to In progress after its pull request opened.** This could occur when a sync read the issues just before the agent finished. The card then stayed there until the next sync.
- **A second quick comment no longer starts an agent again that just finished.** It now only goes to the issue.
- **Issues that wait for other issues have a column of their own, Blocked.** It is before **Ready for agent**, and it follows the site's **blocked by** links. When the last issue that blocks one is closed, its card moves to the column of its label ([blocked issues](README.md#blocked-issues), [#368](https://github.com/zmnatz/open-webui-plugin-protocol/issues/368)).
- **A usage limit pauses the board, and no longer sends one issue after the other to Ready for human.** The stopped issue stays in **In progress**, and no agent starts. When the limit resets, the agent goes on in the same chat. To start earlier, write **go on** in that chat, or ask the tool to resume the agents ([usage limits](README.md#usage-limits), [#380](https://github.com/zmnatz/open-webui-plugin-protocol/issues/380)).
- The new tool method `resume_agents` ends the pause. `stop_issue` also stops an issue that waits for the limit.
- **A pull request starts up to date with its base branch.** Before it opens one, the board rebases the agent's commits onto the latest base. If they conflict, the agent resolves that in the chat of the issue, and only then the pull request opens ([up to date with the base](README.md#up-to-date-with-the-base), [#386](https://github.com/zmnatz/open-webui-plugin-protocol/issues/386)).
- **The board merges the pull request of an issue labelled `low-stakes` after CI passes**, and without CI it ignores the label and asks you to set CI up ([low stakes](README.md#low-stakes), [#370](https://github.com/zmnatz/open-webui-plugin-protocol/issues/370)).
- The new valve `MERGE_LOW_STAKES` is on, and turned off, the board never merges.
- The board makes the label `low-stakes` in each repository with a board.
- **The architecture diagram is easy to read, also for people who do not write code.** The arrows go around the parts, and do not run over each other. Each label has a place of its own ([the architecture diagram](README.md#the-architecture-diagram), [#372](https://github.com/zmnatz/open-webui-plugin-protocol/issues/372)).
- Each part can say in plain words what it does. Type `/banjo-map` to give the parts of your diagram these texts.
- The cards of the tickets are in a list under the diagram, and have no lines to the parts any more. A part still shows the numbers and the color of its tickets.
- When a map is hard to read, `map_architecture` and `create_board` tell the model what to change, for example too many parts or arrows without a label.
- The names of outside services on the diagram, such as GitHub and Open WebUI, stay as they are. Before, Banjo told the model that they look like code ([#405](https://github.com/zmnatz/open-webui-plugin-protocol/issues/405)).
- **Banjo knows which issues are part of a larger feature.** Give an issue the label `part-of:<branch>`. Its work then starts from that branch, and its pull request goes into it. The task has a tag with the same name, and the agent is told. Sub-issues get the label from their parent ([features on a branch of their own](README.md#features-on-a-branch-of-their-own), [#398](https://github.com/zmnatz/open-webui-plugin-protocol/issues/398)).
- When an issue without the label clearly belongs to a feature, the agent asks you, and builds nothing on the wrong branch.
- The new tool method `set_feature` makes an issue part of a feature. `create_issue` can do the same for a new one.
- On GitHub, the webhook also reports sub-issues.
- Banjo's docs, status and messages say **task**, as Open-WebUI does, for what they called a card. In the status of your boards, `cards_without_an_issue` is now `tasks_without_an_issue` ([#390](https://github.com/zmnatz/open-webui-plugin-protocol/issues/390)).
- **Your tasks on Home.** Banjo comes with three lists, each with a Home widget: what needs you, what is in work, and what to triage. Each person sees their own tasks. Open one in **Library > Artifacts**, allow its tool, and select **Add to Home** ([your tasks on Home](README.md#your-tasks-on-home), [#399](https://github.com/zmnatz/open-webui-plugin-protocol/issues/399)).
- **Sign in to GitHub in Open-WebUI, without a terminal.** Banjo uses the sign-in under **Git accounts**, in the settings of the machine. Its messages and docs now send you there, and not to `gh auth login`, which still works ([sign in to GitHub](README.md#sign-in-to-the-site), [#403](https://github.com/zmnatz/open-webui-plugin-protocol/issues/403)).
- **The comments and the inbox entries with which the board calls you are from Banjo.** Before, they were from "Unknown User". For the name, the board makes an archived account that nobody can sign in with ([the board calls you](README.md#the-board-calls-you), [#409](https://github.com/zmnatz/open-webui-plugin-protocol/issues/409)).
- **Banjo works with GitLab, Forgejo and Gitea too.** Use `glab` for GitLab, and `tea` for Forgejo and Gitea: Gitea counts as Forgejo. Banjo signs in with these tools and with `gh` ([sign in to the site](README.md#sign-in-to-the-site)). The [compatibility table](README.md#compatibility-with-each-site) lists each feature with its command on each site, and the limits. GitHub must be `github.com`; GitHub Enterprise does not work. On GitLab, a line such as `/close` in a text from Banjo does not run as a quick action, blocking issues need a paid plan, the free plan has one assignee, and Banjo works out which commit a review was for. On Forgejo and Gitea, a repository can turn off issue dependencies, there are no sub-issues, and Banjo trusts comments and reviews of other people only when its user is an admin of the repository. Forgejo does not say whether the last webhook arrived, and `fj` does not work. `/banjo` finds the site from the repository's documents, its origin and the tools that are signed in, and asks you if these do not settle it. `/banjo-help` knows the sign-in, the limits and the messages of each site. ([#397](https://github.com/zmnatz/open-webui-plugin-protocol/issues/397), [#416](https://github.com/zmnatz/open-webui-plugin-protocol/issues/416), [#417](https://github.com/zmnatz/open-webui-plugin-protocol/issues/417))
- **Banjo helps you review the pull requests of other people,** on each site. When somebody asks you for a review and all checks passed, the task of the issue gets a chat. It starts with the links to the issue and the pull request, and its text. An agent then looks at the design, the standards and the risks, and not at lint. Nothing goes to the site ([review a pull request of another person](README.md#review-a-pull-request-of-another-person), [#412](https://github.com/zmnatz/open-webui-plugin-protocol/issues/412), [#417](https://github.com/zmnatz/open-webui-plugin-protocol/issues/417)).
- The new valve `REVIEW_PULL_REQUESTS` is on. With `WORK_ISSUES` off, you start the agent in the chat. With it on, the agent starts by itself when the author can write to the repository.
- **A dashboard on a screen of Open WebUI Portal.** If you have the Portal as an MCP server in Open-WebUI, ask Banjo to show a board on one of its screens. The screen is a pasture with Banjo the sheepdog: each open task is a sheep with its number that walks between zones as its column changes. Lists under the pasture show what needs you, the work, the new issues and the reviews that somebody asks you for. The screen follows the board by itself ([a dashboard on a Portal](README.md#a-dashboard-on-a-portal), [#420](https://github.com/zmnatz/open-webui-plugin-protocol/issues/420)).
- The new tool method `show_on_portal` lists the screens, shows the dashboard and removes it. The setup with `/banjo` offers it.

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
