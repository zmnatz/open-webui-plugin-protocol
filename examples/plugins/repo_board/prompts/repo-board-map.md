---
name: "Repo Board: map the architecture"
tags: [github, agents]
---

Draw again the architecture diagram of my board for "{{repo | text:placeholder="owner/name, or empty with one board"}}" with `map_architecture` of the Repo Board tool. If you do not have that tool, tell me to turn on **Repo Board** in this chat's tools, and stop.

1. **Read** the repository's documents and code in its checkout on this chat's machine. Change nothing there.
2. **Choose** 5 to 15 parts that tell somebody who does not write code how the system works: screens, services, data stores and outside services. Not one part for each file. Give each one a name in plain words, and say in `about`, in up to 8 words, what it does. Give each part the paths of its files, and its tests' files too. Put the parts that run in the same place in one area, with 2 to 5 areas in all.
3. **Connect** the parts that call or feed each other, with a label of 2 to 4 words on each arrow, such as "sends the order to". Keep the arrows that tell the main story, about one for each part. Leave out arrows that you did not see in the code.
4. **Draw** it. If the answer lists source files that no part has, add them to a part and draw it again. Leave out files that are not part of the system, such as documents and settings. If the answer has `make_it_clearer`, do what it says and draw it again.
5. **Give me** the link to the canvas, and say what you had to assume.
