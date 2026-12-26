# What a model can do with the user's old data: find it, and archive chats. Deleting is only on
# the page, where the user does it.

from __future__ import annotations

import json

from shared import KINDS, size_text, stale_data


class Tools:
    async def find_stale_data(
        self,
        older_than_days: int = 30,
        kinds: list[str] | None = None,
        limit: int = 50,
        __user__: dict | None = None,
    ) -> str:
        """
        Find the user's own chats, notes, files, canvases and artifacts that they have not changed
        for a while. It only reads. `totals` counts everything found, also what `limit` leaves out.
        Files in a knowledge base are in use, so they are never listed.

        In your answer, sum up before you list: how many of each kind, how old, and how much space
        the files take. Old does not mean useless, so point out what looks worth keeping. You
        cannot delete anything: the user does that on the Stale Data page, at /stale-data unless
        an admin moved it.

        :param older_than_days: Only what last changed this many days ago or more.
        :param kinds: Any of chats, notes, files, canvases, artifacts. Leave out for all of them.
        :param limit: At most this many items of each kind, the oldest first.
        """
        if not __user__:
            return json.dumps({"error": "No user."})
        unknown = sorted(set(kinds or []) - set(KINDS))
        if unknown:
            return json.dumps(
                {"error": f"Unknown kinds: {', '.join(unknown)}. Use {', '.join(KINDS)}."}
            )
        found = await stale_data(
            __user__["id"], older_than_days, tuple(k for k in KINDS if not kinds or k in kinds)
        )
        result = {
            "older_than_days": max(older_than_days, 1),
            "totals": {kind: len(items) for kind, items in found.items()},
            "items": {kind: items[: max(limit, 1)] for kind, items in found.items() if items},
        }
        if "files" in found:
            result["files_size"] = size_text(sum(f["size"] for f in found["files"]))
        return json.dumps(result, ensure_ascii=False)

    async def archive_stale_chats(
        self,
        chat_ids: list[str],
        __user__: dict | None = None,
        __request__=None,
    ) -> str:
        """
        Archive chats of the user. Name the chats first, wait for a yes, and then archive only
        those. An archived chat leaves the
        sidebar and its folder, and the user can bring it back from their archived chats. Pinned
        chats are skipped.

        :param chat_ids: The ids of the chats, from find_stale_data.
        """
        from open_webui.internal.db import get_async_db_context
        from open_webui.models.chats import Chats
        from open_webui.models.users import Users
        from open_webui.routers.chats import archive_chat_by_id

        user = await Users.get_user_by_id(__user__["id"]) if __user__ else None
        if user is None:
            return json.dumps({"error": "No user."})
        archived, skipped = [], []
        for chat_id in dict.fromkeys(chat_ids):
            chat = await Chats.get_chat_by_id_and_user_id(chat_id, user.id)
            # Open-WebUI's call switches between archived and not, so ask it once, and only for
            # a chat that is not archived.
            reason = (
                "not one of your chats"
                if chat is None
                else "already archived"
                if chat.archived
                else "pinned"
                if chat.pinned
                else ""
            )
            if reason:
                skipped.append({"id": chat_id, "reason": reason})
                continue
            async with get_async_db_context() as db:
                await archive_chat_by_id(__request__, chat_id, user, db)
            archived.append({"id": chat_id, "title": chat.title})
        return json.dumps({"archived": archived, "skipped": skipped}, ensure_ascii=False)
