# Adding or changing an example plugin

The examples in `examples/plugins/` are the protocol's showcase: each is a working plugin written to the plugin format, with tests, a README, screenshots from a real Open-WebUI, and a page on the docs site built from those (`tools/build_docs.py`). This is the whole process; a change to an existing example takes the steps its change touches.

They split into two groups: the ones written here, and the ones sourced from upstream (adapted or taken whole from another repository, credited in the plugin's README and in [NOTICE.md](../../NOTICE.md)). The examples index lists them separately. The Examples tables in `README.md` and `docs/README.md` list them together, with each one's version and origin.

## 1. Take the code, and credit it

An example may be adapted from someone else's function. Adapt it to the plugin format and keep what it does: the header moves to `plugin.yaml`, the code follows the [rules](../../skills/owpp/SKILL.md#the-rules-owpp-and-open-webui-hold-the-code-to), and its behaviour stays the same. Then **attribute** it in all six places:

- a comment at the top of `function.py`: the original's title, its authors, the copyright line, the source URL **pinned to a commit**, and the list of what changed;
- `plugin.yaml`: the original's `author`, `author_url`, `version` and `license`, and "Adapted from <title> by <author>." at the end of `description`;
- the README's first line, in bold: "Adapted from [<title>](<url>) by <author>", the licence, and what changed;
- `NOTICE.md`: what was adapted, from where, and the licence. MIT and BSD need their full text there with the copyright line. A repository with no licence file of its own falls under its parent project's (open-webui/functions: the Open WebUI License);
- the main `README.md`'s Licence line;
- the Examples tables in `README.md` and `docs/README.md`: a row with the plugin's version, and, under its name in the first cell, a link to the original with its author ([the tables](#the-examples-tables)).

Read the licence before taking code. With none at all, take only the idea and write the code here, and say so in the same six places.

Done when all six places name the author and the licence.

## 2. Test it

Follow [the `test-existing-plugin` skill](../../skills/test-existing-plugin/SKILL.md), steps 2 to 4 (the adapted code works, so its tests pin what it does): every valve and every branch has a test, each with a docstring that says what it checks and then **By hand**. The test names matter twice over: the screenshots link to them, and the [test catalogue](../testing/writing.md#describe-every-test) is built from the docstrings.

Done when `uv run owpp test --dir examples/plugins <id>` and `uv run owpp check --strict --dir examples/plugins <id>` pass, and `uv run ruff check .` and `uv run ruff format --check .` (what CI runs) pass over the adapted code too. The tests run on the real Open-WebUI ([the test harness](../testing/harness.md)). A package that the plugin imports and that Open-WebUI's slim image does not have goes in the repository's `dev` dependency group, at the version that the harness's error names.

## 3. Photograph it

Add `tools/screenshots/shots_<id>.py` ([adding one](../screenshots.md#adding-one)). Each test follows By hand steps in the browser, as the user or the admin, and calls `shot(...)` with `illustrates=[...]` naming the plugin tests it shows. Show the change: a before-and-after pair when the plugin changes something on screen (turn the function off for the before, and back on). Set up through the `api` fixture, and put back every valve and toggle you change.

The model is [aimock](../testing/live.md#the-model-aimock), answering from `tools/screenshots/aimock/models.json`. When the example needs a reply it does not give, add a fixture there, above the catch-all. A new model must also go in `tools/screenshots/gateway/` (`v1/models` and `model/info`): the LiteLLM sync gives it the read grant a user who is not an admin needs.

## 4. Check it live

When the plugin depends on something only the real Open-WebUI does (which model a request goes to, what reaches the model, a grant), add a test to `tools/live/test_live.py` ([the live suite](../testing/live.md#this-repositorys-live-suite)). Its tests can read what Open-WebUI sent the model from aimock's journal. When it is something only the chat page does (running a tool the model calls, a button under a reply, the Artifacts panel), drive the page with Playwright in `tools/live/test_in_the_browser.py` ([tests in the browser](../testing/live.md#tests-in-the-browser), with [owpp live's fixtures](../testing/live.md#the-fixtures)).

## 5. Run it

Nothing here needs Docker before you commit. The pull request runs the live suite ([the live suite](../testing/live.md#this-repositorys-live-suite)). CI on `develop` takes the screenshots, and a release commits them, with your `shots_<id>.py` ([taking them](../screenshots.md#taking-them)). Commit the script. Take the screenshots on the branch only when the change needs them for its review (`run.py -- -k <id>`).

To run the live suite here when a change needs it (for example, to find the cause of a failure the pull request reports), run `uv run --group screenshots python tools/screenshots/run.py --live -- -k <name>`. It starts Open-WebUI in Docker; `run.py --up` starts it and leaves it running, to try something by hand ([trying things out](../testing/live.md#trying-things-out)). When `docker ps` says "permission denied", the user running the agent is not in the `docker` group: hand the user the command to run in their own terminal (`sudo -u "$USER" -g docker env "PATH=$PATH" uv run ...`), and work from the output they paste back. Each failure prints Open-WebUI's response body; its `detail` says what went wrong.

Done when the pull request's live suite passes.

## 6. Document it

- The example's README: what it does, its valves, `## Test` from the By hand steps, `## Deploy`.
- `CHANGELOG.md` under Unreleased.
- Add the example to the Examples menu in `zensical.toml` (`{ "Title" = "examples/<id>.md" }`): its page is built either way, but only the menu leads to it.
- `uv run --group docs python tools/build_docs.py` builds the docs site with the new page and its screenshots; a broken link, or an example the menu leaves out, fails it. The button to the example's built function is added by the same build; nothing to write.
- The Examples tables in `README.md` and `docs/README.md`: see [the tables](#the-examples-tables).

### The examples tables

Both tables have one row for each example, and a row under it for its tool and for each skill. Write them by hand. Check them against `owpp version` each time you add an example, change one's version, or change where it comes from:

1. Run `uv run owpp version --dir examples/plugins`.
2. Make sure that each plugin, tool and skill in the output has a row, in the same order.
3. Make sure that each Version cell is the exact text that the command prints, such as `(no version)` or `(the upstream's)`.
4. Make sure that the two tables are the same, apart from the `../` in the links of `docs/README.md`.
5. For an example that someone else made, make sure that its first cell says "Adapted from [<title>](<url>) by <author>" under the name, and that the link matches `NOTICE.md` and the plugin's README. A `source:` plugin links to its pinned `ref` and `path`. A tool row or a skill row has only `tool <id>` or `skill <name>`: no credit.

Done when the docs build passes, and `uv run pytest -n auto` and `uv run owpp test --dir examples/plugins -- -n auto` pass.
