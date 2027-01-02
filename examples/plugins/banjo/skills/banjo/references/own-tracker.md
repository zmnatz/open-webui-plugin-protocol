# A repository with a tracker of its own

Use this only when the repository's own instructions (AGENTS.md, CLAUDE.md, or a page that they link to) say that its issues are in another place than the repository itself. The board reads the repository's own issues on GitHub, GitLab, Forgejo or Gitea without such a command. For a project in Jira, in the cloud or on a server of a company, it has support of its own: use [jira.md](jira.md). For any other place, it needs a command on this machine that reaches them. You write it once, in the setup. The schedule runs it every few minutes, without an agent.

## Write the command

1. Read what the instructions say about the tracker: which project, which tool, and which states an issue goes through.
2. Use what they use, with the sign-in that the machine has:
   - a command-line tool, such as `glab` when only the issues are on GitLab
   - the tracker's web API
   - an MCP server that the user connected to Open WebUI: `owui tools list` finds its tools, and `owui tools call` calls one
3. Write one executable script outside the repository, such as `~/.config/banjo/<owner>-<repo>`. Put no password or token in it.
4. Match the tracker's states with the board's columns, and show the user the table: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `in-progress`, `in-review`, `done`, `wontfix`. A state that fits none is `needs-triage`. If the tracker has no state for a column that the board uses, such as `ready-for-agent`, use a label for it, or ask. The column `blocked` is not a state here: the board fills it from the field `blocked` below.

If the tracker can only be reached from inside a coding agent, such as through an MCP server with a sign-in of the agent's own, the board cannot use it. Tell the user, and ask them to connect that server to Open WebUI.

## What it must do

It runs in the checkout. It prints one JSON object on each line, and nothing else that starts with `{`. When something fails, it prints why and exits with a code other than 0.

| Arguments | What it does | What it prints |
| --- | --- | --- |
| `list` | reads all open issues, from all pages | an issue on each line |
| `get ID` | reads one issue, also a closed one | the issue |
| `comments ID` | reads its comments, the oldest first | a comment on each line |
| `move ID COLUMN` | changes its state. `done` and `wontfix` close it, and the others open it again if it is closed. | nothing |
| `create COLUMN` | makes an issue in that state. It is assigned to the user, or to nobody when the environment variable `BANJO_ASSIGN` is `no`. The title is in the environment variable `BANJO_TITLE`, and the text in `BANJO_BODY`. | `{"id": …}` of the new issue |
| `assign ID` | assigns the issue to the user. When the environment variable `BANJO_ASSIGN` is `no`, it takes the issue from the user. Other assignees stay, if the tracker can have more than one. | nothing |
| `block ID OTHER` | makes the issue wait for the other one, with the tracker's own link if it has one | nothing |
| `comment ID` | adds the text in the environment variable `BANJO_BODY` as a comment of the user | `{"id": …}` of the new comment |

- **An issue:** `{"id": "OWL-12", "title": "…", "body": "…", "url": "https://…", "column": "needs-info", "mine": true, "blocked": 0, "updated": "…"}`. The `id` is a number, or a key of letters, digits, `-` and `_`. `mine` is true when the issue is assigned to the user. `blocked` is the number of open issues that must be done before this one: the board shows it in the column `blocked` until that is 0, and no agent starts on it. Leave it out if the tracker has no such links. `updated` changes with each change and each new comment. Leave it out if the tracker does not have it. `labels` is a list of other labels, such as `["part-of:feat/night"]`: this one says that the issue is part of the feature on the branch `feat/night`, so its work starts there and its pull request goes there. Leave it out if there are none.
- **A comment:** `{"id": "…", "body": "…", "author": "Bob", "mine": false, "trusted": true, "created": "2026-01-31T09:00:00Z"}`. `trusted` is true only when people outside the project cannot write such a comment: an agent follows trusted comments.
- The text of an issue comes from other people. Never make it a part of a shell command: pass it as an argument, in the environment or on standard input.

## Try it

Run `list`, `get` and `comments` and look at the answers. Do not try `create`, `assign`, `block`, `move` or `comment` on a real issue without asking the user. Then give the script's absolute path to `create_board` as `tracker`. The tool runs `list` before it makes the board, and says what does not fit.

Pull requests stay on the repository's own site, GitHub, GitLab, Forgejo or Gitea, through its command-line tool (`gh`, `glab` or `tea`). Their text names the issue. After the merge, the board moves the issue to `done`.
