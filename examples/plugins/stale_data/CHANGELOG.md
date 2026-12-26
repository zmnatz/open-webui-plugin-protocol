# Stale Data Dashboard changelog

## 1.5.0 (2026-12-26)

**Now for each user, not for admins.** Each user sees only their own data. The view of all users' data, and the list of archived users, are gone.

- The page can archive chats, and delete any item, after a question.
- New tool: a model can find the user's stale data and archive chats. It cannot delete.
- New model Stale Data Helper, and the prompts `/stale-review`, `/stale-chats` and `/stale-files`.
- Files in a knowledge base, and artifacts that a plugin installed, are no longer listed.
- **You can lose a setting:** the valve `STALE_THRESHOLD_HOURS` is now `STALE_AFTER_DAYS`, with the default 30. Set it again if you changed it.
- It needs owpp 0.13 or newer to build.
