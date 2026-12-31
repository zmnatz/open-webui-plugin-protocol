# Proposal: a better name, and a board that asks for your input

Status: proposed, for [#352](https://github.com/zmnatz/open-webui-plugin-protocol/issues/352). Nothing here is built. The [decisions](#decisions-to-make) are at the end.

## The name

"Repo Board" names the least special part: the board. It does not say that agents do the work, or that the work ends in a pull request. It also says "repo", but the cards are issues, and the issues can be in [another tracker](README.md#another-tracker).

A good name says that something takes an issue through a workflow. It leaves the word "board" free for the folder with the cards. It is also short enough for a command.

### Suggestions

| Name | Command | For | Against |
| --- | --- | --- | --- |
| **Issue Shepherd** (recommended) | `/shepherd` | It guides each issue to its merge, and a person stays in charge. "A board" stays the word for the folder. | It is a metaphor. Some agent skills for pull requests are called "shepherd". |
| **Issue Workbench** | `/workbench` | The place where you and the agents work on issues. | It does not say that the work moves by itself. |
| **Issues to Pull Requests** | `/issues` | Nobody has to ask what it does. | Long, and dull in a list of tools. |
| **Issue Desk** | `/desk` | Fits a board that brings you questions. | Sounds like a help desk. |
| **Issue Pilot** | `/pilot` | Short, and suggests guiding. | Close to Copilot, which also works GitHub issues. |

### Names to avoid

A web search on 2026-12-30 found coding-agent tools that use these names already:

| Name | Used by |
| --- | --- |
| Relay | [ctrlrelay](https://github.com/AInvirion/ctrlrelay), [relay-agent](https://pypi.org/project/relay-agent/) and others |
| Dispatch | [misospace/dispatch](https://github.com/misospace/dispatch), also a board on GitHub issues |
| Baton, Handoff | [keinstn/baton](https://github.com/keinstn/baton), and several tools called "handoff" |
| Issue Runner | [an MCP server](https://lobehub.com/mcp/iamnotdou-issue-runner) that runs one agent for each issue |
| Agent Board, Agent Kanban | [an Obsidian plugin](https://community.obsidian.md/plugins/agent-board), [saltbo/agent-kanban](https://github.com/saltbo/agent-kanban) and others |

The search found no coding-agent tool with the exact name of a suggestion above. It was a quick search, not a trademark check.

### What a rename costs

Change only the title at first, and keep the id `repo_board`.

- **The title** is what people see: `title` in `plugin.yaml`, the README, the blog post, the menu, the screenshots, and the texts that the plugin writes. The prompts can get new names in the same change.
- **The id** is the folder name, and it is a key for saved data. With a new id, all of this needs a migration:
    - the boards, which are in the user valves of the function `repo_board`
    - the link between each card and its issue, which is in the card's data under `repo_board`
    - the valves, the variable `REPO_BOARD_SYNC_MINUTES`, the release tags and the page's address
    - the Docker label and the temporary folders, which the cleanup uses to find what is left

A full deploy also deletes the function with the old id. Without a migration, a user loses their boards.

The pull request for [#349](https://github.com/zmnatz/open-webui-plugin-protocol/issues/349) changes many of the same files. Rename after it merges.

## What needs you today

Work can wait for you in six ways. They are in four columns, and no view shows them together.

| It waits for | Column | How you find out |
| --- | --- | --- |
| Your **start**, with `WORK_ISSUES` off | Ready for agent | An unread chat, and the status |
| An answer or an approval, in a chat that you started | In progress | The chat. The board does not notice. |
| An answer or an approval, in a run that the board started | Ready for human | The board has stopped the agent. See below. |
| Help after a failure, or after a pull request that was closed | Ready for human | The status gives the reason |
| Work that only a person can do | Ready for human | The same column as the failures |
| Your review and merge | In review | The column, or GitHub |

Four problems follow from this:

1. **A question ends the run.** If an agent asks something in a run of the board, `wait_for_reply` in `shared/work.py` raises "The agent needs an approval", and `work` stops the agent. Open-WebUI then refuses the answer, because the run is over. The prompt also tells the agent not to ask. So it guesses, or it gives up.
2. **The card does not say what is wrong.** The reason is in the card's data. You see it only when you ask for the status of your boards in a chat.
3. **The board does not call you.** It sends no notification when an issue goes to **Ready for human**.
4. **An answer does not restart the work on the board.** After a comment, you must also drag the card, and the agent starts again in a new chat. If you answer in the old chat, the agent works, but the card stays in **Ready for human** until there is a pull request.

## Improvements

They are in the order to build them. Each one is useful alone, and each needs an issue of its own.

### 1. Let the agent ask, and keep it waiting

When a run has an open question or approval, the board leaves the agent alone, and starts it on nothing else. Your answer in the chat continues the same run.

- Open-WebUI has the parts. It shows the questions of its coding agents as `ask_user`, with buttons, and keeps the answer for the running agent. `GET /api/v1/activity/waiting` lists the user's chats that wait.
- The prompt changes from "do not ask any" to: ask only when the answer changes what you build, and ask everything at one time.
- `MAX_RUN_MINUTES` does not count the time that the agent waits for you.
- A waiting agent does not survive a restart of Open-WebUI. `recover_lost_runs` then gives the issue to a person, with the question as the reason.
- One waiting issue must not block the others for a night. After a set time, the board can start the next ready issue.

### 2. Save the question when an agent stops

An agent that cannot do the issue ends with a folded section, `<details type="question">`, as it does now for the pull request. It has the question, the choices, and what the agent recommends. The board saves it as the reason, in place of "The agent made no commits".

### 3. One mark for everything that waits for you

The board gives each card that waits for you the tag `needs-you`, and removes the tag when you have acted. Open-WebUI can filter tasks by tag, so one filter shows the whole list, across all columns and all boards.

- A tag fits better than a new column. An issue in review and an issue with a question both wait for you, but they are in different steps of the workflow.
- The tag is only in Open-WebUI. The labels on GitHub stay as they are.
- `repo_board_status` gets a list `needs_you`, the oldest first. Each entry has the issue, the kind (start, question, approval, failure, review), the question or reason, the time that it waits, and the link to the place where you act.
- The diagram's ✋ then means "waits for you", also for an issue in progress.

### 4. Put the question on the card, and in your inbox

The board writes the question or the reason as a comment on the card, with a link to the chat.

- The comment has no author, like those that the sync brings from GitHub. Only your own comments go to the issue, so this one stays private.
- The plugin adds an entry to Open-WebUI's inbox for the comment, as Open-WebUI does for a comment of a person. It sends one for each question, not one for each sync.
- It needs comments and notifications to be on in Open-WebUI. Without them, the tag and the status still work.

### 5. An answer continues the work

- If you answer in the chat of a card in **Ready for human**, the card goes to **In progress** at once.
- If you comment on a card that has a question, the board gives the comment to the agent in the same chat. You do not drag the card.

**Caution:** your comment on a card also goes to the issue, where others can read it. The question's comment must say so, and must offer the chat for a private answer.

### 6. Ask before the work starts

A short run reads a **Needs triage** issue and the code, and changes nothing. It answers with "ready", or with the questions that an agent would otherwise guess at. You answer them on the card, and only you move it to **Ready for agent**. This is the "unattended triage" that [#316](https://github.com/zmnatz/open-webui-plugin-protocol/issues/316) left for later.

### 7. Show which reviews wait for you

**In review** does not say whose turn it is. The board can read the checks and the reviews of the pull request, and set `needs-you` only when the checks are green. When the checks fail or a reviewer asks for changes, it can offer the agent that text in the chat of the card. Only text from people who can write to the repository may reach the agent.

### Not recommended

- **An answer by default after some time.** The agent would then build on a guess, which is the problem to solve.
- **The question as a public comment on GitHub.** It can show private details of the machine or the chat. A public comment can be an option later.
- **A reminder at each sync.** A person soon ignores it. If you need one, send one summary each day.

## Decisions to make

1. **The name.** Recommended: Issue Shepherd.
2. **How far the rename goes.** Recommended: the title and the prompts, not the id.
3. **What to build first.** Recommended: 1, 2 and 3 together. The agent can then ask, and you can see it in one place. Then 4 and 5.
4. **A tag or a column** for what waits for you. Recommended: a tag.
5. **How long a question holds the board** before the next issue starts. Recommended: 15 minutes, as a valve.
