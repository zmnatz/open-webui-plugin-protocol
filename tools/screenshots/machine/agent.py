"""A stand-in for a coding agent, for the live suite and the screenshots of Repo Board. It speaks the
Agent Client Protocol, as Open Terminal expects, and does real work with git in its directory: what
WORK says for the number of the issue. While the file /tmp/hold is there, it waits before it ends, so
that a test can look at an issue in progress."""

import json
import subprocess
import sys
import time
from pathlib import Path

PULL = """

<details type="pull_request">
<summary>Pull request: {title}</summary>

## Summary

{summary}

## Evidence

`python3 -m unittest` passes.

</details>
"""

# The issue: a file, what to replace in it, and the pull request.
WORK = {
    "3": {
        "file": "api/sightings.py",
        "old": '    SEEN.append({"owl"',
        "new": '    if not place.strip():\n        raise ValueError("Say where you saw it")\n'
        '    SEEN.append({"owl"',
        "title": "fix: refuse a sighting without a place",
        "summary": "A sighting without a place is refused, with a message that says what is missing.",
    },
    "5": {
        "file": "jobs/digest.py",
        "old": "def digest(sightings):\n    return ",
        "new": 'TITLES = {"en": "Owls of the week", "nl": "Uilen van de week", "de": "Eulen der Woche"}\n'
        '\n\ndef digest(sightings, language="en"):\n    return TITLES[language] + "\\n" + ',
        "title": "feat: send the digest in the reader's language",
        "summary": "The digest has a title in Dutch and in German, too.",
    },
    "6": {
        "file": "web/map.js",
        "old": "${sighting.place}`",
        "new": "${sighting.place}, ${sighting.seen_at}`",
        "title": "feat: show when an owl was seen",
        "summary": "The label on the map has the date of the sighting after the place.",
    },
}
# This issue lacks something, so the agent asks. A comment on the card answers it.
ASKS = {"5": "Which languages does the digest need? The issue does not say, so I changed nothing."}
ANSWER = "Dutch and German"
MODELS = {"currentModelId": "scripted"}
MODELS["availableModels"] = [{"modelId": "scripted", "name": "Scripted agent"}]


def send(message):
    print(json.dumps({"jsonrpc": "2.0", **message}), flush=True)


def update(session, **what):
    send({"method": "session/update", "params": {"sessionId": session, "update": what}})


def say(session, text):
    content = {"type": "text", "text": text}
    update(session, sessionUpdate="agent_message_chunk", content=content)


def work(cwd, session, prompt):
    number = prompt.partition('<details type="issue" number="')[2].partition('"')[0]
    if number in ASKS and ANSWER not in prompt:
        return say(session, ASKS[number])
    todo = WORK[number]
    say(session, f"I read the instructions of the repository, and change `{todo['file']}`.")
    file = Path(cwd, todo["file"])
    file.write_text(file.read_text().replace(todo["old"], todo["new"]))
    who = ["-c", "user.name=Scripted agent", "-c", "user.email=agent@example.com"]
    test = ["python3", "-B", "-m", "unittest"]
    for command in (test, ["git", *who, "commit", "-qam", todo["title"]]):
        subprocess.run(command, cwd=cwd, check=True, capture_output=True)
    while Path("/tmp/hold").exists():
        time.sleep(0.2)
    say(session, "\n\nThe tests pass, and my review found nothing to fix." + PULL.format(**todo))


sessions = {}
for line in sys.stdin:
    message = json.loads(line)
    if "id" not in message or "method" not in message:
        continue
    method, params, result = message["method"], message.get("params") or {}, {}
    if method == "initialize":
        result = {"protocolVersion": 1, "agentCapabilities": {}}
    elif method == "session/new":
        session = f"s{len(sessions) + 1}"
        sessions[session] = params["cwd"]
        result = {"sessionId": session, "models": MODELS}
    elif method == "session/prompt":
        session = params["sessionId"]
        work(sessions[session], session, "".join(p.get("text", "") for p in params["prompt"]))
        result = {"stopReason": "end_turn"}
    send({"id": message["id"], "result": result})
