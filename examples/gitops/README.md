# My Open-WebUI plugins

The plugins on my Open-WebUI. Each one is a `plugin.yaml` that names the repository of its author and one commit. [owpp](https://github.com/zmnatz/open-webui-plugin-protocol) puts them on Open-WebUI after each change here.

[Installing other people's plugins](https://zmnatz.github.io/open-webui-plugin-protocol/install-plugins/) gives each step to set this up.

| To | Do |
| --- | --- |
| Add a plugin | Run `uvx owpp import <address of its folder or file on GitHub>`, then commit |
| Change a setting | Edit `function: valves:` in its `plugin.yaml`, then commit |
| Upgrade the plugins | Read and merge the pull request of `pull-plugins.yml` |
| Remove a plugin | Delete its folder, then commit |

Read the code of a plugin before you add or upgrade it. It runs inside Open-WebUI with admin rights.
