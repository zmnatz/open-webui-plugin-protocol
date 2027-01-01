## Agent skills

### Issue tracker

Issues are tracked in GitHub Issues (zmnatz/open-webui-plugin-protocol), using the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default triage labels: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

## Working an issue

- **Example plugins:** adding or changing one in `examples/plugins/` (adapting someone else's function, its tests, screenshots, the live suite, its docs) follows `docs/agents/examples.md`.
- **`documentation` label:** review the docs the change touches, and the pages around them, for redundancy (a page other than a fact's home page says what it does: apply the home page rule in [Writing docs](#writing-docs)) and stale information (anything that no longer matches the code). Do it without being asked. Write the changed prose in the style below.
- **Legacy examples need no updates:** leave `examples/legacy/` (`excalidraw`, `theme_designer_pro`, `theme_gallery`) as it is when you change owpp, move to a new Open-WebUI or update the examples. Do not test, lint or fix them ([legacy examples](docs/agents/examples.md#legacy-examples)).
- **Changing what Banjo does** (`examples/plugins/banjo/`): update its skill `skills/banjo-help/` in the same change. It tells users how Banjo behaves, so a capability, limit, default or message that changes must change there too. The plugin's tests catch a new method, valve, column, prompt or file that it does not name. They do not catch a changed behaviour: read the page for the subject again.
- **Trying a plugin change live:** do not wait for CI, a release or a new pin. Follow `docs/testing/try-a-change.md`: `uv run owpp deploy --dir examples/plugins --only <id> --dry-run`, then without `--dry-run`. Use a throwaway instance (`uv run python tools/screenshots/run.py --up`; if a stack already runs, it can be another session's, so ask before you use it). Deploy to any other instance only when the user names it, and never to production. Check `OPEN_WEBUI_URL` first: the shell can hold a real instance's. Go back to the released version when you finish.
- **owpp's unit tests never read `examples/`.** They write a small plugin, or use `sketch()` in `tests/conftest.py`. Checks over every example go in `tests/integration/` ([what a change includes](docs/contributing.md#what-a-change-includes)).
- **Tests:** while you work, and before you push, run only the tests that your change can break: `python3 tools/affected_tests.py origin/develop` prints the commands. CI chooses its tests in the same way ([what to run before you push](docs/contributing.md#what-to-run-before-you-push)).
- **Branches:** start from `develop` and open the pull request into `develop`, not `main`. For an issue with a label `part-of:<branch>`, use that branch in place of `develop`. Releases and hotfixes follow `docs/contributing.md#branches`.
- **Changing an example:** fixes and features of an existing example wait, and ship together in the next release of owpp. Do not change its `version`. Put the entry under `## Unreleased` in the example's own `CHANGELOG.md` (`docs/contributing.md#release-an-example`). Release an example before that only when the user asks for it.
- **Versioning:** a version goes up only during a release, one time for all changes in it (`docs/contributing.md#releasing`). On feature and fix branches, leave `src/owpp/__init__.py`, `CHANGELOG.md`'s `## Unreleased` heading, and each plugin's `version:` alone (a new example starts at `0.1.0` and stays `0.1.0` until a release ships it).
- **Merging a release is a person's step, in GitHub.** For any pull request that cuts a version (`release/*`, `hotfix/*`, or an example's `version` bump), stop when it is open and green, and give its link. Never merge it or turn on auto-merge, and never push a release tag. "Release it" means prepare that pull request (`docs/contributing.md#releasing`).
- **Commit messages** start with a conventional-commit type chosen from the issue's labels. The mapping is in `docs/agents/triage-labels.md`.

## Writing docs

Blog posts in `docs/blog/` have their own rules: `docs/contributing.md#writing-a-blog-post`.

Write new or changed prose in the rest of `docs/` in Simplified Technical English (ASD-STE100's writing rules, not its restricted dictionary):

- One meaning and one instruction in each sentence, in the active voice.
- At most 25 words in a description, and 20 in a procedure.
- Numbered steps, with a caution or warning before the step it applies to.
- One term for one meaning. Keep `GLOSSARY.md` terms and technical names (`owpp`, `plugin.yaml`, valve, commands, flags, keys) as they are.
- Give each fact one **home page**: the page that explains it. Only the home page of a fact says what it does.
- Another page may name it and link to the home page. That page gives no summary.
- These texts must stand alone, so they may say a fact again:
    - `skills/`, which ships to agents without the site (a skill file may say a fact in full)
    - the descriptions in `action.yml`, and `--help` text
    - the README quickstart
    - the options-table row of each flag
    - `docs/upgrading.md` and `CHANGELOG.md`

The full rules are in `docs/contributing.md#writing-the-guide`.
