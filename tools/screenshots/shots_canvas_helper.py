"""Canvas Helper on a real Open-WebUI: a model draws on a canvas, and the prompts."""

from __future__ import annotations

from conftest import URL, send

ASK = "Draw a flowchart of a customer returning an order"


def test_it_draws_on_a_canvas_beside_the_chat(user, shot):
    """By hand: as a user, ask for a flowchart in a new chat. A canvas with the flowchart
    opens beside the chat."""
    user.goto(f"{URL}/?models=screenshot-model")
    send(user, ASK)
    user.get_by_text("What should I change?").wait_for()
    user.locator(".canvas-board .svelte-flow__node").nth(7).wait_for()
    user.wait_for_timeout(1500)  # the canvas lays the boxes out and moves to them
    shot(
        user,
        "canvas_helper",
        "flowchart",
        "A model draws a flowchart on a canvas that opens beside the chat.",
        illustrates=[
            "test_any_model_can_draw_and_read_the_skill",
            "test_the_mermaid_patterns_become_boxes_groups_and_messages",
        ],
    )


def test_its_prompts_are_in_the_message_box(user, shot):
    """By hand: as a user, type /canvas in the message box. The seven prompts are listed."""
    user.goto(f"{URL}/?models=screenshot-model")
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
