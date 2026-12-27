# How a user makes a board and looks at it, from a chat.

from __future__ import annotations

import json
from urllib.parse import unquote

from pydantic import ValidationError

from shared import DATA_KEY, Board, BoardError, board_tasks, create_board, load_boards, sync_board


class Tools:
    async def create_repo_board(
        self,
        repo: str,
        directory: str,
        base: str = "main",
        agent_model: str = "",
        only_assigned_to_me: bool = True,
        __user__: dict | None = None,
        __model__: dict | None = None,
    ) -> str:
        """
        Make a board for a GitHub repository: a folder whose task columns are the issue labels.
        From then on, an agent works each issue that the user labels ready-for-agent, on their
        machine, and opens a pull request. So confirm the arguments with the user first.

        :param repo: The repository, as owner/name.
        :param directory: The absolute path of the repository's checkout on the user's machine.
        :param base: The branch that work starts from and pull requests go into.
        :param agent_model: The coding agent's model id, such as agent:<machine>:claude-code:<model>. Leave out in a chat with a coding agent, to use that one.
        :param only_assigned_to_me: Only work issues that are assigned to the user.
        """
        from open_webui.models.users import Users

        user = await Users.get_user_by_id(__user__["id"]) if __user__ else None
        if user is None:
            return json.dumps({"error": "No user."})
        model = agent_model or (__model__ or {}).get("id") or ""
        parts = model.split(":", 3)
        if len(parts) != 4 or parts[0] != "agent":
            return json.dumps({"error": "agent_model must be the id of a coding agent's model."})
        try:
            board = await create_board(
                user,
                Board(
                    repo=repo,
                    directory=directory,
                    base=base,
                    machine_id=unquote(parts[1]),
                    model=model,
                    only_mine=only_assigned_to_me,
                ),
            )
        except ValidationError as e:
            return json.dumps(
                {"error": "; ".join(f"{p['loc'][0]}: {p['msg']}" for p in e.errors())}
            )
        except (BoardError, ValueError) as e:
            return json.dumps({"error": str(e)})
        return json.dumps(
            {
                "folder": f"/folders/{board.folder_id}",
                "next": "Open the folder's Tasks and choose Board. The browser remembers it.",
            }
        )

    async def repo_board_status(self, sync: bool = False, __user__: dict | None = None) -> str:
        """
        The user's boards: how many issues each column has, and why an issue's work stopped.

        :param sync: Read the issues from GitHub first.
        """
        from open_webui.models.users import Users

        user = await Users.get_user_by_id(__user__["id"]) if __user__ else None
        if user is None:
            return json.dumps({"error": "No user."})
        result = []
        for board in await load_boards(user.id):
            entry: dict = {"repo": board.repo, "columns": {}, "stopped": {}}
            try:
                if sync:
                    await sync_board(user, board)
            except (BoardError, ValueError) as e:
                entry["error"] = str(e)
            for number, task in (await board_tasks(board.folder_id)).items():
                entry["columns"][task.status] = entry["columns"].get(task.status, 0) + 1
                if task.status in ("ready-for-agent", "ready-for-human") and task.data[
                    DATA_KEY
                ].get("error"):
                    entry["stopped"][number] = task.data[DATA_KEY]["error"]
            result.append(entry)
        return json.dumps(result, ensure_ascii=False)
