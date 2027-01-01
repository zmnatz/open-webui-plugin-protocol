# Reviewing a change

This page tells you how to check a pull request or a release before it reaches an Open-WebUI instance. Everything a plugin does runs inside Open-WebUI with admin rights. So a change is not done until a person has read it and seen it work.

## 1. Know what changed and why

| Look at | It tells you |
| --- | --- |
| The pull request's description and commits | What the author meant to do. Each commit message says why. |
| The [changelog](project/changelog.md) section of the next version | What users will notice ([what a change includes](contributing.md#what-a-change-includes)). |

If users will notice a change of behaviour and it has no changelog entry, ask for one in a review comment.

## 2. Let CI run

The pull request's checks run `.github/workflows/ci.yml`, `docs.yml` and `live.yml`:

| Check | What it proves |
| --- | --- |
| `ruff check`, `ruff format --check` | The code passes lint and formatting. |
| `pytest` | owpp itself works: bundler, runtime, libraries, deploy, CLI. |
| `owpp test --dir examples/plugins` | Each example plugin passes its own tests on the test harness ([testing](testing.md)). |
| `owpp check --strict --dir examples/plugins` | Every example bundles and compiles with its pinned upstream sources, with no undefined names and no warnings. |
| `uv build`, then the wheel runs `owpp check` | The package for PyPI carries the runtime and the files of `owpp live`, and works. The plugins of [`examples/gitops/`](install-plugins.md) bundle with their pinned upstream sources. |
| `tools/example_versions.py --check`, on a release or a hotfix | Each example whose build changed has [a new version](contributing.md#a-new-build-gets-a-new-version). |
| `tools/build_docs.py` | This site builds. No link or heading that it points to is missing, and the menu lists every example. |
| `tools/screenshots/run.py --live` | The [live suite](testing/live.md#this-repositorys-live-suite) passes on a real Open-WebUI. |

`ci.yml` runs the tests and `owpp check` on Python 3.12, the Python of the pinned Open-WebUI, and on Python 3.13. It runs only [the tests that the change can break](contributing.md#what-to-run-before-you-push). So a skipped `test`, `examples`, `checks` or `package` job is not an error.

## 3. Run it yourself

Run these commands:

```sh
uv sync
uv run ruff check . && uv run ruff format --check .
uv run pytest -n auto
uv run owpp test --dir examples/plugins -- -n auto
uv run owpp check --strict --dir examples/plugins
uv run --group docs python tools/build_docs.py serve   # preview this site
```

To run the live suite too, see [this repository's live suite](testing/live.md#this-repositorys-live-suite).

## 4. See it work on a live Open-WebUI

The unit tests run on the test harness, which fakes some parts of Open-WebUI ([what the harness fakes](testing/harness.md#what-the-harness-fakes)). So for a change to a plugin, do these steps.

**Caution: use a test instance, never production** ([which instance](testing/try-a-change.md#which-instance)).

1. Deploy the plugin from the branch of the change ([the loop](testing/try-a-change.md#the-loop)).
2. Open the [test catalogue](reference/test-catalogue.md) at that plugin.
3. Do the **By hand** steps of the tests that the change touches. Before a release, do all of them.
4. Do the steps in the `## Test` list of the plugin's README.
5. Disable the function.
6. Make sure that its tools and skills are gone, and that its routes and static files answer 404.
7. If you used your own test instance, [go back to the released version](testing/try-a-change.md#go-back-to-the-released-version). Then enable the function.

## 5. Check what you are trusting

- **Remote code is pinned** by full commit SHA in `plugin.yaml` (`source:`). A changed SHA means new upstream code. Read the upstream diff between the two commits.
- **The deploy deletes only its own functions**: those that carry its `managed_by` marker. It does update, and mark, any function whose id matches a plugin ([adopting](adopting.md)). A change to this logic needs a test that shows that hand-made objects are left alone.
- **Routes say who may use them.** A mount serves people who are not signed in only with `access="public"` or `static: {access: public}` ([routes](libraries.md#routes)). `owpp check` lists each one as a `note`.
- **A `guard=` mount replaces the sign-in check.** `owpp check` does not list it, so search the code for it, and read [what it must verify](libraries.md#the-one-exception-guard).
- Check everything else in [security](project/security.md).

### Read the guide of a bundle

Each bundle starts with [a guide](bundling.md#the-guide-at-the-top) to its code. Use it when you review a function or a tool as one file.

**Caution: the guide is not a proof.** A person can edit the guide of a stored function. Code can also hide what it does from a search.

1. Write the bundle to a file: `uv run owpp bundle <id> new.py --dir <plugins folder>`.
2. Copy the code of the function from Open-WebUI into `live.py`.
3. If the versions must be the same, compare the two files. Only [the lines that Open-WebUI rewrites](commands/deploy.md#what-a-deploy-does) can differ.
4. Read the guide in `new.py`.
5. Read each part that the guide marks `PLUGIN`. Search for the text below its name to go to it.
6. Make sure that you agree with each line of **What it adds to Open-WebUI**.
7. Go to each place in the table of **How to check it**. Make sure that the plugin needs what the code does there.

To review a new version, write the bundles of the two versions to files. Compare their tables first: a new text or a new place shows where to look.

## 6. Approve

Approve when all of these are true:

- CI is green.
- The live checks for the change pass.
- The changelog is up to date.

A change merges into `develop`. A release goes from `develop` to `main` on a release branch ([releasing](contributing.md#releasing)).
