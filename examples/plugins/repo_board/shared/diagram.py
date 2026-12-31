# The architecture diagram: a canvas with the parts of the system, and the tickets in work on them.

from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any

from pydantic import ValidationError

from shared.agent import latest
from shared.boards import (
    DATA_KEY,
    Board,
    BoardError,
    Part,
    Ticket,
    by_age,
    change_board,
    load_boards,
    ref,
)
from shared.cards import board_tasks, note
from shared.layout import LAYOUT, TICKET, arrange, beside, overlap, part_size, sides, under
from shared.machine import Machine

log = logging.getLogger(__name__)


IN_WORK = ("ready-for-human", "in-progress", "in-review")  # the columns that the diagram shows

# How a ticket shows on the diagram. The first one that a part has gives its color.
MARKS = {
    "needs-you": ("✋", "1", "needs you"),
    "in-progress": ("▶", "3", "in progress"),
    "in-review": ("👁", "6", "in review"),
}


def mark_of(task: Any) -> str:
    """The mark of a ticket in work. One in ready-for-human that needs nobody has an agent at work."""
    if task.data[DATA_KEY].get("needs"):
        return "needs-you"
    return "in-review" if task.status == "in-review" else "in-progress"


def line_of(number: Ticket, task: Any) -> str:
    """What a part says of a ticket on it."""
    symbol, _, words = MARKS[mark_of(task)]
    need = task.data[DATA_KEY].get("needs")
    return f"{symbol} {ref(number)} {words}" + (f": {need['kind']}" if need else "")


def legend() -> str:
    return "\n".join(f"{symbol} {words}" for symbol, _, words in MARKS.values())


def rearranged(board: Board, nodes: dict, edges: dict) -> list[dict]:
    """The changes that put the plugin's elements of a diagram in their places again."""
    names = [(p.node, p.name, p.area) for p in board.parts if p.node in nodes]
    links = [(edge["fromNode"], edge["toNode"]) for edge in edges.values()]
    boxes, frames = arrange(names, links)
    places = dict(boxes)
    for id, node in nodes.items():
        if id.startswith("area-") and node.get("label") in frames:
            places[id] = frames[node["label"]]
    if "legend" in nodes:
        places["legend"] = under(list(places.values()))
    changes = [
        # Without the mark of Open-WebUI's own layout, the browser leaves them there.
        {"action": "update", "id": id, "changes": {**place, "layout": None}}
        for id, place in places.items()
    ]
    for id, edge in edges.items():
        ends = [boxes.get(edge["fromNode"]), boxes.get(edge["toNode"])]
        if all(ends):
            change = {"fromSide": None, "toSide": None, **sides(*ends), "route": None}
            changes.append({"action": "update", "id": id, "changes": change})
    return changes


async def read_map(
    user, board: Board, parts: list[dict], connections: list[dict], known=(), more=()
) -> tuple[list[Part], list[dict], list[str]]:
    """The parts and the arrows that a model gave, checked against the repository, and the
    repository's files. An arrow can also go to the parts `known`. `more` are files that are not on
    the base branch yet. Changes nothing."""
    from open_webui.models.config import Config
    from open_webui.utils.access_control import has_permission

    allowed = user.role == "admin" or await has_permission(
        user.id, "features.canvas", await Config.get("user.permissions")
    )
    if not await Config.get("canvas.enable") or not allowed:
        raise BoardError("You need Open-WebUI's canvases to be on for you.")
    try:
        mapped = [Part(**part) for part in parts]
    except (ValidationError, TypeError) as e:
        raise BoardError(f"A part is not right: {e}") from e
    ids = [part.id for part in mapped]
    if not ids + [*known] or len(set(ids)) != len(ids):
        raise BoardError("Give the architecture's parts, each with an id of its own.")
    ids += known
    links = []
    for link in connections:
        if link.get("from") not in ids or link.get("to") not in ids:
            raise BoardError(f"{link} does not connect two of the parts.")
        edge = {"fromNode": f"part-{link['from']}", "toNode": f"part-{link['to']}"}
        label = " ".join(str(link.get("label") or "").split())[:80] or None
        links.append(edge | {"label": label, "dashed": bool(link.get("dashed"))})
    files = sorted({*await Machine(user, board).files(), *more})
    unused = [
        p
        for part in mapped
        for p in part.paths
        if not any(Part(id="x", name="x", paths=[p]).match(f) for f in files)
    ]
    if unused:
        raise BoardError(f"No file fits these paths: {', '.join(unused)}")
    return mapped, links, files


async def show_map(
    user, board: Board, mapped: list[Part], links: list[dict], files: list[str]
) -> dict:
    """Draw a checked map, keep it with the board, and put the tickets on it."""
    board = await draw_map(user, board.model_copy(update={"parts": mapped}), links)
    await change_board(
        user.id,
        board.folder_id,
        canvas_id=board.canvas_id,
        parts=board.parts,
        layout=board.layout,
    )
    await redraw(user, board.folder_id)
    await tell_chats(user, board)
    left = [file for file in files if board.part_of(file) is None]
    return {
        "canvas": f"/canvases/{board.canvas_id}",
        "files_of_no_part": left[:40],
        "how_many": len(left),
    }


async def draw_map(user, board: Board, links: list[dict]) -> Board:
    """The parts and the links on a canvas in the board's folder: a new one, or the board's own
    again. What people added to it by hand stays."""
    from open_webui.models.canvases import Canvases, CanvasForm
    from open_webui.utils.canvases import read_canvas_data, write_canvas

    canvas = await Canvases.get_canvas_by_id(board.canvas_id) if board.canvas_id else None
    if canvas is None:
        form = CanvasForm(title=f"{board.repo} architecture", folder_id=board.folder_id)
        canvas = await Canvases.insert_new_canvas(user.id, form)
    names = [(part.node, part.name, part.area) for part in board.parts]
    boxes, frames = arrange(names, [(link["fromNode"], link["toNode"]) for link in links])
    shapes = {part.node: part.shape for part in board.parts}
    nodes = [{"id": id, "text": name, "shape": shapes[id], **boxes[id]} for id, name, _ in names]
    nodes += [
        {"id": f"area-{i}", "type": "group", "label": area, **frame}
        for i, (area, frame) in enumerate(frames.items())
    ]
    nodes.append({"id": "legend", "text": legend(), "shape": "none", **under([*nodes])})
    old = [
        id
        for id in (await read_canvas_data(canvas))["nodes"]
        if id == "legend" or id.startswith(("part-", "area-", "ticket-"))
    ]
    await write_canvas(
        canvas.id,
        [
            {"action": "remove", "ids": old},
            *({"action": "add_node", "node": node} for node in nodes),
            *(
                {"action": "add_edge", "edge": e | sides(boxes[e["fromNode"]], boxes[e["toNode"]])}
                for e in links
            ),
        ],
        user.id,
    )
    return board.model_copy(update={"canvas_id": canvas.id, "layout": LAYOUT})


async def map_of(board: Board) -> tuple[list[dict], list[dict]]:
    """The arrows between the parts as the canvas has them, also those that a person drew, and the
    arrows between a part and what people added."""
    from open_webui.models.canvases import Canvases
    from open_webui.utils.canvases import read_canvas_data

    canvas = await Canvases.get_canvas_by_id(board.canvas_id) if board.canvas_id else None
    if canvas is None:
        raise BoardError("The board has no diagram. Read the code, and use map_architecture.")
    links, others = [], []
    for id, edge in (await read_canvas_data(canvas))["edges"].items():
        ends = [edge.get("fromNode") or "", edge.get("toNode") or ""]
        if any(end.startswith("ticket-") for end in ends):
            continue
        ours = sum(end.startswith("part-") for end in ends)
        if ours == 2:
            links.append(
                {"fromNode": ends[0], "toNode": ends[1], "label": edge.get("label")}
                | {"dashed": bool(edge.get("dashed"))}
            )
        elif ours:
            others.append({"id": id, **edge})
    return links, others


async def architecture(board: Board) -> dict:
    """The diagram as a model reads and writes it."""
    links, _ = await map_of(board)
    ends = [(e["fromNode"].removeprefix("part-"), e["toNode"].removeprefix("part-")) for e in links]
    return {
        "parts": [part.model_dump(exclude_defaults=True) for part in board.parts],
        "connections": [
            {"from": start, "to": end, "label": e["label"], "dashed": e["dashed"]}
            for (start, end), e in zip(ends, links, strict=True)
        ],
    }


async def change_map(user, board: Board, change: dict, more: list[str]) -> dict:
    """Bring some parts and arrows of the diagram up to date. The others stay, and so does what
    people added."""
    from open_webui.utils.canvases import write_canvas

    if not isinstance(change, dict):
        raise BoardError("The change of the architecture must be an object.")
    given = [change.get(key) or [] for key in ("parts", "connections", "remove")]
    if not all(isinstance(x, list) for x in given) or not all(
        isinstance(x, dict) for x in given[0] + given[1]
    ):
        raise BoardError("Give parts and connections as lists of objects, and remove as a list.")
    links, others = await map_of(board)
    gone = {str(id) for id in given[2]}
    kept = {part.id: part for part in board.parts if part.id not in gone}
    mapped, new, files = await read_map(user, board, given[0], given[1], list(kept), more)
    kept |= {part.id: part for part in mapped}
    if not kept:
        raise BoardError("A diagram needs a part.")
    ids = {part.node for part in kept.values()}
    arrows = {(e["fromNode"], e["toNode"]): e for e in [*links, *new]}
    links = [e for ends, e in arrows.items() if set(ends) <= ids]
    answer = await show_map(user, board, list(kept.values()), links, files)
    back = [
        {"action": "add_edge", "edge": edge}
        for edge in others
        if all(
            not edge[end].startswith("part-") or edge[end] in ids for end in ("fromNode", "toNode")
        )
    ]
    if back:
        await write_canvas(answer["canvas"].split("/")[-1], back, user.id)
    return answer


async def map_work(user, board: Board, issue: Ticket, task: Any) -> None:
    """What the agent of a ticket says that it changed in the architecture. A mistake in it stops
    nothing: the card keeps why, and the status tells it."""
    found = await latest(task.data[DATA_KEY].get("chat"), "architecture")
    if not found or task.data[DATA_KEY].get("mapped") == found[1]:
        return
    changes = re.sub(r"^```\w*\n|\n```$", "", found[1])
    problem = None
    try:
        # Loaded again: a run can be older than the diagram.
        board = next(b for b in await load_boards(user.id) if b.folder_id == board.folder_id)
        files = await Machine(user, board).changed_files(issue)
        await change_map(user, board, json.loads(changes), files)
    except Exception as e:
        problem = str(e) or type(e).__name__
        log.warning("Banjo: the diagram has no changes of %s", ref(issue), exc_info=True)
    await note(user, task.id, mapped=found[1], map_problem=problem)


def touched(board: Board, task: Any) -> list[Part]:
    """The parts of the diagram that a ticket touches: those with the files that its worktree
    changed. Before the first change, those with the files that the issue names."""
    files = task.data[DATA_KEY].get("files") or re.findall(
        r"[\w@.+-]+(?:/[\w@.+-]+)+", task.description or ""
    )
    ids = {part.id for file in files if (part := board.part_of(file))}
    return [part for part in board.parts if part.id in ids]


def diagram_changes(board: Board, tasks: dict[Ticket, Any], nodes: dict, edges: dict) -> list[dict]:
    """What to change on the canvas, so that it shows the tickets in work and no others. Only the
    plugin's own elements change."""
    shown = {
        number: task
        for number, task in sorted(tasks.items(), key=lambda item: by_age(item[0]))
        if task.status in IN_WORK
        and (
            task.status == "in-progress"
            or task.data[DATA_KEY].get("chat")
            or task.data[DATA_KEY].get("needs")
        )
    }
    parts = {number: touched(board, task) for number, task in shown.items()}
    changes: list[dict] = []
    nodes = {id: dict(node) for id, node in nodes.items()}  # as they are after the changes
    again = board.layout < LAYOUT
    if again:
        changes += rearranged(board, nodes, edges)
        for change in changes:
            if change["id"] in nodes:
                nodes[change["id"]] |= change["changes"]

    # An older version had other words in it.
    if "legend" in nodes and nodes["legend"].get("text") != legend():
        changes.append({"action": "update", "id": "legend", "changes": {"text": legend()}})

    # Each part: its name, and the tickets that touch it.
    for part in board.parts:
        if part.node not in nodes:
            continue  # somebody removed it from the canvas
        here = sorted(
            (list(MARKS).index(mark_of(shown[number])), by_age(number), number)
            for number in shown
            if part in parts[number]
        )
        lines = [line_of(number, shown[number]) for _, _, number in here]
        color = MARKS[mark_of(shown[here[0][2]])][1] if here else None
        wanted = {"text": "\n".join([part.name, *lines]), "color": color}
        node = nodes[part.node]
        if any(node.get(key) != value for key, value in wanted.items()):
            wanted["height"] = part_size(wanted["text"])["height"]
            changes.append({"action": "update", "id": part.node, "changes": wanted})
            node |= wanted

    # Each ticket: a live card next to a part that it touches, with a line to each of them.
    gone = [
        id
        for id in nodes
        if id.startswith("ticket-") and id.removeprefix("ticket-") not in map(str, shown)
    ]
    if gone:
        changes.append({"action": "remove", "ids": gone})
    taken = {
        id: node
        for id, node in nodes.items()
        if id not in gone
        and node.get("type") not in ("group", "point")
        and node.get("x") is not None
        # All cards get a new place: where they were is free.
        and not (again and id.startswith("ticket-"))
    }
    everything = [
        node for id, node in nodes.items() if id not in gone and node.get("x") is not None
    ]
    for number, task in shown.items():
        id, color = f"ticket-{number}", MARKS[mark_of(task)][1]
        near = next((nodes[p.node] for p in parts[number] if p.node in nodes), None)
        linked = any(edge.get("fromNode") == id for edge in edges.values())
        others = [node for other, node in taken.items() if other != id]
        if (
            id not in nodes
            or again
            or (near and not linked)  # it got its first part: go there
            or any(overlap(nodes[id], other) for other in others)
        ):
            corner = nodes.get("legend") or under(everything)
            # Without a part yet, it waits next to the legend.
            aside = {"x": corner["x"] + 260, "y": corner["y"] - TICKET["height"], **TICKET}
            place = beside(near or aside, others)
            taken[id] = {**place, **TICKET}
        else:
            place = {}
        if id not in nodes:
            node = {"id": id, "type": "ref", "ref": {"type": "task", "id": task.id}, **TICKET}
            changes.append({"action": "add_node", "node": {**node, **place, "color": color}})
        elif place or nodes[id].get("color") != color:
            changes.append({"action": "update", "id": id, "changes": {**place, "color": color}})
        wanted = {f"{id}-{part.id}": part.node for part in parts[number] if part.node in nodes}
        old = {
            e: edge
            for e, edge in edges.items()
            if edge.get("fromNode") == id and e.startswith(f"{id}-")
        }
        if stale := [e for e in old if e not in wanted]:
            changes.append({"action": "remove", "ids": stale})
        for e, to in wanted.items():
            if e not in old:
                edge = {"id": e, "fromNode": id, "toNode": to, "color": color, "dashed": True}
                changes.append({"action": "add_edge", "edge": edge})
            elif old[e].get("color") != color:
                changes.append({"action": "update", "id": e, "changes": {"color": color}})
    return changes


async def redraw(user, folder_id: str) -> None:
    """Bring the diagram up to date. It only shows the work, so a problem with it stops nothing."""
    from open_webui.models.canvases import Canvases
    from open_webui.utils.canvases import read_canvas_data, write_canvas

    try:
        # Loaded again: a run can be older than the diagram.
        board = next((b for b in await load_boards(user.id) if b.folder_id == folder_id), None)
        canvas = (
            await Canvases.get_canvas_by_id(board.canvas_id) if board and board.canvas_id else None
        )
        if canvas is None:
            return  # nobody made one, or the user deleted it
        data = await read_canvas_data(canvas)
        changes = diagram_changes(
            board, await board_tasks(board.folder_id), data["nodes"], data["edges"]
        )
        if changes:
            await write_canvas(canvas.id, changes, user.id)
        if board.layout < LAYOUT:
            await change_board(user.id, folder_id, layout=LAYOUT)
    except Exception:
        log.warning("Banjo: the diagram was not updated", exc_info=True)


async def note_files(user, board: Board, issue: Ticket, task_id: str) -> None:
    """Keep the files that the worktree changed with the card, and show them on the diagram."""
    try:
        async with asyncio.timeout(60):  # it is only for the diagram: a run must not wait for it
            files = await Machine(user, board).changed_files(issue)
    except (BoardError, TimeoutError) as e:
        log.warning("Banjo: the files of %s %s are not known: %s", board.repo, ref(issue), e)
        return
    await note(user, task_id, files=files[:500])
    await redraw(user, board.folder_id)


DUTY = re.compile(r"\n*<repo-board>.*?</repo-board>", re.DOTALL)


async def tell_chats(user, board: Board) -> None:
    """The folder's instructions, which every chat in it gets, tell to keep the diagram true. Only
    the board's own block changes: the user's instructions stay. No text of an issue or of an agent
    goes in here."""
    from open_webui.models.folders import Folders, FolderUpdateForm

    folder = await Folders.get_folder_by_id_and_user_id(board.folder_id, user.id)
    if folder is None or not board.canvas_id:
        return
    before = (folder.data or {}).get("system_prompt") or ""
    duty = f"""<repo-board>
This folder is the board of {board.repo} that Banjo looks after. The canvas {board.canvas_id} in it shows the \
architecture of the repository, and the tickets in work on it.

Keep the canvas true to the work. A change is not finished while the canvas shows the system as it \
was before. That is so when you add, remove, rename or move a part of the system, change what calls \
or feeds what, or add source files that no part has. Then update the canvas before you say that you \
are done:

- With the Banjo tool: `read_architecture`, then `update_architecture` with only what changed.
- When you work an issue of the board: as the issue's message says.
- Otherwise: say in your last message what is to change on the canvas.

Do not draw the parts with `manage_canvas`: the board replaces them.

When the user planned something here, for example with the skill `grill-with-docs`, and wants tickets \
for it: read "Plan tickets" in the skill `repo-board`, and make them with `create_issue`.
</repo-board>"""
    after = f"{DUTY.sub('', before).strip()}\n\n{duty}".strip()
    if after != before:
        form = FolderUpdateForm(data={"system_prompt": after})
        await Folders.update_folder_by_id_and_user_id(folder.id, user.id, form)
