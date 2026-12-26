"""Canvas Helper on a real Open-WebUI: the model draws on a canvas, and its prompts."""

from __future__ import annotations

import pytest
from conftest import URL, send

ASK = "Draw a flowchart of a customer returning an order"


@pytest.fixture(scope="module", autouse=True)
def base_model(api):
    """The stack's model has none of the names that the plugin prefers."""
    before = api.valves("canvas_helper", MODEL_BASE_CANVAS_HELPER="screenshot-model")
    yield
    api("POST", "/api/v1/functions/id/canvas_helper/valves/update", before)


def test_it_draws_on_a_canvas_beside_the_chat(user, shot):
    """By hand: as a user, choose Canvas Helper in a new chat and ask for a flowchart. A canvas
    with the flowchart opens beside the chat."""
    user.goto(f"{URL}/?models=canvas-helper")
    send(user, ASK)
    user.get_by_text("What should I change?").wait_for()
    user.locator(".canvas-board .svelte-flow__node").nth(7).wait_for()
    user.wait_for_timeout(1500)  # the canvas lays the boxes out and moves to them
    shot(
        user,
        "canvas_helper",
        "flowchart",
        "Canvas Helper draws a flowchart on a canvas that opens beside the chat.",
        illustrates=[
            "test_the_model_can_draw_and_read_the_skill",
            "test_the_mermaid_patterns_become_boxes_groups_and_messages",
        ],
    )


def test_its_prompts_are_in_the_message_box(user, shot):
    """By hand: as a user, type /canvas in the message box. The seven prompts are listed."""
    user.goto(f"{URL}/?models=canvas-helper")
    user.locator("#chat-input").click()
    user.keyboard.type("/canvas")
    user.get_by_text("Canvas: draw a flowchart").first.wait_for()
    shot(
        user,
        "canvas_helper",
        "prompts",
        "The prompts of the plugin, for every user, with any model that has the canvas tools.",
        illustrates=["test_the_prompts_are_there_for_everyone"],
    )
