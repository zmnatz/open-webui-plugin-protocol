"""Tab Middle Close on the test harness: its script is an assets/ file, served through the
Shared Assets Protocol. Run with `owpp test tab_middle_close`."""

import pytest


@pytest.fixture
def started(owui, plugin):
    owui.startup()
    return plugin


def script(owui):
    return owui.client().get("/static/loader.js")


def test_the_script_is_published_into_the_shared_file(owui, started):
    """At startup, its script is published into /static/loader.js, in its own
    owui:tab_middle_close block, served as JavaScript.

    By hand: open <host>/static/loader.js. It has an owui:tab_middle_close:start block with an
    `auxclick` listener, and the network tab shows the file as application/javascript.
    """
    response = script(owui)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/javascript")
    assert "// owui:tab_middle_close:start" in response.text
    assert "window.__owuiTabMiddleClose" in response.text
    assert "'auxclick'" in response.text


def test_it_publishes_no_stylesheet(owui, started):
    """It has no assets/custom.css, so /static/custom.css carries no block of its own.

    By hand: open <host>/static/custom.css. There is no owui:tab_middle_close block.
    """
    assert "owui:tab_middle_close" not in owui.client().get("/static/custom.css").text


def test_disabling_the_function_withdraws_the_script(owui, started):
    """A disabled function returns an empty fragment, so its block leaves /static/loader.js.

    By hand: turn the function off in Admin Panel > Functions and reload /static/loader.js: the
    owui:tab_middle_close block is gone, and a middle click on a tab does nothing.
    """
    owui.disable("tab_middle_close")
    assert "owui:tab_middle_close" not in script(owui).text
