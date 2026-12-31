# Installing other people's plugins

You do not have to write a plugin to use owpp. This page sets up a git repository that lists the plugins you want. After each change to the list, a sync puts the plugins on your Open-WebUI. You write no Python.

[`examples/gitops/`](../examples/gitops) is such a repository, ready to copy. It works with plugins that use owpp, and with plugins that do not.

```
my-plugins/
  plugins/
    better_banners/plugin.yaml      one function, from a repository that does not use owpp
    theme_designer_pro/plugin.yaml  a function, its tool and its skill, from such a repository
    canvas_helper/plugin.yaml       an owpp plugin: a skill and prompts, with no code
    tab_middle_close/plugin.yaml    an owpp plugin that adds a script to Open-WebUI's page
    stale_data/plugin.yaml          an owpp plugin, with one setting changed
  .github/workflows/
    deploy-plugins.yml              puts the plugins on Open-WebUI after each change
    pull-plugins.yml                opens a pull request when a plugin has a new version
  compose.yaml                      in place of deploy-plugins.yml, for a private network
  .gitignore
```

Each `plugin.yaml` names a repository and one commit of it. The code stays in the repository of its author. This is a complete one:

```yaml
protocol: "0.10"
source:
  git: https://github.com/Classic298/open-webui-plugins.git
  ref: 4df045417143484baae0827d10a838e8da0b29f2
  branch: main
  path: better-banners
function:
  file: event.py
```

## What you need

- [uv and git](install.md#requirements) on your computer.
- A repository on GitHub. It can be private.
- An API key of an Open-WebUI admin ([signing in](commands/deploy.md#signing-in)).

## 1. Copy the example

1. Make an empty folder.
2. Copy the files of the example into it.
3. Make it a git repository.

```sh
mkdir my-plugins && cd my-plugins
curl -sL https://github.com/zmnatz/open-webui-plugin-protocol/archive/refs/heads/main.tar.gz |
  tar -xz --strip-components=3 open-webui-plugin-protocol-main/examples/gitops
git init -b main
```

## 2. Choose your plugins

**Caution: read the code of a plugin before you add it.** It runs inside Open-WebUI with admin rights ([what you trust](../SECURITY.md)).

1. Delete the folder of each example plugin that you do not want.
2. Find the plugin that you want on GitHub, and open its folder or its file.
3. Copy the address of that page.
4. Run `owpp import` with the address:

    ```sh
    uvx owpp@0.13.5 import https://github.com/Classic298/open-webui-plugins/tree/main/better-banners --id better_banners
    ```

5. If the plugin does not use owpp, its tool and skills are for admins only. To give them to all users, add `--public` to the command.
6. Do steps 2 to 5 again for each plugin.

[`owpp import`](commands/import.md#from-a-git-repository) tells you what it finds, and writes `plugins/<id>/plugin.yaml`. It can also write a README, a changelog and tests. You can delete the `tests/` folder.

The command reads one folder. If a plugin has its function, tool and skills in different folders, write the `plugin.yaml` by hand. [`theme_designer_pro`](../examples/gitops/plugins/theme_designer_pro/plugin.yaml) is an example.

To change a setting of a plugin, add its valve to `plugin.yaml`. Each deploy writes the valves that you list there, and keeps the other ones:

```yaml
function:
  valves:
    STALE_AFTER_DAYS: 90
```

Do not write a password or a key there. Set such a valve in Open-WebUI. For the other keys that you can set, see [a whole plugin from git](plugin-format.md#a-whole-plugin-from-git).

## 3. Look at the first deploy

**Caution: if Open-WebUI already has a function with the same id, the deploy replaces its code.** The dry run shows `would update` for it.

1. Replace `git:my-plugins` in `deploy-plugins.yml` and in `compose.yaml` with a name for your repository, for example `git:you/my-plugins`. This is [the ownership marker](commands/deploy.md#the-ownership-marker). Do not change it later.
2. Set the address of your Open-WebUI, the API key and the marker in your shell.
3. Run `owpp check`.
4. Run a dry run, and read what it will change.

```sh
export OPEN_WEBUI_URL=https://chat.example.com OPEN_WEBUI_API_KEY=sk-...
export OWPP_MANAGED_BY=git:you/my-plugins
uvx owpp@0.13.5 check
uvx owpp@0.13.5 deploy --dry-run
```

## 4. Deploy after each change

Choose one of the two ways, and delete the file of the other way:

| Your Open-WebUI | Use | Delete |
| --- | --- | --- |
| Has an address that GitHub can reach | [GitHub Actions](#with-github-actions) | `compose.yaml` |
| Is in a private network, for example at home | [A service beside Open-WebUI](#with-a-service-beside-open-webui) | `.github/workflows/deploy-plugins.yml` |

### With GitHub Actions

1. Commit the files.
2. Make the repository on GitHub, but do not push to it yet.
3. Add the variable `OPEN_WEBUI_URL` and the secret `OPEN_WEBUI_API_KEY` to it.
4. Push. The workflow **Deploy plugins** starts.
5. Open its run in the **Actions** tab, and read the report in the summary.

With the [GitHub CLI](https://cli.github.com/), these are the commands:

```sh
git add . && git commit -m "My Open-WebUI plugins"
gh repo create my-plugins --private --source .
gh variable set OPEN_WEBUI_URL --body https://chat.example.com
gh secret set OPEN_WEBUI_API_KEY   # asks for the key
git push -u origin main
```

The workflow uses the [GitHub Action of owpp](tooling.md#github-action).

### With a service beside Open-WebUI

The service in [`compose.yaml`](../examples/gitops/compose.yaml) runs on your server. Every 10 minutes, it reads your repository, checks the plugins and deploys them. GitHub does not have to reach your network.

1. Commit the files, and push them to a repository on GitHub.
2. If the repository is private, make a [fine-grained token](https://github.com/settings/personal-access-tokens) for it, with only **Contents: read**.
3. Start the service in one of these two ways.

With Docker Compose, put the three variables in a file with the name `.env` beside `compose.yaml` on the server. Then run `docker compose up -d`.

**Caution: do not commit `.env`.** It contains your keys. The `.gitignore` of the example names it.

```sh
REPOSITORY=https://github.com/you/my-plugins.git
OPEN_WEBUI_URL=http://192.168.1.10:3000
OPEN_WEBUI_API_KEY=sk-...
```

With Portainer:

1. Open **Stacks > Add stack**, and select **Repository**.
2. Enter the address of your repository. If it is private, turn on authentication and enter the token.
3. Set the compose path to `compose.yaml`.
4. Add the three variables of the block above under **Environment variables**.
5. Optional: turn on **GitOps updates**. Portainer then also applies your changes to `compose.yaml`.
6. Deploy the stack.

These values are special:

- `OPEN_WEBUI_URL` must work inside the container. `localhost` is the container itself, so use the address of the server.
- For a private repository, put the token in `REPOSITORY`: `https://x-access-token:<token>@github.com/you/my-plugins.git`.
- `BRANCH` (default `main`) and `EVERY_SECONDS` (default `600`) are optional.

The log of the container shows the report of each sync. If a sync fails, the log gives the reason, and the service tries again at the next one. The service puts back a function that somebody changed in Open-WebUI.

## 5. Upgrade the plugins

`pull-plugins.yml` looks for new commits each Monday, and opens a pull request that lists them. It needs [one setting on GitHub](commands/pull.md#a-pull-request-for-each-upgrade).

1. Open the compare link of each plugin in the pull request, and read the changes.
2. Make sure that the output of `owpp check` in the pull request has no `FAIL`.
3. Merge the pull request. The next sync deploys the new versions.

To do the same by hand, see [upgrade a plugin](commands/pull.md#upgrade-a-plugin). To keep a plugin at its commit, see [what `owpp pull` follows](plugin-format.md#what-owpp-pull-follows).

owpp itself has a version in the workflows and in `compose.yaml`. To change it, see [upgrading owpp](upgrading.md).

## Remove a plugin

Delete the folder of the plugin, and commit. The next deploy deletes its function, and Open-WebUI removes what the function installed. If you delete many plugins at one time, the deploy [can refuse](troubleshooting.md#pruning-refused).

To stop a plugin for a short time, disable its function in Open-WebUI. A deploy [does not enable it again](commands/deploy.md#what-a-deploy-does).

## In a repository that you already have

If a repository already holds the setup of your server, put the plugins there:

1. Copy `plugins/` into a folder of that repository, for example `openwebui/plugins/`.
2. Copy the two workflows into `.github/workflows/` at the root. GitHub reads no other folder.
3. Add `.owpp/` to the `.gitignore` of the repository.
4. In `deploy-plugins.yml`, set `plugins-dir: openwebui/plugins`, and change the path under `paths:`.
5. In `pull-plugins.yml`, add `--dir openwebui/plugins` to the two `owpp` commands, and change the folder of `git add`.
6. If you use the service, add `--dir openwebui/plugins` to its two `owpp` commands.
