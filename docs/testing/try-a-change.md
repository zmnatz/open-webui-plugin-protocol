# Trying a change live

This page gives the shortest way from an edit to the changed plugin on a running Open-WebUI. [`owpp deploy`](../commands/deploy.md) sends the plugin from your working folder. You need no commit, no CI run, no release and no new pin.

## Which instance

**Caution: do not use production, the instance that people use.** The change is not reviewed, and it runs inside Open-WebUI with admin rights.

| Instance | Use it when |
| --- | --- |
| A throwaway one: [`owpp live --up`](live.md#trying-things-out) | You can test the change with a scripted model. Use this one if you are not sure. |
| Your own test instance | The change needs a real model, your sign-in provider or your data. |

## The loop

**Caution: the deploy goes to the instance in `OPEN_WEBUI_URL`.** The report does not name the instance. If your shell has the variables of production, replace them first.

1. Start the throwaway instance, or choose your test instance.
2. Set `OPEN_WEBUI_URL` and the variables to [sign in](../commands/deploy.md#signing-in). `owpp live --up` prints both for the throwaway instance.
    If your usual deploy sets an [ownership marker](../commands/deploy.md#the-ownership-marker), set the same one in `OWPP_MANAGED_BY`.
3. Run `echo $OPEN_WEBUI_URL`, and make sure that it is the correct instance.
4. Edit the plugin. Do not give it a new version yet.
5. Run `owpp check <id>`. Correct each `FAIL`.
6. Run `owpp deploy --only <id> --dry-run`. Make sure that the report shows only the change that you want.
7. Run `owpp deploy --only <id>`.
8. Reload the page in the browser, and test the change.
9. Do steps 4 to 8 again until the change is correct.
10. [Go back to the released version](#go-back-to-the-released-version).
11. Run the plugin's tests.
12. If your repository gives each change a new version, [do that now](../commands/version.md).
13. Open the pull request.

```sh
owpp check my_plugin
owpp deploy --only my_plugin --dry-run   # then without --dry-run
```

The report shows `code changed, still 1.2.0`, because the version is the same. This is correct during the loop. With a new version, the way back needs `--force`.

If the function was disabled on the instance, enable it: [a deploy never does](../commands/deploy.md#what-a-deploy-does).

For the examples in this repository, write `uv run owpp` and add `--dir examples/plugins` to each command.

## Go back to the released version

For the throwaway instance, run `owpp live --down`. You need no other step.

For your own test instance, deploy the released code from a second checkout. Your working folder does not change. Replace these parts of the commands:

- `<release>` is the tag or the branch of the released code, for example `origin/main`.
- `<version>` is the owpp version that deploys the release.
- `plugins` is your plugins folder. For the examples in this repository, it is `examples/plugins`.

1. Run `git worktree add --detach ../released <release>`.
2. Run `uvx owpp@<version> deploy --dir ../released/plugins --only <id> --dry-run`.
3. Read the report. If it says `OLDER than the live version`, make sure that the older version is the release.

    **Caution:** `--force` replaces newer code with older code. Use it here only with `--only <id>`.

4. Run the command of step 2 without `--dry-run`. Add `--force` only if step 3 showed an older version.
5. Run the command of step 2 again. It must report `unchanged`.
6. Run `git worktree remove ../released`.

If the plugin has no release, delete its function in **Admin Panel > Functions** instead.

The way back restores the code, and the valves that the manifest declares. It does not restore other valves that you changed, or data that the plugin wrote.

## An instance whose plugins are pinned elsewhere

A different repository can deploy the plugins of an instance, with each plugin [pinned to a commit](../plugin-format.md#a-whole-plugin-from-git). That repository is the **pinning repository** here. The loop works on such an instance too, and the pin does not change.

**Caution: such an instance is often production.** If people use it, use a throwaway instance.

### Before the loop

1. Set [`OWPP_MANAGED_BY`](../environment-variables.md#owpp_managed_by) to the marker of the pinning repository. Its next full deploy then deletes a plugin that it does not pin.
2. Look in the plugin's folder in the pinning repository. If it has only `protocol:` and `source:`, start the loop.
3. If it has more, copy the plugin from your checkout to an empty folder outside the two repositories.
4. Put the local settings, `config.yaml` and `models/` files of the pinning repository in the copy.
5. Do the loop on the copy, with `--dir <the empty folder>`. Then move your edits to your checkout.

Without steps 3 to 5, the deploy uses the settings of your checkout, and can overwrite the valves of the instance.

### During the loop

- A deploy from the pinning repository ends your test, because it puts the pinned code back. This also occurs when a different person merges a change there.
- Do not give the plugin a new version. If the instance has a newer version than the pin, that repository's deploy [stops](../commands/deploy.md#deploying-an-older-version), for all its plugins.

### After the loop

Do one of these in the pinning repository, on the branch that it deploys:

- Run its deploy workflow again.
- Run `owpp deploy --only <id> --dry-run` with its marker and its owpp version. Then run it without `--dry-run`. If the instance has a newer version, add `--force`.

If that repository does not pin the plugin, delete the function in **Admin Panel > Functions**.

To keep the change on the instance, release it. Then move the pin with [`owpp pull`](../commands/pull.md).

## What is still slow or missing

For one of this repository's examples, a check and a deploy take approximately three seconds together. These limits remain:

- **`--only` bundles every plugin in the folder.** It deploys only one, but an error in a different plugin stops it. The first run also fetches the git sources of all the plugins. To prevent this, deploy a copy of the plugin from a folder of its own.
- **There is no watch mode.** Run the deploy after each edit.
- **There is no command for the way back.** You need the second checkout.
- **The report does not name the instance.** Look at `OPEN_WEBUI_URL` yourself.
- **The first start of the throwaway instance is slow**, because Docker downloads the images. Do not stop it between edits.
