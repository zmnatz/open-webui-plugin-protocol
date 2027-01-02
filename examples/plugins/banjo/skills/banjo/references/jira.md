# A board whose issues are in Jira

Use this when the repository's instructions or the user say that the issues are in Jira Cloud. The board then reads and changes the issues there. Branches and pull requests stay on GitHub, GitLab, Forgejo or Gitea. For Jira Data Center, write a command instead: [own-tracker.md](own-tracker.md).

## Before the board

1. Find the site, such as `owls.atlassian.net`, and the key of the project, such as `OWL`. The repository's instructions often have both, or links with them. Otherwise ask. `read_jira_stages` with only the site lists the projects.
2. Call `read_jira_stages` with the site and the project.
   - "Jira is off": an admin turns on the valve `JIRA_ISSUES` in **Admin Panel > Functions > Banjo: Task Herder**. Tell the user, and wait.
   - "Jira does not accept the sign-in": the user adds the line to `~/.netrc` on the machine, as the message says. Do not write it for them, do not ask them for the token, and do not read that file.
3. Propose a table of the statuses and the columns, show it, and ask the user what to change. Do not choose for them.
4. Give the confirmed table to `create_board` as `jira_stages`, with `jira_site` and `jira_project`. Leave `tracker` out.

## The table

Each status stands for one or more columns: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `in-progress`, `in-review`, `done` and `wontfix`. `blocked` is not one of them: the "is blocked by" links in Jira fill it.

- Each status of the project needs at least one column, and each column needs a status.
- A status is for open issues or for finished ones (`done` and `wontfix`), not for both.
- When columns share a status, the state label on the issue in Jira says which one it is. Without the label, it is `needs-triage` if the status has that column, and never `ready-for-agent`.
- When a status has one column, the status alone decides. If that column is `ready-for-agent`, an agent can start on each issue that somebody moves to this status. Tell the user.
- When two statuses have the same column, the board moves an issue to the first one in the table.

For a project with the usual statuses, propose this:

| Status in Jira | Columns |
| --- | --- |
| To Do | `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human` |
| In Progress | `in-progress` |
| In Review | `in-review` |
| Done | `done`, `wontfix` |

If the project has no status for a review, give `in-progress` and `in-review` to the same one. Put a status such as "Backlog" in `needs-triage`, and one such as "QA" in `in-review`. Name the statuses that you are not sure about, and ask for each.

## After that

- To change the table, for example after the project got a new status, ask the user, and call `map_jira_stages` with the whole new table. Until then, an issue in a new status is in `needs-triage`, or in `done` if Jira counts the status as done.
- One project in Jira can be on one board of the user.
