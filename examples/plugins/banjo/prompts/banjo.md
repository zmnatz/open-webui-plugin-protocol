---
name: "Banjo: set up a repository"
tags: [github, agents]
---

Set up Banjo for the repository "{{repo | text:placeholder="a name, owner/name, or empty to choose"}}" with the Banjo tool, in the folder "{{folder | text:placeholder="one of your folders, or empty for a new one"}}". Without a folder's name, make a new one. If you do not have that tool, tell me to turn on **Banjo** in this chat's tools, and stop.

1. **Repository.** Find it with `find_repos`. If I named none, or several match, show me the list and ask. If it has a board already, say so and stop.
2. **Checkout.** Find its checkout on this chat's machine: a folder whose `origin` is that repository. If you cannot run commands there, ask me for the path. If there is none, ask me before you clone it.
3. **Base branch.** Look in the repository's AGENTS.md, CLAUDE.md or contributing guide for the branch that pull requests go into. If they do not say, use the default branch.
4. **Issues.** Read in the same documents where the repository has its issues. If they say nothing, they are on GitHub. If they name another tracker, such as Jira, or an MCP server, use that: write the command for it as the `banjo` skill says, in `references/own-tracker.md`.
5. **Check** what you can, and change nothing:
   - `gh auth status` on the machine. The board uses `gh` for the issues and the pull requests, as the GitHub user that it is signed in as. If it is signed out, ask me to sign in under **Git accounts**, in Open-WebUI's settings of this machine.
   - Whether the base branch is protected. If it is not, warn me: the agent works with my git sign-in, so nothing else stops a push to it.
   - Which open issues are `ready-for-agent` and assigned to me. An agent can start on them soon after the board is made.
6. **Map the architecture.** Every board has a diagram of its repository. Read the documents and the code in the checkout, and choose its parts and connections. The `banjo` skill says how, under "Map a repository". Change nothing in the checkout.
7. **Confirm.** Show me the repository, the folder, the checkout, the base branch, where its issues are (and how the states of another tracker match the columns), the coding agent's model, the issues that would start, the names of the parts, and the warnings. Wait for my yes.
   With a folder that I have, tell me what changes: its columns become the issue labels, its tasks and chats go to the closest column, and everybody it is shared with sees the issues.
8. **Create** it with `create_board`: pass the parts and the connections, the folder if I named one, and the command of another tracker as `tracker`. This makes the board and the canvas in its folder. If the answer lists source files that no part has, add them and draw it again with `map_architecture`. If it has `make_it_clearer`, do what that says in the same step.
9. **Give me** the links to the folder and the canvas, and tell me to open the folder's Tasks and to choose Board under Display options. Tell me too that each ready issue gets a chat, in which I start the agent with an answer. With `WORK_ISSUES` on, in the valves of the function Banjo, agents start by themselves. If GitHub can reach this Open-WebUI from the internet, offer me `connect_webhook`, so that the board follows GitHub at once. Do not call it without my yes. Call `show_on_portal` without a screen: it changes nothing. If it lists screens, offer me the dashboard on one of them, and tell me that it shows all my boards and replaces what the screen shows. If `portal` in `board_status` already has screens, the new board is there by itself, so do not offer it. If it finds no Portal, do not mention it.
