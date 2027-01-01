---
name: "Banjo: ask how it works"
tags: [github, agents]
---

Answer my question about Banjo: "{{question | textarea:placeholder="for example, why does no agent start on issue 12?"}}" with the skill `banjo-help`. If there is no question, ask me for it, and give me three examples.

1. **Read** the skill and its page for the subject. Look in Banjo's code if the page does not say it.
2. **Look** at my boards with `board_status` of the Banjo tool if I ask about my own issue. If you do not have that tool, tell me to turn on **Banjo** in this chat's tools, and answer in general. Change nothing.
3. **Answer** first, then say why, and what I can do.
4. **If Banjo is wrong**, or I miss something, offer to write an issue for its repository with me. Send nothing without my yes.
