# Repo Board

**A prototype.** Shows a GitHub repository's issues as a board in Open-WebUI. The columns are the issue labels. A coding agent works the issues that you label `ready-for-agent`, one at a time, and opens a pull request for each one.

The labels are the source of truth. To move an issue, drag its card, or change the label on GitHub. Your move changes the label. The card goes back if GitHub refuses the change, if an agent works on the issue, or if another person moved it. A card that you drag to **Done** closes the issue.

To add to a ticket, write a comment on its card, then drag the card to **Ready for agent**. The comment goes to the issue, and the agent reads it before it starts. See [Comments](#comments).

| Column | The issue |
| --- | --- |
| Needs triage | is open, and has the label `needs-triage`, no state label, or more than one |
| Needs info, Ready for agent, Ready for human, In progress, In review | is open, and has the label `needs-info`, `ready-for-agent`, `ready-for-human`, `in-progress` or `in-review` |
| Done | is closed as completed |
| Won't fix | is closed as not planned, or has the label `wontfix` |

For each `ready-for-agent` issue, the plugin does these steps:

1. It sets the label `in-progress`.
2. It fetches the base branch, and makes a worktree at `<checkout>-worktrees/issue-<number>`.
3. It starts a chat of the card in that worktree, with your coding agent. The chat is always in the column of its card.
4. The agent reviews its changes, and writes the text of the pull request. It follows the repository's guidelines for both: the pull request template, `CONTRIBUTING.md` and the agent instructions. If there are none, it uses your `code-review` and `pr` skills.
5. It checks that the agent committed its work, and pushes the branch `agent/issue-<number>`.
6. It opens a pull request with the agent's text, and sets the label `in-review`. It adds `Closes #<number>` if the text does not have it, and a line that says that an AI wrote it.
7. After you merge, it closes the issue and removes the worktree and the local branch.

When a step fails, the issue gets `ready-for-human` and a short comment. The reason is in the card's data, and the tool tells it to you. The plugin never merges.

Everything runs as you: your GitHub connection, your machine, and your git credentials.

**Caution:** the agent runs commands on your machine, with your access. Your tool permission mode in Open-WebUI applies. In a mode that asks, a run stops at the first question.

| Valve | Default | Effect |
| --- | --- | --- |
| `WORK_ISSUES` | off | Lets agents work the issues. Off, the boards only show them. |
| `MAX_RUN_MINUTES` | `120` | Stops an agent after this time, and gives the issue to a person. |
| `SYNC_INTERVAL_MINUTES` | `5` | How often to read the issues. The default comes from `REPO_BOARD_SYNC_MINUTES`. |

## What it needs

- An admin. The tool, the prompts `/repo-board` and `/repo-board-map`, and the skill `repo-board` are for admins only while this is a prototype. The plugin installs them all.
- Optional: the skills `tdd`, `code-review` and `pr`. The agent uses them if you have them. The plugin does not install these.
- Open-WebUI v0.14.3 or newer, and the permission to use automations.
- A connection to GitHub's MCP server, with the ID `github`. The plugin reads with `get_me`, `list_issues`, `issue_read`, `list_pull_requests`, `pull_request_read` and `search_repositories`. It writes with `issue_write`, `add_issue_comment` and `create_pull_request`.
- An Open Terminal machine, or a computer that you reach through Tether, with a checkout of the repository, git access to push, and a coding agent.
- For a connection that may only read, and for GitHub's hosted server: the [GitHub CLI](https://cli.github.com) on that machine ([how it is used](#a-connection-that-may-only-read)).
- With more than one worker, Redis.
- Open-WebUI's **tool sandbox** off. The tool needs the server, so it does not load in the sandbox. With the sandbox on, a run that is under way finishes, but the boards do not sync and no issue starts.

## A connection that may only read

The plugin first makes each change through the MCP connection. If GitHub refuses the change, or the connection does not have the tool, the plugin makes the same change with `gh` on the board's machine.

- GitHub's hosted server (`https://api.githubcopilot.com/mcp`) shows a form for a label change or a pull request, and waits for you to submit it. The schedule has nobody to do that, so with this server the plugin always needs `gh`.
- `gh` must be signed in as the same GitHub user as the connection. The plugin does not write as another user.
- After any other error, such as a timeout, the plugin does not use `gh`, because the first try could have worked.
- If `gh` cannot be used either, no agent starts. Ask the tool for the status of your boards to see the reason.

**Caution:** `gh` often has more rights than the connection, such as the right to merge. The plugin does not use them, but the agent runs on the same machine and can.

## Make a board

1. Start a chat with your coding agent, on the machine that has the checkout. Turn on the **Repo Board** tool.
2. Type `/repo-board`, and give the name of the repository, or leave it empty to choose one.
3. The agent finds the repository, its checkout and its base branch, reads the code for the [architecture diagram](#the-architecture-diagram), and shows you what it found. Say yes to make the board. The folder then has the cards and the canvas.
4. Open the folder's **Tasks**, and select **Board**. The browser remembers it.

### Use a folder that you have

Give `/repo-board` the name of the folder. Its chats, tasks, files and instructions stay, and so do its own machine and directory. These things change:

- Its columns become the issue labels. Your own columns go.
- Tasks and chats in a column that is gone go to the closest one: from a column of finished work to **Done**, for example.
- The repository's open issues come in as cards.

Your own tasks stay ordinary tasks, without an issue. If you share the folder, the people who can open it see the issues too.

## Comments

New comments go both ways between an issue and its card.

- **From GitHub:** every comment on an open issue shows on the card at the next sync, with the name of its author. An edit on GitHub shows there too.
- **To GitHub:** your own comments on the card go to the issue at once, under your name. **Everybody who can see the issue can read them.**
- Comments of other people on the card stay in Open-WebUI. On GitHub they would be yours, and agents trust your comments.
- Comments from before the board had this stay in Open-WebUI.
- If you edit or delete a comment on the card, GitHub keeps it as it was.

Open-WebUI's comments are off by default. An admin turns them on in the settings, or with `ENABLE_COMMENTS=true`. Without them, nothing is copied.

## The architecture diagram

Each board has one: a canvas in its folder with the parts of the system. The setup draws it, so Open-WebUI's canvases must be on. To draw it again, or for a board from an older version, type `/repo-board-map` in a chat with your coding agent. The plugin marks the tickets in work on it:

| Mark | Color | The ticket |
| --- | --- | --- |
| ▶ | yellow | is in progress |
| 👁 | purple | is in review |
| ✋ | red | stopped, and needs a person |

- Each ticket is a live card, with a dashed line to each part that it touches. The parts take its color and symbol. When tickets share a part, red wins over yellow, and yellow over purple.
- A ticket touches the parts whose files its worktree changed. Before the first change, the paths that the issue names count.
- A finished ticket goes off the diagram, and its parts look as before.
- When an agent's work adds, removes or renames a part, or changes a connection, the agent says so with its pull request. The plugin checks it and draws it before the merge. If the agent made a mistake in it, the tool's status tells it.
- The folder's instructions tell every other chat in the folder to update the diagram with its work too. The plugin keeps its own block in them, between `<repo-board>` and `</repo-board>`, and your instructions stay.
- The diagram changes at each sync, and every 30 seconds while an agent works.
- The plugin puts each area in a frame of its own, and a ticket's card next to the first part that it touches.
- You can move the elements, and add your own. The plugin changes only its own, and leaves a part where you put it. A new map, or a change of the architecture, places the parts anew. The parts of a pull request that is closed without a merge stay until you remove them.

## The workflow's tools

Each step is a method of the **Repo Board** tool. The schedule calls the same methods as you, so a step does the same from a chat and from the schedule.

| Method | What it does | The schedule calls it |
| --- | --- | --- |
| `sync_repo_board` | Reads the issues, and puts each card in the column of its label. Copies new [comments](#comments). | yes |
| `move_issue` | Moves an issue to another column: it changes the label. | when you drag a card |
| `sync_issue_comments` | Copies the new comments of one issue. | when you comment on a card |
| `follow_pull_requests` | Finishes the issue of a merged pull request. One that was closed without a merge sends its issue to `ready-for-human`. | yes |
| `recover_lost_runs` | Sends an issue whose agent died with Open-WebUI to `ready-for-human`. | yes |
| `start_issue` | Starts an agent on the issue that you name, or on the next one that is ready. | yes, with `WORK_ISSUES` on |
| `submit_issue` | Pushes the commits in the issue's worktree, and opens the pull request. Use it after you finished an agent's work. | no: a run does this at its end |
| `stop_issue` | Stops the agent. The issue goes to `ready-for-human`. | no |
| `map_architecture` | Draws the [architecture diagram](#the-architecture-diagram). | no |
| `read_architecture`, `update_architecture` | Read the diagram, and change some parts of it. | after the work on an issue |
| `find_repos`, `create_repo_board`, `repo_board_status` | Find a repository, make its board, and show your boards. | no |

`start_issue` obeys the valves and the board: the issue must be `ready-for-agent`, assigned to you, and the only one in work. It answers with the link of the new chat, or says why nothing started. The agent goes on after the answer, also when you stop the chat that asked.

When no issue can start, the reason is on the cards that wait. Ask for the status of your boards to see it.

## Test

- `owpp check repo_board --strict` bundles it as `owpp deploy` does and checks it.
- `owpp test repo_board` runs `tests/` against the real Open-WebUI in process, a real Open Terminal and real git repositories. GitHub's MCP server, `gh` and the coding agent are stand-ins.

## Deploy

- Function type: **event**.
- `owpp deploy --only repo_board --dry-run`, then without `--dry-run`. Then turn on `WORK_ISSUES`.
