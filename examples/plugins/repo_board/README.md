# Repo Board

**A prototype.** Shows a GitHub repository's issues as a board in Open-WebUI. The columns are the issue labels. A coding agent works the issues that you label `ready-for-agent`, one at a time, and opens a pull request for each one.

The labels are the source of truth. To move a card, change the label on GitHub. A card that you drag goes back at the next sync.

| Column | The issue |
| --- | --- |
| Needs triage | is open, and has the label `needs-triage`, no state label, or more than one |
| Needs info, Ready for agent, Ready for human, In progress, In review | is open, and has the label `needs-info`, `ready-for-agent`, `ready-for-human`, `in-progress` or `in-review` |
| Done | is closed as completed |
| Won't fix | is closed as not planned, or has the label `wontfix` |

For each `ready-for-agent` issue, the plugin does these steps:

1. It sets the label `in-progress`.
2. It fetches the base branch, and makes a worktree at `<checkout>-worktrees/issue-<number>`.
3. It starts a chat of the card in that worktree, with your coding agent.
4. It checks that the agent committed its work, and pushes the branch `agent/issue-<number>`.
5. It opens a pull request, and sets the label `in-review`.
6. After you merge, it closes the issue and removes the worktree and the local branch.

When a step fails, the issue gets `ready-for-human` and a short comment. The reason is in the card's data, and the tool tells it to you. The plugin never merges.

Everything runs as you: your GitHub connection, your machine, and your git credentials.

**Caution:** the agent runs commands on your machine, with your access. Your tool permission mode in Open-WebUI applies. In a mode that asks, a run stops at the first question.

| Valve | Default | Effect |
| --- | --- | --- |
| `WORK_ISSUES` | off | Lets agents work the issues. Off, the boards only show them. |
| `MAX_RUN_MINUTES` | `120` | Stops an agent after this time, and gives the issue to a person. |
| `SYNC_INTERVAL_MINUTES` | `5` | How often to read the issues. The default comes from `REPO_BOARD_SYNC_MINUTES`. |

## What it needs

- Open-WebUI v0.14.3 or newer, and the permission to use automations.
- A connection to GitHub's MCP server, with the ID `github`. The plugin reads with `get_me`, `list_issues`, `issue_read`, `list_pull_requests` and `pull_request_read`. It writes with `issue_write`, `add_issue_comment` and `create_pull_request`.
- An Open Terminal machine, or a computer that you reach through Tether, with a checkout of the repository, git access to push, and a coding agent.
- For a connection that may only read: the [GitHub CLI](https://cli.github.com) on that machine ([how it is used](#a-connection-that-may-only-read)).
- With more than one worker, Redis.

## A connection that may only read

The plugin first makes each change through the MCP connection. If GitHub refuses the change, or the connection does not have the tool, the plugin makes the same change with `gh` on the board's machine.

- `gh` must be signed in as the same GitHub user as the connection. The plugin does not write as another user.
- After any other error, such as a timeout, the plugin does not use `gh`, because the first try could have worked.
- If `gh` cannot be used either, no agent starts. Ask the tool for the status of your boards to see the reason.

**Caution:** `gh` often has more rights than the connection, such as the right to merge. The plugin does not use them, but the agent runs on the same machine and can.

## Make a board

1. Turn on the **Repo Board** tool in a chat with your coding agent.
2. Ask: "Make a board for owner/name. The checkout is at /path/to/it, and the base is develop."
3. Open the folder's **Tasks**, and select **Board**. The browser remembers it.

## Test

- `owpp check repo_board --strict` bundles it as `owpp deploy` does and checks it.
- `owpp test repo_board` runs `tests/` against the real Open-WebUI in process, a real Open Terminal and real git repositories. GitHub's MCP server, `gh` and the coding agent are stand-ins.

## Deploy

- Function type: **event**.
- `owpp deploy --only repo_board --dry-run`, then without `--dry-run`. Then turn on `WORK_ISSUES`.
