## Agent skills

### Issue tracker

Issues are tracked in GitHub Issues (zmnatz/open-webui-plugin-protocol), using the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default triage labels: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

## Working an issue

- **Example plugins:** adding or changing one in `examples/plugins/` (adapting someone else's function, its tests, screenshots, the live suite, its docs) follows `docs/agents/examples.md`.
- **The Examples tables** in `README.md` and `docs/README.md` list each example's version and origin. After you add or change an example, or its version or origin, check both against `uv run owpp version --dir examples/plugins` ([the tables](docs/agents/examples.md#the-examples-tables)).
- **`documentation` label:** review the docs the change touches, and the pages around them, for redundancy (a page other than a fact's home page says what it does: apply the home page rule in [Writing docs](#writing-docs)) and stale information (anything that no longer matches the code). Do it without being asked. Write the changed prose in the style below.
- **owpp's unit tests never read `examples/`.** They write a small plugin, or use `sketch()` in `tests/conftest.py`. Checks over every example go in `tests/integration/` ([what a change includes](docs/contributing.md#what-a-change-includes)).
- **Branches:** start from `develop` and open the pull request into `develop`, not `main`. Releases and hotfixes follow `docs/contributing.md#branches`.
- **Commit messages** start with a conventional-commit type chosen from the issue's labels. The mapping is in `docs/agents/triage-labels.md`.

## Writing docs

Write new or changed prose in `docs/` in Simplified Technical English (ASD-STE100's writing rules, not its restricted dictionary):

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
