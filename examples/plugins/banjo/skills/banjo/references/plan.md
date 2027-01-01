# From an idea to tickets

The user decides what to build. An agent that never saw this chat builds it later, from the text of one ticket. So settle the decisions first, and then put them in the tickets.

## Interview

Use the skills `grilling` and `domain-modeling`: together they are `grill-with-docs`, which only the user can call. If the chat started with that skill, the interview is under way already.

If you do not have them, offer to install them on this machine with `gh skill install mattpocock/skills <skill> --scope user --agent <your agent>`. They are Matt Pocock's skills, from `https://github.com/mattpocock/skills`. The command needs `gh`, also when the user's repository is on another site. Install nothing without a yes. If the user does not want them, do this:

1. List the decisions that the idea needs, and which ones depend on others.
2. Look up facts in the code, the documents and the issues yourself. Ask the user only for decisions.
3. Ask all questions that can be answered now, numbered, each with the answer that you recommend. Wait for the answers, and then ask the questions that they open.
4. Stop when nothing is left to decide. Say what you understood, and wait for a yes.

## The documents

The interview can change the glossary or add a decision record. Do not write them in the checkout: agents and the user work from it. When there is the first thing to write, make a worktree at `<checkout>-worktrees/plan-<name>`, on a new branch `plan/<name>` from the latest base branch, and write there.

After the interview, show the user what changed. After their yes, commit it, push the branch, and open a pull request as the repository's guidelines say. The user merges it. An agent starts from the base branch, so it sees these documents only after that merge.

## Break it into tickets

- Each ticket is a thin slice through all layers that somebody can try when it is done. "The database part" is not one.
- One agent can finish it in one sitting, with the tests.
- If one ticket is enough, make one.
- A ticket waits for another one only when it cannot start without it. The board works one ticket at a time, the oldest first, and leaves one that waits.
- The site keeps these links. On GitLab without a paid plan, and on Forgejo or Gitea with the repository's issue dependencies off, no ticket can wait for another one. Then give no `blocked_by`. Put only the first ticket in `ready-for-agent`, and the others in `needs-triage`. Tell the user to move each one when the one before it is merged.
- Work that only a person can do, such as an account or a design choice, is a ticket for `ready-for-human`.

Follow the repository's issue template. If there is none, write:

```markdown
## What to build

What is different for the user when it is done, and the decisions from the interview that this ticket needs.

## Acceptance criteria

- [ ] Something that can be checked
```

When the tickets make sense only together, recommend a branch for the feature: the base branch gets nothing until all is done. Tickets that are each useful alone do not need one. The label `part-of:<branch>` on a ticket says that its work starts from that branch and goes into it. If the documents of the interview belong to the feature, their pull request goes into that branch too.

Use the words of the glossary. Name files only where that makes the ticket clearer: the board uses them to show the ticket on the diagram, and they get old. Put nothing private in the text.

## Make them

1. Show the user all tickets, numbered: the title, the text, what each one waits for, its column, and its labels. One call of `create_issue` without `confirmed` makes nothing, and gives the labels that the repository has. Ask whether to split, join or change some. Say that they are published under the user's name.
2. Ask whether the columns and the labels are right. `ready-for-agent` starts an agent on the first ticket within minutes. If the pull request with the documents is still open, recommend `needs-triage` until it is merged.
3. If the user wants a branch for the feature, push it first, in the checkout: `git fetch origin` and `git push origin origin/<base>:refs/heads/<branch>`. Then give the branch as `feature` in each call of `create_issue`. The name of the branch has at most 42 characters.
4. After a yes, call `create_issue` with `confirmed` for each ticket, one after the other. Make a ticket after those that it waits for, and give their numbers in `blocked_by`. Give `this_chat` false, unless there is only one ticket. If an answer has an error that says that the ticket is made, do not make it again: tell the user.
5. If the plan started from an issue, put "Part of #12" in each ticket. Leave that issue as it is, and ask the user whether to close it.
6. Give the user the links, and say which ticket is first.
