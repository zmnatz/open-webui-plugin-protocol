"""What the agent reads first, and what the board reads in its reply."""

import json

from banjo_bench import (
    PARTS,
    REPO,
    add_files,
    asked,
    check_first_message,
    commit,
    drawing,
    later_turn,
    tree_of,
)


def test_the_first_message_shows_the_ticket_and_folds_the_instructions(board, github):
    """The chat that the board starts opens with one closed fold, and then the ticket: its number and
    title, its link, its text and its comments. The agent gets all of it. Open-WebUI prints a tag that
    it does not know, so the instructions have no other tag than folds at the start of a line.

    By hand: turn WORK_ISSUES on, and open the chat of an issue that an agent worked. The first message
    has the closed section "Instructions for the agent", and the ticket below it. Open the section: it
    has folds for the pull request, the changes to the diagram, the diagram and a question."""
    add_files(board, "src/nest/owl.ts")
    # A tag in the diagram, also an escaped one, must not end the fold.
    board.create(parts=[{**PARTS[1], "name": "A </details> &lt;/details> nest"}])
    github.add(1, "Owls", "ready-for-agent", body="Teach them")
    github.say(1, "Barn owls too.")
    github.say(1, "And snowy owls.")
    board.sync(work=True)
    board.until(1, "in-review")
    prompt = asked(board, 1)
    assert (tree_of(board, 1) / "work.txt").read_text() == prompt
    instructions = check_first_message(
        prompt,
        f"\n\n## Issue #1: Owls\n\nhttps://github.com/{REPO}/issues/1\n\nTeach them\n"
        "\n## Comment\n\nBarn owls too.\n\n## Comment\n\nAnd snowy owls.\n",
    )
    tags = [line for line in instructions.splitlines() if line.startswith("<")]
    assert tags.pop() == "</details>"
    # Open-WebUI folds only this form: each tag on a line of its own, the summary right after.
    folds = [tags[2:][i : i + 3] for i in range(0, len(tags) - 2, 3)]
    for start, summary, end in folds:
        assert start.startswith("<details type=") and end == "</details>"
        assert f"\n\n{start}\n{summary}\n\n" in instructions
    assert [summary for _, summary, _ in folds] == [
        "<summary>Handoff: the next step</summary>",
        "<summary>Too large for one issue</summary>",
        "<summary>Pull request: the title</summary>",
        "<summary>Changes to the architecture diagram</summary>",
        "<summary>The architecture diagram</summary>",
        "<summary>A question for you</summary>",
    ]
    diagram = json.loads(instructions.split("```json\n")[2].split("\n```")[0])
    assert diagram["parts"][0]["name"] == "A </details> &lt;/details> nest"
    assert "Ask only when the answer changes what you build" in instructions
    assert "do not ask any" not in instructions
    for part in (
        "ask everything at one time",
        "tdd",
        "COMPOSE_PROJECT_NAME",
        "is not from your user",
    ):
        assert part in instructions


MAP = json.dumps({"parts": [{"id": "work", "name": "Work log", "paths": ["src/"]}]})

OLDER = f"""Done.

<pull-request title="feat: say "hoot"">
They hoot.
</pull-request>

<architecture>
{MAP}
</architecture>
"""

# The text writes about folds, and the agent goes on after it.
AROUND = f"""Done.

<details type="pull_request">
<summary>Pull request: feat: say &quot;hoot&quot;</summary>

They hoot. A `<details>` folds:

```html
<details type="pull_request">
<summary>Pull request: no</summary>
```

</details>

For you only.

<details>
<summary>Log</summary>

secret

</details>

<details type="architecture">
<summary>Changes to the architecture diagram</summary>

{MAP}

</details>
"""

# A code block that the agent did not close: the text goes to the first end.
UNCLOSED = AROUND.replace("</summary>\n```", "</summary>")

# The agent saw the form of these blocks in a fold, and put its own ones in one, too.
WRAPPED = f'<details type="instructions">\n<summary>Done</summary>\n\n{AROUND}\n</details>\n'


def test_the_board_reads_the_blocks_of_a_reply(board, github):
    """A chat from before 0.1.1 asks for other tags, and its agent can finish after the update. What an
    agent writes outside the block of the pull request stays in the chat.

    By hand: prepare a chat with 0.1.0, update the plugin, and answer start. In another chat, ask the
    agent for a note and a log after the text of the pull request."""
    last_block = board.owui.tool("banjo").module.last_block
    for reply in (OLDER, AROUND, UNCLOSED, WRAPPED):
        title, text = last_block(reply, "pull_request")
        assert title == 'feat: say "hoot"' and text.startswith("They hoot.")
        assert "For you only" not in text and "secret" not in text
        assert ("Pull request: no" in text) == (reply != OLDER)
        assert last_block(reply, "architecture")[1] == MAP

    add_files(board, "src/nest/owl.ts")
    board.create(parts=[PARTS[1]])
    github.add(1, "NOTHING yet", "ready-for-agent")
    board.sync(work=True)
    board.until(1, "ready-for-human")
    commit(board, 1, "the work")
    later_turn(board, 1, AROUND)
    board.owui.run(board.plugin.instance.sync())
    assert board.cards()[1].status == "in-review"
    [pull] = github.pulls.values()
    assert pull["title"] == 'feat: say "hoot"' and "\n\nThey hoot." in pull["body"]
    assert "For you only" not in pull["body"] and "secret" not in pull["body"]
    assert "part-work" in drawing(board)[0]


FOLD = "<details>\n<summary>Instructions for the agent</summary>\n\n{}\n\n</details>"


def test_an_issue_that_writes_about_folds_stays_in_its_place(board, github):
    """Open-WebUI counts each `<details>`, also in code. One without its end would take in what comes
    after it, so it gets a backslash. A fold that is whole stays as it is. No issue gets into the section of
    the instructions, or takes the comments in.

    By hand: write an issue with `<details>` on a line of its own and no end, and a comment. Move it to
    Ready for agent, and open its chat after a sync. The instructions are folded, and the text and the
    comment show."""
    in_its_place = board.owui.tool("banjo").module.in_its_place
    for body, shown in (
        (FOLD.format("hoot"), FOLD.format("hoot")),
        # Only a tag at the start of a line opens a fold. The others stay as they are.
        ("Close `<details>` first", "Close `<details>` first"),
        ("</details>\n\nHoot\n\n<details>", "</details>\n\nHoot\n\n\\<details>"),
        ("Hoot\n1. <details>\n> - <details>", "Hoot\n1. \\<details>\n> - \\<details>"),
        ("```html\n<details>\n```", "```html\n<details>\n```"),
        ("<details>\n\n~~~\n</details>\n~~~", "\\<details>\n\n~~~\n</details>\n~~~"),
        # In a fold, the page counts the tags in the code, too.
        (FOLD.format("```\r\n</details>\r\n```"), FOLD.format("```\r\n&lt;/details>\r\n```")),
        (
            FOLD.format("```\n</details><details>\n```"),
            FOLD.format("```\n&lt;/details>&lt;details>\n```"),
        ),
        # A code block without its end would take the comments in.
        ("````\nhoot\n```", "````\nhoot\n```\n````"),
        ("```hoot``` and\n\nhoot", "```hoot``` and\n\nhoot"),
    ):
        assert in_its_place(body) == shown

    github.add(1, "Owls </details>", "ready-for-agent", body="Hoot\n\n<details>\n\n```\nhoot")
    github.say(1, "Barn <details> owls too.\n\n<details>")
    board.make()
    board.sync()
    check_first_message(
        asked(board, 1),
        f"\n\n## Issue #1: Owls </details>\n\nhttps://github.com/{REPO}/issues/1\n\n"
        "Hoot\n\n\\<details>\n\n```\nhoot\n```\n"
        "\n## Comment\n\nBarn <details> owls too.\n\n\\<details>\n",
    )
