# Adding or changing an example plugin

The examples in `examples/plugins/` are the protocol's showcase: each is a working plugin written to the plugin format, with tests, a README, screenshots from a real Open-WebUI, and a page on the docs site built from those (`tools/build_docs.py`). This is the whole process; a change to an existing example takes the steps its change touches.

They split into two groups: the ones written here, and the ones sourced from upstream (adapted or taken whole from another repository, credited in the plugin's README and in [NOTICE.md](../../NOTICE.md)). The examples index and the README list them separately.

## Legacy examples

An example that owpp no longer keeps current lives in `examples/legacy/`, not in `examples/plugins/`. No CI job tests, lints, checks or deploys it. Do not change it, except to move or rename it: do not update it for a new Open-WebUI, owpp or upstream version, and do not run or fix its tests. Its README says why it is legacy. The docs site lists it under Legacy.

To make an example legacy:

1. Move its folder with `git mv`.
2. Say at the top of its README why it is legacy, and what to use in its place.
3. Skip its tests: the hook in `tests/conftest.py`, the `LEGACY` marker in `tools/live/`, and `pytestmark` in its `shots_<id>.py`. Copy them from `excalidraw`.
4. Fix the links to it, and move it to Legacy in the Examples menu of `zensical.toml`.
5. Run `uv run --group docs python tools/build_docs.py`.

## 1. Take the code, and credit it

An example may be adapted from someone else's function. Adapt it to the plugin format and keep what it does: the header moves to `plugin.yaml`, the code follows the [rules](../../skills/owpp/SKILL.md#the-rules-owpp-and-open-webui-hold-the-code-to), and its behaviour stays the same. Then **attribute** it in all five places:

- a comment at the top of `function.py`: the original's title, its authors, the copyright line, the source URL **pinned to a commit**, and the list of what changed;
- `plugin.yaml`: the original's `author`, `author_url`, `version` and `license`, and "Adapted from <title> by <author>." at the end of `description`;
- the README's first line, in bold: "Adapted from [<title>](<url>) by <author>", the licence, and what changed;
- `NOTICE.md`: what was adapted, from where, and the licence. MIT and BSD need their full text there with the copyright line. A repository with no licence file of its own falls under its parent project's (open-webui/functions: the Open WebUI License);
- the main `README.md`'s Licence line, and its Examples list.

Read the licence before taking code. With none at all, take only the idea and write the code here, and say so in the same five places. A new example written here starts at `0.1.0` and keeps that version until a release ships it.

Done when all five places name the author and the licence.

## 2. Test it

Follow [the `test-existing-plugin` skill](../../skills/test-existing-plugin/SKILL.md), steps 2 to 4 (the adapted code works, so its tests pin what it does): every valve and every branch has a test, each with a docstring that says what it checks. The test names matter twice over: the screenshots link to them, and the [test catalogue](../testing/writing.md#describe-every-test) is built from the docstrings.

Done when `uv run owpp test --dir examples/plugins <id>` and `uv run owpp check --strict --dir examples/plugins <id>` pass, and `uv run ruff check .` and `uv run ruff format --check .` (what CI runs) pass over the adapted code too. The tests run on the real Open-WebUI ([the test harness](../testing/harness.md)). A package that the plugin imports and that Open-WebUI's slim image does not have goes in the repository's `dev` dependency group, at the version that the harness's error names.

## 3. Photograph it

Add `tools/screenshots/shots_<id>.py` ([adding one](../screenshots.md#adding-one)). Each test follows steps of the README's `## Test` list in the browser, as the user or the admin. It calls `shot(...)`, and `illustrates=[...]` names the plugin tests that the picture shows. Show the change: a before-and-after pair when the plugin changes something on screen (turn the function off for the before, and back on). Set up through the `api` fixture, and put back every valve and toggle you change.

The model is [aimock](../testing/live.md#the-model-aimock), answering from `tools/screenshots/aimock/models.json`. When the example needs a reply it does not give, add a fixture there, above the catch-all. A new model must also go in `tools/screenshots/gateway/` (`v1/models` and `model/info`): the LiteLLM sync gives it the read grant a user who is not an admin needs.

## 4. Check it live

When the plugin depends on something only the real Open-WebUI does (which model a request goes to, what reaches the model, a grant), add a test to `tools/live/test_live.py` ([the live suite](../testing/live.md#this-repositorys-live-suite)). Its tests can read what Open-WebUI sent the model from aimock's journal. When it is something only the chat page does (running a tool the model calls, a button under a reply, the Preview panel), drive the page with Playwright in `tools/live/test_in_the_browser.py` ([tests in the browser](../testing/live.md#tests-in-the-browser), with [owpp live's fixtures](../testing/live.md#the-fixtures)).

## 5. Run it

Nothing here needs Docker before you commit. The pull request runs the live suite ([the live suite](../testing/live.md#this-repositorys-live-suite)). CI on `develop` takes the screenshots, and a release commits them, with your `shots_<id>.py` ([taking them](../screenshots.md#taking-them)). Commit the script. Take the screenshots on the branch only when the change needs them for its review (`run.py -- -k <id>`).

To run the live suite here when a change needs it (for example, to find the cause of a failure the pull request reports), run `uv run --group screenshots python tools/screenshots/run.py --live -- -k <name>`. It starts Open-WebUI in Docker; `run.py --up` starts it and leaves it running, to try something by hand ([trying things out](../testing/live.md#trying-things-out)). When `docker ps` says "permission denied", the user running the agent is not in the `docker` group: hand the user the command to run in their own terminal (`sudo -u "$USER" -g docker env "PATH=$PATH" uv run ...`), and work from the output they paste back. Each failure prints Open-WebUI's response body; its `detail` says what went wrong.

Done when the pull request's live suite passes.

## 6. Document it

- The example's README: what it does, its valves, `## Test` with the steps to do on a live Open-WebUI, `## Deploy`.
- `CHANGELOG.md` under Unreleased. A change to an existing example has its entry in the example's own `CHANGELOG.md` instead, under `## Unreleased`.
- Add the example to the Examples menu in `zensical.toml` (`{ "Title" = "examples/<id>.md" }`): its page is built either way, but only the menu leads to it.
- **A new example has a blog post**, in the same pull request: `docs/blog/<name>.md` and its picture ([writing a blog post](../contributing.md#writing-a-blog-post)). Add it to `docs/blog/index.md` and to the Blog section of `zensical.toml`. A change to an existing example updates its post, if it has one: what the post says must still be true, the valves table must list each valve with its default, and a new feature that readers want gets a line.
- `uv run --group docs python tools/build_docs.py` builds the docs site with the new page and its screenshots; a broken link, or an example the menu leaves out, fails it. The button to the example's built function is added by the same build; nothing to write.

Done when a new example has its blog post, the post of a changed example matches the plugin, the docs build passes, and [what to run before you push](../contributing.md#what-to-run-before-you-push) passes.

## 7. Release it

A change to an existing example waits for the next release of owpp. Do not change its `version` ([how each change ships](../contributing.md#release-an-example)).

Only when the user asks to release the example before that, follow [release it before owpp](../contributing.md#release-an-example-before-owpp) in a pull request of its own. Merging that pull request publishes the release, so say so in its description, with the tag it will make.

Then it is done when `python3 tools/example_release.py changed origin/develop` lists exactly the examples you mean to release, and `python3 tools/example_release.py notes <id>` prints the notes you want published for each one.
