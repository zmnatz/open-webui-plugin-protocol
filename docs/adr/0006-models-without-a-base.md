# A plugin's model does not name its base model

owpp did not manage workspace models, because a model needs a base model and a plugin's author cannot know which ones an instance has. A plugin can now ship a model that says what it prefers and needs. The runtime picks the base on the instance, and an admin can choose another ([the order](../runtime.md#the-base-model)).

What this means:

- **Ownership of a model is split.** A tool is the plugin's as a whole. A model is not: the admin owns its base, its access and its switch. The runtime records what it wrote, so that it removes only that.
- **A base once picked stays.** Another base changes the cost and the answers. Thus the runtime does not follow a new default model, or replace a base whose provider is down.
- **References to other plugins are found on the instance**, by the marks of the runtime. They install nothing: the admin decides which code runs.
- **A runtime tells the others when its sync ended.** Open-WebUI's events about a function come before its runtime has acted. The message stays in one server process, so a regular look finds the rest.
- **owpp refers to knowledge bases by ID and does not fill them.** Files need embedding, which is slow and can cost money, and oikb already keeps them in sync.

## Considered Options

- **A base model ID in `plugin.yaml`**: correct on one instance only.
- **Open-WebUI's `ENABLE_CUSTOM_MODEL_FALLBACK`**: it is off by default, and a plugin cannot set it.
- **Install the model switched off until an admin picks a base**: Open-WebUI shows a model without a base as an override of a provider's model.
- **Match other plugins by capability** (`uses` a tag): a plugin installed later could give an existing model new tools, and no review would show it.
- **Look up knowledge bases by name with oikb's API**: each sync would then need the oikb daemon and its key.
