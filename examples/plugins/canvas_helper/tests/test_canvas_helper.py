"""Canvas Helper on the test harness. Run with `owpp test canvas_helper`."""

import json
import re
from pathlib import Path

import pytest

MODEL = "canvas-helper"
SKILL = "svelte-flow"
PLUGIN = Path(__file__).resolve().parents[1]
PROMPTS = {
    "canvas-flowchart",
    "canvas-architecture",
    "canvas-sequence",
    "canvas-mind-map",
    "canvas-from-chat",
    "canvas-review",
    "canvas-to-code",
}


@pytest.fixture(autouse=True)
def a_base_model(owui):
    """The instance has a model before the plugin loads: the helper is built on it."""
    owui.add_model("claude-sonnet-5")


@pytest.fixture
def ada(owui):
    return owui.add_user("Ada Lovelace")


def draw(owui, user, **call) -> dict:
    """The canvas that Open-WebUI's own `manage_canvas` makes of the call."""
    from open_webui.models.canvases import Canvases
    from open_webui.tools.builtin import manage_canvas

    result = json.loads(
        owui.run(manage_canvas(**call, __request__=owui.request(user), __user__={"id": user.id}))
    )
    assert result.get("status") == "success", result
    return owui.run(Canvases.get_canvas_by_id(result["id"])).data


def test_the_model_is_there_for_everyone(owui, plugin):
    """The function installs the model Canvas Helper, public, with suggested prompts and the
    skill `svelte-flow`.

    By hand: as a user, choose Canvas Helper in a new chat. Four suggestions are below the
    message box.
    """
    model = owui.models[MODEL]
    meta = model.meta.model_dump()
    assert meta["skillIds"] == [SKILL] and len(meta["suggestion_prompts"]) == 4
    assert model.access_grants[0].principal_id == "*"
    assert owui.skills[SKILL].access_grants[0].principal_id == "*"


def test_the_model_can_draw_and_read_the_skill(owui, plugin, ada):
    """A user's chat with Canvas Helper gives the model Open-WebUI's canvas tools, the tool that
    reads a skill, and its instructions.

    By hand: ask Canvas Helper to draw a flowchart. A canvas opens beside the chat.
    """
    owui.run(owui._rt.refresh_models())
    owui.send(ada, "Draw something", model=MODEL, session_id="browser")
    request = owui.completions[-1]
    request = request.get("body", request)
    tools = {tool["function"]["name"] for tool in request.get("tools", [])}
    assert {"manage_canvas", "search_canvases", "view_skill"} <= tools
    system = request["messages"][0]["content"]
    assert "manage_canvas" in system and SKILL in system


def test_the_prompts_are_there_for_everyone(owui, plugin):
    """The function installs a prompt for each common use, and every user can use it.

    By hand: type /canvas in the message box. The seven prompts are listed. Choose
    /canvas-flowchart: a form asks for the process.
    """
    from open_webui.models.prompts import Prompts

    prompts = {p.command.lstrip("/"): p for p in owui.run(Prompts.get_prompts())}
    assert set(prompts) >= PROMPTS
    for command in PROMPTS:
        assert prompts[command].access_grants[0].principal_id == "*", command


def test_the_skills_example_draws_on_a_canvas(owui, plugin, ada):
    """The example call in the skill works with Open-WebUI's own `manage_canvas`: three boxes and
    two arrows are on the new canvas.

    By hand: ask Canvas Helper for "a web app, an API and an orders database". The three boxes
    are on the canvas, joined by arrows, and the database is a cylinder.
    """
    text = (PLUGIN / "skills" / SKILL / "SKILL.md").read_text()
    call = json.loads(re.search(r"```json\n(.*?)```", text, re.S).group(1))
    data = draw(owui, ada, **call)
    assert set(data["nodes"]) == {"web", "api", "db"} and len(data["edges"]) == 2
    assert data["nodes"]["db"]["shape"] == "cylinder"


def test_the_skill_names_only_shapes_that_exist(owui, plugin):
    """Each shape that the skill recommends is one that Open-WebUI's canvas has.

    By hand: nothing to do; the canvas refuses a shape it does not know.
    """
    from open_webui.utils.canvases import SHAPES

    text = (PLUGIN / "skills" / SKILL / "SKILL.md").read_text()
    line = next(line for line in text.splitlines() if "Let shapes carry meaning" in line)
    named = set(re.findall(r"`(\w+)`", line))
    assert named and named <= set(SHAPES)


def test_the_mermaid_patterns_become_boxes_groups_and_messages(owui, plugin, ada):
    """What the skill says about Mermaid is true of Open-WebUI's canvas: a `subgraph` becomes a
    group around its boxes, and a sequence diagram keeps the order of its messages.

    By hand: use /canvas-architecture and /canvas-sequence. The first canvas has a group for each
    zone, and the second has the messages from top to bottom.
    """
    flow = (
        "flowchart LR\n subgraph cloud[Cloud]\n  api[API] --> db[(Orders)]\n end\n web[Web] --> api"
    )
    nodes = draw(
        owui, ada, method="create", title="a", operations=[{"action": "mermaid", "source": flow}]
    )["nodes"].values()
    assert [n["label"] for n in nodes if n["type"] == "group"] == ["Cloud"]
    assert {n.get("text") for n in nodes if n["type"] == "text"} == {"API", "Orders", "Web"}
    talk = "sequenceDiagram\n User->>API: sign in\n API-->>User: a token"
    edges = draw(
        owui, ada, method="create", title="b", operations=[{"action": "mermaid", "source": talk}]
    )["edges"].values()
    assert [e["label"] for e in sorted(edges, key=lambda e: e["order"])] == ["sign in", "a token"]
