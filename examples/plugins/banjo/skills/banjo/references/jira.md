# A board whose issues are in Jira

Use this when the repository's instructions or the user say that the issues are in Jira: Jira Cloud, or Jira Data Center or Server on a server of a company. The board then reads and changes the issues there. Branches and pull requests stay on GitHub, GitLab, Forgejo or Gitea. This is experimental: tell the user so, and recommend a test project first.

## Before the board

1. Find the address of Jira, such as `owls.atlassian.net` or `jira.example.com/jira`, and the key of the project, such as `OWL`. The repository's instructions often have both, or links with them. Without a project, `read_jira_stages` lists the projects.
   - When nobody named an address, leave `site` out. Banjo then uses the Jira that the machine has a sign-in for. Tell the user which one it is: the answer has it as `site`.
   - "a sign-in for more than one Jira" or "no sign-in to Jira that Banjo knows": ask the user for the address.
   - Use `http://` only when the user gave the address with it: others on the network can read the token.
2. Call `read_jira_stages` with the project, and with the site if there is one.
   - "Jira is off": an admin turns on the valve `JIRA_ISSUES` in **Admin Panel > Functions > Banjo: Task Herder**. Tell the user, and wait.
   - "Jira does not accept the sign-in": the user puts a token in a file on the machine, as the message says. Do not write it for them, do not ask them for the token, and do not read `~/.netrc`, `~/.config/banjo/jira/` or `JIRA_API_TOKEN`.
3. Ask which issues of the project are for this repository. A project can have those of many repositories and teams, and the board takes those that the user created or has assigned to them. Write a JQL query for them, such as `component = "web"` or `labels = web`, and call `read_jira_stages` with it as `jql`. Show the user the query, the number of open issues and the examples, and change it until it is right. See [the query](#the-query).
4. Propose a table of the statuses and the columns, show it, and ask the user what to change. Do not choose for them.
5. Give the confirmed table to `create_board` as `jira_stages`, with the `site` of the last answer as `jira_site`, `jira_project`, and the query as `jira_jql`. Give the labels that a new issue needs as `jira_labels`. Leave `tracker` out.

## The query

The board has only the issues of the project that the query finds, and of these only those that the user created or has assigned to them. It adds the project and the open statuses itself.

- A board needs a query. For all issues of the project, use `project = OWL`. Use it only when the user wants that.
- Do not use the status or the state labels, such as `ready-for-agent`, in it. The board changes them, and the issue would leave the query during the work. Leave out `ORDER BY`.
- A new issue from the board must fit, too. For `labels = web`, give `jira_labels` as `["web"]`. The board cannot set other fields: in place of `component = "web"`, use `component = "web" OR labels = web`, with that label.
- `assignee = currentUser()` is the user whose sign-in is on the machine.
- When an issue leaves the query, its task stays, and no agent starts on it. `outside_the_query` in `board_status` lists it.
- Several boards can have the same project, each with its own query. Make sure that no issue is in two of them: two agents could work it.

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

- To change the query, the table or the labels of new issues, ask the user, and call `update_jira`. Give the whole new table. The project can get a new status, for example. Until then, an issue in a new status is in `needs-triage`, or in `done` if Jira counts the status as done.
