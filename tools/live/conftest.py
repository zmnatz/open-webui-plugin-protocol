"""The live suite (test_*.py here): `tools/screenshots/run.py --live` runs it with `owpp live`,
which starts Open-WebUI with aimock, deploys examples/plugins and runs these with pytest; the
repository's own test run never collects them.

The fixtures are owpp live's (docs/testing/live.md#the-fixtures): `api` and `user_api` for
Open-WebUI's API, `aimock` for what it sent the model, and the Playwright pages `admin`, `user`
and `signed_out`, with `send(page, text)` from owpp.live to chat.

A test of an example says so: `@pytest.mark.example("vision_router")`. With `--examples "a b"`, only
the tests of those examples run. CI passes the ones that a change touches (tools/affected_tests.py).
A test without the marker is about owpp itself, and runs only when all of them do."""


def pytest_addoption(parser):
    parser.addoption("--examples", help="run only the tests of these examples (ids, with spaces)")


def pytest_configure(config):
    config.addinivalue_line("markers", "example(id): the example plugin that this test is about")


def pytest_collection_modifyitems(config, items):
    if config.getoption("--examples") is None:
        return
    wanted = set(config.getoption("--examples").split())
    of = {item: {mark.args[0] for mark in item.iter_markers("example")} for item in items}
    config.hook.pytest_deselected(items=[item for item in items if not of[item] & wanted])
    items[:] = [item for item in items if of[item] & wanted]
