---
name: "Banjo: set up a repository"
tags: [issues, agents]
---

Set up Banjo for the repository "{{repo | text:placeholder="a name, owner/name, or empty to choose"}}" with the Banjo tool, in the folder "{{folder | text:placeholder="one of your folders, or empty for a new one"}}". Without a folder's name, make a new one. If you do not have that tool, tell me to turn on **Banjo** in this chat's tools, and stop.

1. **Repository.** Find it with `find_repos`. Without `forge`, it searches each site that a command-line tool on the machine is signed in to, and each answer has its `forge` and `host`. If I named none, or several match, show me the list and ask. If it finds nothing or gives an error, go on: the checkout can say more.
2. **Checkout.** Find its checkout on this chat's machine: a folder whose `origin` is that repository. If you cannot run commands there, ask me for the path. If there is none, ask me before you clone it.
3. **Site.** Find which kind of site the repository and its pull requests are on, and which server. Stop at the first of these that says it:
   1. The repository's own documents: AGENTS.md, CLAUDE.md or the contributing guide, and the pages that they link to.
   2. The checkout's `origin`. `github.com` is GitHub, `gitlab.com` is GitLab, and `codeberg.org` is Forgejo.
   3. The tools that are signed in on the machine: `gh auth status` for GitHub, `glab auth status --all` for GitLab, and `tea login list` for Forgejo and Gitea. It is the site of the tool that is signed in to the server of `origin`.

   If these do not settle it, ask me. Do not guess. `forge` is `github`, `gitlab` or `forgejo`, and Gitea is `forgejo` too. `host` is the server, such as `git.example.com`, or `http://git.example.com:3000` without https. GitHub works only on `github.com`. Call `find_repos` with this `forge` and `host`, and with the repository's name. If `has_board` is true, say so and stop.
4. **Base branch.** Look in the same documents for the branch that pull requests go into. If they do not say, use the default branch.
5. **Issues.** Read in the same documents where the repository has its issues. If they say nothing, they are on the repository's own site. If they name Jira, or I do, call `read_jira_stages`. Leave out the address if nobody gave one: it uses the Jira that this machine has a sign-in for. Then ask me which issues of the project are for this repository and which columns each status stands for. Show me the JQL query with what it finds, as the `banjo` skill says in `references/jira.md`. Do not choose for me. If they name another tracker, or an MCP server, write the command for it as the skill says in `references/own-tracker.md`.
6. **Check** what you can, and change nothing:
   - The sign-in, with the tool of that site. The board uses this tool for the issues and the pull requests, as the user that it is signed in as. If the tool is missing or signed out, tell me what to do, and wait. Do not sign in for me, and do not ask me for a token.

     | Site | Check on the machine | To sign in |
     | --- | --- | --- |
     | GitHub | `gh auth status` | **Git accounts**, in Open-WebUI's settings of this machine |
     | GitLab | `GITLAB_HOST=<host> glab api user`, with the host without `http://` | `glab auth login` in a terminal there |
     | Forgejo, Gitea | `tea login list` has the server. Then `tea api -i --login <its name there> user` answers with the status 200. | `tea login add` in a terminal there. `fj` does not work. |
   - Whether the base branch is protected. If it is not, warn me: the agent works with my git sign-in, so nothing else stops a push to it.
   - Which open issues are `ready-for-agent` and assigned to me. An agent can start on them soon after the board is made.
7. **Map the architecture.** Every board has a diagram of its repository. Read the documents and the code in the checkout, and choose its parts and connections. The `banjo` skill says how, under "Map a repository". Change nothing in the checkout.
8. **Confirm.** Show me the repository, its site and server, the folder, the checkout, the base branch, where its issues are (and the JQL query and the table of the statuses in Jira, or of the states of another tracker, and the columns), the coding agent's model, the issues that would start, the names of the parts, and the warnings. Wait for my yes.
   With a folder that I have, tell me what changes: its columns become the issue labels, its tasks and chats go to the closest column, and everybody it is shared with sees the issues.
9. **Create** it with `create_board`: pass `forge` and `host`, the parts and the connections, the folder if I named one, and for Jira `jira_site`, `jira_project`, the query as `jira_jql`, `jira_labels`, and the table as `jira_stages`, or the command of another tracker as `tracker`. This makes the board and the canvas in its folder. If the answer lists source files that no part has, add them and draw it again with `map_architecture`. If it has `make_it_clearer`, do what that says in the same step.
10. **Give me** the links to the folder and the canvas, and tell me to open the folder's Tasks and to choose Board under Display options. Tell me too that each ready issue gets a chat, in which I start the agent with an answer. With `WORK_ISSUES` on, in the valves of the function Banjo, agents start by themselves. If the repository's site can reach this Open-WebUI with `https`, offer me `connect_webhook`, so that the board follows the site at once. GitHub, GitLab.com and Codeberg need an address on the internet. Do not call it without my yes. Call `show_on_portal` without a screen: it changes nothing. If it lists screens, offer me the dashboard on one of them, and tell me that it shows all my boards and replaces what the screen shows. If `portal` in `board_status` already has screens, the new board is there by itself, so do not offer it. If it finds no Portal, do not mention it.
