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
from shared.cards import board_tasks, note, own_column
from shared.layout import (
    LAYOUT,
    beside,
    card_size,
    label_text,
    overlap,
    part_size,
    part_text,
    under,
)
from shared.machine import Machine
from shared.routes import arrange, grown, reach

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


LEGEND = "\n".join(
    [*(f"{symbol} {words}" for symbol, _, words in MARKS.values()), "┄ dashed: happens later"]
)


def label_line(label: str | None) -> str:
    return " ".join((label or "").split())


def layout_of(parts: list[Part], links: list[dict]) -> tuple[dict, dict, list[dict]]:
    """The place of each part, by its node, and of each area, by its name, and what each arrow
    needs: its label in lines, its sides and its path."""
    ends = [(link["fromNode"], link["toNode"]) for link in links]
    labels = [label_text(label_line(link.get("label"))) for link in links]
    boxes, frames, arrows = arrange(
        {part.node: base_size(part, ends) for part in parts},
        {part.node: part.area for part in parts},
        {part.node: part.shape for part in parts},
        [(*pair, label) for pair, label in zip(ends, labels, strict=True)],
    )
    return (
        boxes,
        frames,
        [
            {**arrow, "label": label or None} if arrow else {}
            for arrow, label in zip(arrows, labels, strict=True)
        ],
    )


def base_size(part: Part, ends: list[tuple[str, str]], more: tuple = ()) -> dict:
    """The size of a part's box, with `more` lines about tickets. The first of them always fits."""
    text = "\n".join([part_text(part.name, part.about), *more[1:]])
    return part_size(text, part.shape, sum(part.node in pair for pair in ends))


def legend_box(boxes: list[dict], edges: list[dict]) -> dict:
    """The legend's place, also under the arrows that run around everything."""
    return under([*boxes, *(reach(edge["route"]) for edge in edges if edge.get("route"))])


def rearranged(board: Board, nodes: dict, edges: dict) -> list[dict]:
    """The changes that put the plugin's elements of a diagram in their places again."""
    parts = [part for part in board.parts if part.node in nodes]
    ours = {part.node for part in parts}
    between = {id: e for id, e in edges.items() if {e["fromNode"], e["toNode"]} <= ours}
    boxes, frames, arrows = layout_of(parts, list(between.values()))
    places = dict(boxes)
    for id, node in nodes.items():
        if id.startswith("area-") and node.get("label") in frames:
            places[id] = frames[node["label"]]
    if "legend" in nodes:
        places["legend"] = {**legend_box(list(places.values()), arrows), "text": LEGEND}
    changes = [
        # Without the mark of Open-WebUI's own layout, the browser leaves them there.
        {"action": "update", "id": id, "changes": {**place, "layout": None}}
        for id, place in places.items()
    ]
    return changes + [
        {"action": "update", "id": id, "changes": {**arrow, "bend": None}}
        for id, arrow in zip(between, arrows, strict=True)
        if arrow
    ]


def looks_like_code(name: str, services: list[str]) -> bool:
    """Whether a part has a name from the code, such as `OrderRepo`. The names of outside services
    in it do not count: "GitHub sync" is fine."""
    for service in sorted(services, key=len, reverse=True):  # "GitHub Actions" before "GitHub"
        # Only whole words, and a letter in their place: "GitHub.ts" is still a file.
        name = re.sub(rf"(?<!\w){re.escape(service)}(?!\w)", "x", name)
    return bool(re.search(r"[/_]|\w\.\w|[a-z][A-Z]", name))


def advice(parts: list[Part], links: list[dict]) -> dict:
    """What makes a map hard to read for somebody who does not know the code. No place on the
    canvas solves these: only the model that drew the map can. The answer to it says them."""

    def named(found: list[str]) -> str:
        return ", ".join(found[:8]) + (" and more" if len(found) > 8 else "")

    names = {part.node: part.name for part in parts}
    services = [part.name for part in parts if part.shape == "cloud"]
    own = [part.name for part in parts if part.shape != "cloud"]
    said = []
    if len(parts) > 15:
        said.append(f"{len(parts)} parts are too many to take in. Join some, to have 15 at most.")
    if len(links) > max(4, 1.5 * len(parts)):
        said.append(f"{len(links)} arrows are too many. Keep those that tell the main story.")
    if bare := [part.name for part in parts if not part.about]:
        said.append(f"Say in `about` what these do, in plain words: {named(bare)}.")
    if code := [name for name in own if looks_like_code(name, services)]:
        said.append(f"These names look like code. Say what the part is: {named(code)}.")
    if mute := [
        f"{names.get(e['fromNode'], e['fromNode'])} → {names.get(e['toNode'], e['toNode'])}"
        for e in links
        if not e["label"]
    ]:
        said.append(f"These arrows have no label: {named(mute)}.")
    if long := [e["label"] for e in links if len(e["label"] or "") > 32]:
        said.append(f"These labels are too long, use 2 to 4 words: {named(long)}.")
    used = {e[end] for e in links for end in ("fromNode", "toNode")}
    if len(parts) > 1 and (alone := [part.name for part in parts if part.node not in used]):
        said.append(
            f"No arrow touches these. Connect them, or join them with a part: {named(alone)}."
        )
    return {"make_it_clearer": said} if said else {}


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
    # It compares many places, and Open-WebUI goes on meanwhile.
    boxes, frames, arrows = await asyncio.to_thread(layout_of, board.parts, links)
    edges = [link | arrow for link, arrow in zip(links, arrows, strict=True)]
    nodes = [
        {"id": part.node, "text": part_text(part.name, part.about), "shape": part.shape}
        | boxes[part.node]
        for part in board.parts
    ]
    nodes += [
        {"id": f"area-{i}", "type": "group", "label": area, **frame}
        for i, (area, frame) in enumerate(frames.items())
    ]
    legend = legend_box(nodes, edges)
    nodes.append({"id": "legend", "text": LEGEND, "shape": "none", **legend})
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
            *({"action": "add_edge", "edge": edge} for edge in edges),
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
                {
                    "fromNode": ends[0],
                    "toNode": ends[1],
                    "label": label_line(edge.get("label")) or None,
                }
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
        board = board.within(task.data[DATA_KEY].get("features"))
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
        if own_column(task) in IN_WORK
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
    if "legend" in nodes and nodes["legend"].get("text") != LEGEND:
        changes.append({"action": "update", "id": "legend", "changes": {"text": LEGEND}})

    # Each part: what it is, and the tickets that touch it, in a line for each state.
    ends = [(edge["fromNode"], edge["toNode"]) for edge in edges.values()]
    ends = [pair for pair in ends if all(end.startswith("part-") for end in pair)]
    edges = {id: dict(edge) for id, edge in edges.items()}
    for change in changes:
        if change["id"] in edges:
            edges[change["id"]] |= change["changes"]
    for part in board.parts:
        if part.node not in nodes:
            continue  # somebody removed it from the canvas
        marks, color = [], None
        for mark, (symbol, its, words) in MARKS.items():
            here = [n for n in shown if mark_of(shown[n]) == mark and part in parts[n]]
            if here:
                more = f" +{len(here) - 2}" if len(here) > 2 else ""
                line = f"{symbol} {', '.join(map(ref, here[:2]))}{more} {words}"
                needs = [shown[n].data[DATA_KEY].get("needs") for n in here]
                kinds = dict.fromkeys(need["kind"] for need in needs if need)
                marks.append(f"{line}: {', '.join(kinds)}" if kinds else line)
                color = color or its
        text = "\n".join([part_text(part.name, part.about), *marks])
        node = nodes[part.node]
        if node.get("text") == text and node.get("color") == color:
            continue
        old = dict(node)
        wanted = {"text": text, "color": color}
        wanted["height"] = base_size(part, ends, tuple(marks))["height"]
        changes.append({"action": "update", "id": part.node, "changes": wanted})
        node |= wanted
        if old.get("x") is None or old.get("height") in (None, node["height"]):
            continue
        # An arrow's path only holds while it knows the size of the boxes at its ends.
        for id, edge in edges.items():
            route = edge.get("route")
            if route and part.node in (edge["fromNode"], edge["toNode"]):
                edge["route"] = grown(route, old, node)
                if edge["route"] != route:
                    change = {"route": edge["route"]}
                    changes.append({"action": "update", "id": id, "changes": change})

    # Each ticket: a live card in the list under the diagram, where it hides nothing. The parts
    # have its number and its color.
    gone = [
        id
        for id in nodes
        if id.startswith("ticket-") and id.removeprefix("ticket-") not in map(str, shown)
    ]
    # An older version drew a line from a card to each of its parts, across everything.
    gone += [
        id
        for id, edge in edges.items()
        if edge["fromNode"].startswith("ticket-")
        and edge["fromNode"] not in gone
        and id.startswith(f"{edge['fromNode']}-")
    ]
    if gone:
        changes.append({"action": "remove", "ids": gone})
    taken = {
        id: node
        for id, node in nodes.items()
        if id not in gone
        and node.get("type") != "point"
        and node.get("x") is not None
        # All cards get a new place: where they were is free.
        and not (again and id.startswith("ticket-"))
    }
    for number, task in shown.items():
        id, color = f"ticket-{number}", MARKS[mark_of(task)][1]
        others = [node for other, node in taken.items() if other != id]
        place = {}
        if id not in taken or any(overlap(nodes[id], other) for other in others):
            routes = list(edges.values())
            legend = nodes.get("legend") or legend_box(others, routes)
            size = card_size(task.title)
            place = {**beside(legend, size, others), **size}
            taken[id] = place
        if id not in nodes:
            node = {"id": id, "type": "ref", "ref": {"type": "task", "id": task.id}}
            changes.append({"action": "add_node", "node": {**node, **place, "color": color}})
        elif place or nodes[id].get("color") != color:
            changes.append({"action": "update", "id": id, "changes": {**place, "color": color}})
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
        tasks = await board_tasks(board.folder_id)
        # To arrange a diagram again takes a moment, and Open-WebUI goes on meanwhile.
        changes = await asyncio.to_thread(
            diagram_changes, board, tasks, data["nodes"], data["edges"]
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


DUTY = re.compile(r"\n*<banjo>.*?</banjo>", re.DOTALL)


async def tell_chats(user, board: Board) -> None:
    """The folder's instructions, which every chat in it gets, tell to keep the diagram true. Only
    the board's own block changes: the user's instructions stay. No text of an issue or of an agent
    goes in here."""
    from open_webui.models.folders import Folders, FolderUpdateForm

    folder = await Folders.get_folder_by_id_and_user_id(board.folder_id, user.id)
    if folder is None or not board.canvas_id:
        return
    before = (folder.data or {}).get("system_prompt") or ""
    duty = f"""<banjo>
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
for it: read "Plan tickets" in the skill `banjo`, and make them with `create_issue`.
</banjo>"""
    after = f"{DUTY.sub('', before).strip()}\n\n{duty}".strip()
    if after != before:
        form = FolderUpdateForm(data={"system_prompt": after})
        await Folders.update_folder_by_id_and_user_id(folder.id, user.id, form)
