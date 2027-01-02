# Contributing

This page says what a change to this repository includes. Then the person who [reviews it](reviewing.md) can follow and repeat it.

## Before you start

1. Find or open an issue on [GitHub Issues](https://github.com/zmnatz/open-webui-plugin-protocol/issues) that says what you change and why.
2. Create your branch from the branch that [the table](#branches) gives. For most changes, that is `develop`.
3. Install [uv](https://docs.astral.sh/uv/).
4. Install Bun, Node (20 or newer) or Docker. The example tests that ask a model run [aimock](testing/harness.md#the-model-aimock) with the first one that is installed.
5. Run `uv sync`. It installs Python 3.12, the Python of the pinned Open-WebUI (`.python-version`). To run the tests on Python 3.13 as CI does, set `UV_PYTHON=3.13`.
6. To work on this site, also run `uv sync --group docs`.

The triage labels are `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human` and `wontfix`.

## What a change includes

| Part | Where | Why |
| --- | --- | --- |
| The code | `src/owpp/` (the CLI, bundler and deploy), `src/owpp/runtime/`, or a plugin in `examples/plugins/`. A deploy copies the runtime byte for byte, so never reformat it. | |
| Tests | `tests/` for owpp, `examples/plugins/<id>/tests/` for a plugin | They show that it works, and keep it working. |
| Unit tests with their own plugins | `tests/`: a small plugin that the test writes, or `sketch()` in `tests/conftest.py`. Only `tests/integration/` reads `examples/`. | A change to an example then changes no unit test of owpp. |
| A docstring on each plugin test | In the test: what it checks. In a live test, also the `By hand:` steps ([describe every test](testing/writing.md#describe-every-test)) | The [test catalogue](reference/test-catalogue.md) is built from the docstrings of the unit tests. |
| The guide | `docs/` | Change it when behaviour or a command changes. Write it in [Simplified Technical English](#writing-the-guide). |
| A blog post, for a new example plugin. For a changed one, an update of its post | `docs/blog/` ([writing a blog post](#writing-a-blog-post)) | It tells people that the example exists, and why they want it. |
| A changelog entry | For a change to [an existing example](#release-an-example), its own `CHANGELOG.md`. Otherwise the root `CHANGELOG.md`. Put it in the section of the next version (`## Unreleased` until the release) | It says in one sentence what users will notice. The details belong in the docs. |
| A review of the docs around it | The pages that the change touches, and the ones next to them | For an issue labelled `documentation`: apply the [home page rule](#writing-the-guide). Fix what no longer matches the code. |
| A commit message that says why | git, with a [conventional-commit prefix](#commit-messages) | A reviewer reads it with the diff. |

## Writing a blog post

The posts in `docs/blog/` are also posted on other sites. They do not follow [Writing the guide](#writing-the-guide): no Simplified Technical English and no home page rule.

### Style

- Write in a casual voice. Use contractions, "you" and short lines.
- Start with the problem that the reader knows.
- Explain each thing in the post. The reader does not have to follow a link to understand it.
- Use full URLs for all links, also for links to this site. A relative link fails on another site.
- Do not put pictures in the post. Put one picture for the post beside it, with the same name: `my-post.md` and `my-post.png`.

### A post about a plugin

Use this order:

1. A title that says what the reader gets. Do not add a date.
2. The problem.
3. How the plugin works.
4. What the reader gets.
5. What the plugin does not change.
6. The owpp feature that the plugin uses, as a standard of owpp. Do not present it as special to this plugin.
7. The valves, in a table with each default.
8. **Try it**: first without owpp (paste the bundled file under **Admin Panel > Functions**), then with owpp as an option.
9. **Links**: the repository, the documentation, the plugin's page, its source folder, Get started and the issues.

### Publish

1. Add the post to `docs/blog/index.md` and to the Blog section of `zensical.toml`.
2. Run `uv run --group docs python tools/build_docs.py`.
3. Run `uv run ruff format --check .`, which also checks the Python blocks in Markdown.

Caution: do not commit a bundled `.py` file in `docs/blog/`. The site publishes each file in that folder.

To share a plugin, write its bundle with [`owpp bundle`](commands/bundle.md). Do not share `function.py`: it does not run on its own.

## Writing the guide

Write the prose in `docs/`, except [blog posts](#writing-a-blog-post), in Simplified Technical English. Follow ASD-STE100's writing rules, but not its restricted dictionary: technical names stay as they are (`owpp`, `plugin.yaml`, valve, commands, flags and keys).

- Write one meaning in each sentence, in the active voice. Give one instruction in each sentence.
- Keep a sentence in a description to 25 words or fewer. Keep a sentence in a procedure to 20 words or fewer.
- Write a procedure as numbered steps. Put a caution or a warning before the step that it applies to.
- Use one term for one thing. Use the term in `GLOSSARY.md` where the repository defines one.
- Give each fact one **home page**: the page that explains it. Only the home page of a fact says what it does.
- Another page may name it and link to the home page. That page gives no summary.
- These texts must stand alone, so they may say a fact again:
    - `skills/`, which ships to agents without the site (a skill file may say a fact in full)
    - the descriptions in `action.yml`, and `--help` text
    - the README quickstart
    - the options-table row of each flag
    - `docs/upgrading.md` and `CHANGELOG.md`
- Leave code blocks, examples and command output unchanged, unless they are wrong.
- Check this site with `uv run --group docs python tools/build_docs.py`. A broken link fails the build.

## Step by step

1. Write the test first, with its docstring.
2. Run it, and see it fail: `uv run pytest -k <name>`, or `uv run owpp test --dir examples/plugins <id> -- -k <name>`.
3. Change the code until the test passes.
4. Run the tests that your change can break ([what to run before you push](#what-to-run-before-you-push)).
5. If you changed a plugin, deploy it to a test instance ([trying a change live](testing/try-a-change.md)).
6. On that instance, do the steps in its README's `## Test` list that your change touches.
7. Update the guide and the changelog.
8. Check this site: `uv run --group docs python tools/build_docs.py`. A broken link fails the build.
9. If you changed `src/owpp/sandbox.py`, run `uv run python tools/check_sandbox_parity.py <open-webui dev checkout>`. The script compares the tool sandbox check with Open-WebUI's own loader. It must print `0 difference(s)`.
10. Open a pull request into the branch that yours [starts from](#branches). Say what changed, why, and which live checks you did.
11. Fix each failure that the pull request's [live suite](testing/live.md#this-repositorys-live-suite) reports.

`.github/workflows/sandbox-parity.yml` runs the parity script every week on Open-WebUI's `dev` branch. The run fails when the script finds a difference.

## What to run before you push

A change does not need every test. `tools/affected_tests.py` compares your files with `develop`, and prints the commands for the tests that your change can break:

```sh
python3 tools/affected_tests.py origin/develop
```

CI uses the same script on each pull request and each push, with these rules:

| The change | owpp's tests | The examples' tests | The live suite |
| --- | --- | --- | --- |
| An example | Only `tests/integration/`, for that example | Only those of that example | Only the tests of that example, if it has some |
| Only the tests of an example | Only `tests/integration/`, for that example | Only those of that example | None |
| Only the `README.md` or `CHANGELOG.md` of an example | Only `tests/integration/`, for that example | None | None |
| The docs: `docs/`, `skills/`, `zensical.toml`, and the `.md` files at the root | Only those that read the docs, and the parts of `tests/integration/` that are not about one example | None | None |
| The screenshots script of an example, `tools/screenshots/shots_*.py` | Only the parts of `tests/integration/` that are not about one example | None | None |
| The live tests of one example: `tools/live/test_<id>.py`, `tools/screenshots/<id>.py` | Only the parts of `tests/integration/` that are not about one example | None | Only the tests of that example |
| All other tests or tools of owpp | All | None | None |
| All other parts of the live suite, or of what it runs on: `tools/live/`, `tools/screenshots/`, `src/owpp/live/` | All | None, or all for a file that the test harness also uses | All |
| The repository to copy, `examples/gitops/` | Only `tests/integration/` | None | None |
| A command that no example uses, such as `src/owpp/wizard.py` | All | None | None |
| What only `owpp check` uses, such as `src/owpp/lint.py` | All | None, but `owpp check` reads all examples | None |
| All other files, such as the harness, the runtime, the bundler or `uv.lock` | All | All | All |

When a change has files of more than one row, CI runs the tests of each row. For example, a change to an example and its blog post runs the tests of that example, and those that read the docs.

CI builds and checks the wheel (the `package` job) only when it runs all of owpp's tests, or for a change to `examples/gitops/`.

CI has one job for each example on each Python, such as `banjo (3.12)`.

The script does not print the command for the live suite, because the suite needs Docker. CI runs it.

If you add a file that only owpp's tests use, add it to the lists in the script. Until then, a change to it runs everything. If you add a test that reads the docs, add its file to `DOCS_TESTS` in the script.

1. While you work, run only the tests of the part that you change: `uv run pytest tests/test_<part>.py`.
2. Before you push, run the commands that the script prints. If it prints the tests of all examples, you can leave those to CI.
3. For a change to code, also run `uv run ruff check .` and `uv run ruff format --check .`.
4. For a change to the docs, also run `uv run --group docs python tools/build_docs.py`.
5. When a CI job fails, run only the test that failed: add `-k <name>` to the command.

## What the test files are for

Each file in `tests/` tests one part of owpp. If you add a file, add it to this table.

| File | What it tests |
| --- | --- |
| `test_cli.py` | The command line: `owpp check`, `owpp init`, and the other commands from start to end. |
| `test_create.py` | `owpp create`: the questions that it asks, and the plugin that it writes. |
| `test_import.py` | `owpp import`: a file, a function on an instance, or a folder in git becomes a plugin folder. |
| `test_imports.py` | The `from owpp.lib import` line that owpp writes into a plugin's file. |
| `test_migrate.py` | `owpp migrate`: an older `plugin.yaml` becomes one of the current protocol. |
| `test_set_key.py` | A change of one value in `plugin.yaml` keeps the comments and the layout. |
| `test_check.py` | `owpp check`: what it finds, and what makes it fail. |
| `test_lint.py` | The warnings of `owpp check` about valves and tools. |
| `test_sandbox.py` | Tools that load in Open-WebUI's tool sandbox, and tools that do not. |
| `test_open_webui_code.py` | The names of Open-WebUI that a plugin uses: what is missing or renamed. |
| `test_open_webui_index.py` | The index of the names in the pinned Open-WebUI, and the tables of renames. |
| `test_bundle.py` | The bundler: headers and ids, function folders, function types, and the keys of `plugin.yaml`. |
| `test_bundle_imports.py` | The code above a plugin's own in the bundle: `shared.py` and the built-in libraries. |
| `test_bundle_tools.py` | The tool and the skills in a bundle, and the stub of a tool for the sandbox. |
| `test_bundle_files.py` | The files in a bundle: `static/`, `templates/`, `assets/` and `config.yaml`. |
| `test_plugin_folders.py` | A plugin's code in the folders `shared/` and `events/`. |
| `test_build.py` | `owpp build`, and a deploy of what it built. |
| `test_embedding.py` | The runtime in a bundle: owpp writes it, finds it and reads it back. |
| `test_guide.py` | The guide at the top of each bundle is true for the code below it. |
| `test_layout.py` | The text layout of a bundle: owpp reads back what it wrote. |
| `test_libraries.py` | The library catalogue: what each library needs, and what turns it on. |
| `test_env.py` | The `${NAME:-default}` templates, which the plugin resolves when it loads. |
| `test_events.py` | The `@on(...)` event handlers. |
| `test_sources.py` | Files that a plugin takes from git, at a pinned commit. |
| `test_upstream.py` | A whole plugin that comes from git. |
| `test_pull.py` | `owpp pull`: the pin moves to the latest commit. |
| `test_origin.py` | The place that `owpp deploy` records for a plugin's folder. |
| `test_project_folder.py` | The `.owpp/` folder, which keeps what owpp takes from git. |
| `test_deploy.py` | `owpp deploy`: what it creates, updates and removes on an instance. |
| `test_openwebui.py` | The requests that owpp sends to Open-WebUI, over a real socket. |
| `test_compare.py` | The comparison of two copies of a function. |
| `test_versioning.py` | Versions, changelogs and the guard against a downgrade. |
| `test_runtime.py` | The runtime: a function installs, updates and removes its tools and skills. |
| `test_artifacts.py` | The artifacts that a function installs. |
| `test_models.py` | The prompts and the workspace models that a function installs. |
| `test_access.py` | Who can open a plugin's routes. |
| `test_routes_and_static.py` | The `routes` and `static` libraries on the real Open-WebUI. |
| `test_assets.py` | The files that plugins share through the Shared Assets Protocol. |
| `test_jobs.py` | The `jobs` library: claims, repeated jobs, work in the background and the scheduled sync. |
| `test_chat_data.py` | The `chat_data` library: values for a chat, also when several workers write. |
| `test_files.py` | The `files` library, which reads a file on the container's disk. |
| `test_pubsub.py` | The `pubsub` library, in one process and with Redis. |
| `test_tool_calls.py` | The `tool_calls` library, for tools with `sandbox: true`. |
| `test_small_libraries.py` | The libraries that need no Open-WebUI: `json_fetch`, `identity`, `managed`, `templates` and `config`. |
| `test_harness.py` | The test harness, and where its stand-ins must agree with the real Open-WebUI. |
| `test_plugin_source.py` | `plugin_source`, which imports a plugin's files in a test. |
| `test_plugintests.py` | `owpp test`: the folders, the notes and the environment of a run. |
| `test_owpp_live.py` | `owpp live` and its fixtures, without Docker. |
| `test_live_stack.py` | The Docker stacks of `owpp live` and of this repository's live suite. |
| `test_affected_tests.py` | `tools/affected_tests.py`, which chooses the tests for a change. |
| `test_open_webui_pin.py` | The pinned Open-WebUI, and the Python and the packages that come with it. |
| `test_sync_open_webui_fetch.py` | The script that moves the pin tries again when a server is busy. |
| `test_release.py` | The script that prepares a release. |
| `test_release_notes.py` | The notes of a release on GitHub, from `CHANGELOG.md`. |
| `test_example_release.py` | The release of one example. |
| `test_example_versions.py` | A release of owpp gives a new version to each example that it changes. |
| `test_built_pages.py` | The button on the page of each example, and the file that it offers. |
| `test_command_docs.py` | Each command and each flag has its place in the docs. |
| `test_contributing_docs.py` | This table names each test file. |
| `test_env_docs.py` | The docs name each environment variable that owpp reads. |
| `test_library_docs.py` | The docs name each built-in library. |
| `test_skill.py` | The skills in `skills/` are correct, and their sample specs work. |
| `test_troubleshooting_docs.py` | owpp still prints each message that the troubleshooting page quotes. |
| `integration/test_examples.py` | Each example bundles, imports, has no warnings and has its docs. |
| `integration/test_test_docstrings.py` | Each test of an example says what it checks. No unit test has `By hand:` steps. |
| `integration/test_example_changelogs.py` | Each example has a dated section in its changelog for its version. |
| `integration/test_gitops_example.py` | The repository to copy, `examples/gitops/`. |
| `integration/test_documented_commands.py` | The commands in the docs that install owpp use the supported Python. |

The other files help the tests:

- `conftest.py` has the fixtures and the helpers that more than one file uses.
- `real_open_webui.py` and `fake_open_webui.py` are the instances that owpp deploys to in a test.
- `pki.py` makes certificates for the tests of TLS.

## Commit messages

Start each commit message with a conventional-commit type. The issue's labels choose the type:

| Label | Type |
| --- | --- |
| `enhancement` | `feat` |
| `bug` | `fix` |
| `documentation` (alone) | `docs` |
| `refactor` | `refactor` |
| `test` | `test` |
| `chore` | `chore`, `ci` or `build` |
| `breaking` | `!` after the type, and a `BREAKING CHANGE:` footer |

If an issue has `documentation` and another type label, the change includes the [docs review](#what-a-change-includes). The other label still chooses the type: `enhancement` with `documentation` is `feat`.

## Branches

The repository follows [gitflow](https://nvie.com/posts/a-successful-git-branching-model/) ([why](adr/0001-gitflow.md)):

- `develop` is the next release, and the default branch.
- `main` is the latest release, and what the docs site shows. It moves only when a release or hotfix merges into it.

| Branch | Starts from | Merges into | How |
| --- | --- | --- | --- |
| a change: `feat/…`, `fix/…`, `docs/…`, named after its type | `develop` | `develop` | squash |
| a change that is part of a larger feature: its issue has the label `part-of:<branch>` | that branch | that branch | squash |
| `release/<version>` | `develop` | `main`, then `main` into `develop` | merge commit |
| `hotfix/<version>` | `main` | `main`, then `main` into `develop` | merge commit |

**Caution: never squash or rebase into `main`, or from `main` back into `develop`.** If you do, `develop` lacks commits that `main` has, and the next release conflicts. The repository's rules allow only merge commits into `main`.

## Releasing

Bump the package version, date the changelog, and bump an unreleased plugin only during a release.

You start a release from the Actions tab. After you merge its pull request, workflows do the rest. Shared workflows in [zmnatz/github-workflows](https://github.com/zmnatz/github-workflows) do the branches, the tag and the merge-back. This repository's `release.yml`, `tag.yml` and `merge-back.yml` call them with its own commands. Publishing on the tag belongs to this repository.

Those three workflows need a `RELEASE_TOKEN` Actions secret, and fail at once without it. It is a fine-grained token (or a GitHub App's) for this repository, with **Contents** and **Pull requests: read and write** ([the token](https://github.com/zmnatz/github-workflows#the-token)). GitHub starts no workflows for what a workflow's own token does. So with that token, the release pull request would get no checks, and the tag would release nothing. When the token expires, renew it and update the secret.

To make a release:

1. Update your checkout of Open-WebUI's `dev` branch. Run the parity script on it ([step 9](#step-by-step)). Correct each difference before you continue.
2. Run **Actions > release > Run workflow** with the version: `patch`, `minor`, `major`, or a number such as `0.5.0`.
3. Take the [screenshots](screenshots.md#taking-them) on the `release/<version>` branch. Push the changed PNGs and `screenshots.json` to it.
4. Push only fixes for this release to the `release/<version>` branch.
5. Wait until CI is green.

    **Caution: the merge publishes the release.** Only a person does this step.

6. A maintainer merges the pull request into `main` in GitHub, with a merge commit.

An agent stops when the pull request is open and green, and gives its link. It never merges a pull request that cuts a version, and never pushes a release tag. This rule also applies to [a hotfix](#a-hotfix) and to [an example](#release-an-example).

In step 2, `.github/workflows/release.yml` creates `release/<version>` from `develop`, prepares it with `tools/release.py`, and opens its pull request into `main`. The script sets `__version__` in `src/owpp/__init__.py`. It turns `## Unreleased` in `CHANGELOG.md` into `## <version> (<date>)`. It also moves the version pins in the README, the docs and the skills. Then it gives [a new version to each example whose build changed](#a-new-build-gets-a-new-version). To prepare a branch by hand instead, run `uv run python tools/release.py prepare <version>` on it.

CI's `release` job checks a `release/` or `hotfix/` pull request into `main` as publishing will. `v<__version__>` must not be a tag yet, and the changelog must have a dated section for it, with entries.

After the merge, these steps are automatic:

- **Tag.** `.github/workflows/tag.yml` tags the merge on `main` as `v<version>`, and does nothing else. If a push to `main` has a version that already has a tag, it tags nothing.
- **Release.** A `v*` tag starts everything a release does, whether `tag.yml` or a person pushed it. `.github/workflows/publish.yml` publishes the package to PyPI. It also creates the GitHub release, with the changelog section as its notes and the package attached. `.github/workflows/docs.yml` publishes [the docs site](#this-site).
- **Merge-back.** `.github/workflows/merge-back.yml` opens a pull request from `main` into `develop`, and merges it with a merge commit.

If the merge-back cannot merge (usually a conflict in `CHANGELOG.md`, when `develop` has new entries), the run fails. It leaves the pull request open, with the steps to resolve it on a branch cut from `main`. GitHub's **Resolve conflicts** works on that branch, but not on `main` itself. To try again, run **Actions > merge-back > Run workflow**.

### A new build gets a new version

A release of owpp gives a new version to each example whose bundle changed since its last release. All changes of an example ship with one new version. The bundle can also change when only owpp changed.

`tools/example_versions.py` does this. It builds each example two times:

- with the owpp release before this one, from the files of the example's last published version;
- with the owpp of the branch, from the files of the branch.

It compares the code of the two bundles as [`owpp check --since`](commands/check.md#a-change-needs-a-new-version) does:

- [The guide](bundling.md#the-guide-at-the-top) is not part of the comparison. Thus a new owpp version number alone changes no example.
- A new feature of owpp changes only the examples whose bundle contains it.
- An example that already has a new version keeps it.
- An example whose id was not in the last release counts as new, also after a rename. The script does not change its version or its changelog. Set both by hand.

The new version is a patch. The script writes the changelog of the example:

- If entries wait under `## Unreleased`, that heading becomes the new version and its date.
- If no entries wait, the script adds an entry that names the owpp version.

`tools/release.py` runs the script when it prepares the branch. On a `release/` or `hotfix/` branch, do these steps:

1. After each fix that you push to `src/owpp/` or to an example, run `uv run python tools/example_versions.py`. CI's `example-versions` job fails if a version is missing.
2. Read the new entry of each example. If the example's own files changed too, make sure that it says what changed.
3. If the changes of an example need [more than a patch](#release-an-example), correct the version in `plugin.yaml` and in the changelog.

After the merge-back, `example-release.yml` publishes each example that got a new version. It waits until PyPI has the new owpp.

### A hotfix

1. Run **Actions > release > Run workflow** with **kind** set to `hotfix` and the version set to `patch`.
2. Push the fix and its changelog entry to the `hotfix/<version>` branch.
3. Give [a new version to each example whose build changed](#a-new-build-gets-a-new-version).
4. Mark the pull request ready.
5. A maintainer merges it into `main` in GitHub, with a merge commit.

In step 1, the workflow creates the branch from `main`, adds an empty dated changelog section, and opens a draft pull request. The steps after the merge are those of a release.

### Release an example

An example plugin has its own version. Its changes wait in `develop`, and ship together:

| The change | How it ships |
| --- | --- |
| A fix or a feature in an existing example | With the next release of owpp, [which sets the version](#a-new-build-gets-a-new-version) |
| A change in `src/owpp/` that changes the bundle of an example | With the next release of owpp, [which sets the version](#a-new-build-gets-a-new-version) |
| A new example | With the next release of owpp, at `0.1.0` |
| Docs or tests of an example only | No release |

In the pull request that changes the plugin:

1. Do not change its `version`.
2. Add the entry under `## Unreleased` in the plugin's own `CHANGELOG.md`, not in the root one. If the heading is not there, add it above the last version.
3. If a user can lose a setting, say so in the entry.
4. Update the plugin's README, and its blog post if it has one.

The release chooses the new version from all changes that waited:

- **Patch** (`0.5.1` to `0.5.2`): a setting that did not work as its docs say now works.
- **Minor** (`0.5.1` to `0.6.0`): a new valve, key or behaviour, or a change that users must act on.

#### Release an example before owpp

If the changes of an example cannot wait for owpp, a maintainer can decide to release it alone. The example must work with the owpp that is on PyPI. Do this in a pull request of its own:

1. Set the new `version` in the plugin's `plugin.yaml`.
2. Change `## Unreleased` in the plugin's own `CHANGELOG.md` to `## <version> (<date>)`.
3. Read the notes as the release will show them: `python3 tools/example_release.py notes <id>`.
4. Make sure that only the examples to release are listed: `python3 tools/example_release.py changed origin/develop`.

    **Caution: the merge publishes the release.** Each example whose `version` changed gets one.

5. A maintainer merges the pull request into `develop` in GitHub.
6. Make sure that the **example-release** run is green, and that the release is on the repository's **Releases** page.

`.github/workflows/example-release.yml` tests the plugin with the owpp that is on PyPI. Then it makes the tag `examples/<id>/v<version>` and a GitHub release, with the changelog section and the built function. Let the workflow make the tag: a tag that starts with `v` publishes owpp.

If the run fails, it tags nothing:

- **The plugin's tests or check fail:** it needs owpp code that is not on PyPI. Release owpp, then run **Actions > example-release > Run workflow** with the plugin's id.
- **There is no dated section, or the tag exists:** correct the changelog or the version in a new pull request. If that does not change `version`, run the workflow by hand after the merge.

To use the release in another repository:

1. Set `tag: examples/<id>/v<version>` in the plugin's [`source:`](plugin-format.md#what-owpp-pull-follows).
2. Run [`owpp pull <id>`](commands/pull.md).
3. Deploy.

The docs site shows the change after the next release of owpp.

## This site

[Zensical](https://zensical.org/) builds the site, as `zensical.toml` configures it. The pages are the Markdown files in `docs/`, except `docs/agents/`.

1. Build the site with `uv run --group docs python tools/build_docs.py`. To preview it, add `serve`.
2. If you edit `docs/` during a preview, stop `serve` and run it again, because it assembles the pages once.

Do not run `zensical` directly. The script puts `docs/` and the generated pages into `build/docs/`, and Zensical builds that folder. Nothing generated is checked in, so none of it can go stale. The script adds these:

- the root `CHANGELOG.md`, `SECURITY.md`, `LICENSE` and `NOTICE.md`, and each example plugin's `README.md`;
- the examples overview, from each `plugin.yaml`;
- each example's built function, as a `.py` file to import by URL, which a button at the top of its page shows in a popup (`docs/assets/built-function.js`);
- the screenshot pages and galleries, from `docs/screenshots/screenshots.json`;
- the test catalogue, from the test docstrings;
- the library table in [libraries](libraries.md), from the library catalogue;
- `llms.txt` and `llms-full.txt`, for language models.

The script rewrites links written for GitHub (`../SECURITY.md`, a plugin's `config.yaml`) to the page that carries the file, or to the file on GitHub. The build fails on a link to a file or heading that does not exist. It also fails if the menu in `zensical.toml` lacks an example.

`.github/workflows/docs.yml` builds the site on every pull request. It publishes the site to GitHub Pages from each `v*` tag, so the site matches the latest release. To publish it again, run **Actions > docs > Run workflow** on the latest tag.

The docs of the next release are at [`/develop/`](https://zmnatz.github.io/open-webui-plugin-protocol/develop/). `.github/workflows/preview.yml` builds them from `develop` after each push to it, and after each release. Only this page links to them, and search engines are asked to leave them out. But they are public.

The published site also gets Google Analytics, from [the shared `google-analytics` action](https://github.com/zmnatz/github-workflows#google-analytics). The action takes the `G-` measurement ID from the `GA_ID` Actions secret, and publishing fails without it.

Set up GitHub Pages once per repository:

1. Set **Settings > Pages > Source** to **GitHub Actions**.
2. In **Settings > Environments**, make the `github-pages` environment allow `v*` tags and the branch `develop`.
