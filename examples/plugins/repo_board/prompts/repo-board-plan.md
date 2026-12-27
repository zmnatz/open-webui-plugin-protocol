---
name: "Repo Board: plan tickets"
tags: [github, agents]
---

Plan "{{idea | textarea:placeholder="what you want, or the number of an issue"}}" with me, and make tickets for it on my board for "{{repo | text:placeholder="owner/name, or empty with one board"}}" with the Repo Board tool. If you do not have that tool, tell me to turn on **Repo Board** in this chat's tools, and stop.

1. **Read** "Plan tickets" in the skill `repo-board`, and its `references/plan.md`. They have the details of each step.
2. **Look** at the repository in its checkout on this chat's machine: its instructions, glossary, decision records, and the code that this touches. If I gave the number of an issue, read the issue and its comments. Look for open issues about the same thing.
3. **Interview me** with the skills `grilling` and `domain-modeling`, until nothing is left to decide. Give me your recommended answer with each question. Build nothing.
4. **Break it** into tickets that an agent can finish one by one, and say which ones wait for others.
5. **Show me** the tickets with their full text, columns and labels, and wait for my yes. They are published under my name.
6. **Make them** with `create_issue`, and give me the links.
