# Stale Data Dashboard

Helps each user find and clear out what they left behind: chats, notes, files, canvases and artifacts that they have not changed for a while. A user sees **only their own data**, and that is also true for an admin.

- **A page** at `/stale-data` lists the items, the oldest first. The user selects some, and archives or deletes them. The page asks before it does so.
- **A model, Stale Data Helper,** answers questions such as "Which of my old files take up the most space?". It has a tool that finds stale data, and one that archives chats after the user agrees. **It cannot delete anything.**
- **Prompts:** `/stale-review`, `/stale-chats` and `/stale-files`. They work with each model that has the Stale Data tool.

Two things are never listed: a file in a knowledge base, because it is in use however old it is, and an artifact that a plugin installed, because it would come back. The age of a file is the time since its upload. For all other items, it is the time since the last change.

The page only reads. Its buttons call Open-WebUI's own API as the signed-in user. Thus Open-WebUI's permissions apply, such as the one to delete chats, and Open-WebUI removes all that belongs to an item. An archived chat leaves its folder.

Before 1.5.0, this was an admin page with the data of all users and a list of archived users. That view is gone.

| Valve | Default | Effect |
| --- | --- | --- |
| `DASHBOARD_PATH` | `/stale-data` | The path of the page. The model names the default path. If you change it, tell your users. |
| `STALE_AFTER_DAYS` | `30` | The age from which an item is stale. A user can choose another age on the page. |

The model needs a base model on your instance ([how the runtime picks one](../../../docs/runtime.md#the-base-model)). The page works without it. With Open-WebUI's tool sandbox on, the tool does not load, and only the page works.

It needs Open-WebUI v0.14.1 or newer. It has a route (`include: [routes]`, `user: PluginUser`), a tool that shares its queries (`shared.py`), a model and prompts.

## Test

- `owpp check stale_data --strict` bundles it as `owpp deploy` does and checks it.
- `owpp bundle stale_data out.py` writes the deployed code to read or diff.
- `owpp test stale_data` runs `tests/` against the real Open-WebUI in process.
- On a live Open-WebUI, with two users who have old items:
  1. Open `/stale-data` as each user. Each sees only their own items. In a private window, the sign-in page opens.
  2. Select a chat and press **Archive**. It moves to **Settings > Archived Chats**.
  3. Select an item and press **Delete**. Cancel the question: nothing changes. Accept it: the item is gone.
  4. Ask **Stale Data Helper** "What have I not touched in the last three months?". It sums up your own items.

## Deploy

- Function type: **event**.
- `owpp deploy --only stale_data --dry-run`, then without `--dry-run`. A single-plugin deploy never prunes.
