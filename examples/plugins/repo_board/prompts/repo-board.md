---
name: "Repo Board: set up a repository"
tags: [github, agents]
---

Set up a Repo Board for the repository "{{repo | text:placeholder="a name, owner/name, or empty to choose"}}" with the Repo Board tool, in the folder "{{folder | text:placeholder="one of your folders, or empty for a new one"}}". Without a folder's name, make a new one. If you do not have that tool, tell me to turn on **Repo Board** in this chat's tools, and stop.

1. **Repository.** Find it with `find_repos`. If I named none, or several match, show me the list and ask. If it has a board already, say so and stop.
2. **Checkout.** Find its checkout on this chat's machine: a folder whose `origin` is that repository. If you cannot run commands there, ask me for the path. If there is none, ask me before you clone it.
3. **Base branch.** Look in the repository's AGENTS.md, CLAUDE.md or contributing guide for the branch that pull requests go into. If they do not say, use the default branch.
4. **Check** what you can, and change nothing:
   - `gh auth status` on the machine. The board needs `gh` when my GitHub connection may only read.
   - Whether the base branch is protected. If it is not, warn me: the agent works with my git sign-in, so nothing else stops a push to it.
   - Which open issues have the label `ready-for-agent` and are assigned to me. An agent starts on them soon after the board is made.
5. **Map the architecture.** Every board has a diagram of its repository. Read the documents and the code in the checkout, and choose its parts and connections. The `repo-board` skill says how, under "Map a repository". Change nothing in the checkout.
6. **Confirm.** Show me the repository, the folder, the checkout, the base branch, the coding agent's model, the issues that would start, the names of the parts, and the warnings. Wait for my yes.
   With a folder that I have, tell me what changes: its columns become the issue labels, its tasks and chats go to the closest column, and everybody it is shared with sees the issues.
7. **Create** it with `create_repo_board`: pass the parts and the connections, and the folder if I named one. This makes the board and the canvas in its folder. If the answer lists source files that no part has, add them and draw it again with `map_architecture`.
8. **Give me** the links to the folder and the canvas, and tell me to open the folder's Tasks and choose Board.
