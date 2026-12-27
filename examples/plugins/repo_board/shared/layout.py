# Where things go on the architecture diagram. Only numbers: nothing here reads or writes a canvas.

from __future__ import annotations

# Where the parts go. Open-WebUI's own layout knows arrows and no frames: it puts the parts of two
# areas in one column, so that their frames overlap. This one places each area as a block of its own,
# and leaves room under each part for a ticket's card.
TICKET = {"width": 240, "height": 72}
ROWS = 8  # an area starts another column after this many parts
LINE, GAP = 24, 12
PAD = 40  # between a frame and what is in it
ROW = 40 + LINE + GAP + TICKET["height"] + 32  # a part, a line of ticket on it, and a card
ACROSS = 150  # between columns: the labels of the arrows are there
LAYOUT = 1  # raise it to have every diagram arranged again


def part_size(text: str) -> dict[str, int]:
    """The size of a part's box. Wide enough for "▶ #123 in progress", so it does not change."""
    lines = text.split("\n")
    width = max(190, min(300, round(len(lines[0]) * 8.6) + 40))
    return {"width": width, "height": 40 + LINE * (len(lines) - 1)}


def columns_of(ids: list[str], links: list[tuple[str, str]]) -> list[list[str]]:
    """The ids in columns, so that arrows point to the right. An arrow back in a circle is left out.
    In a column, each one is near those that point to it."""
    out = {id: [b for a, b in links if a == id and b in ids and b != id] for id in ids}
    state: dict[str, str] = {}
    order: list[str] = []

    def visit(id: str) -> None:
        state[id] = "open"
        for to in out[id]:
            if to not in state:
                visit(to)
        state[id] = "done"
        order.append(id)

    for id in ids:
        if id not in state:
            visit(id)
    order.reverse()
    rank = dict.fromkeys(ids, 0)
    for i, id in enumerate(order):
        for to in out[id]:
            if order.index(to) > i:
                rank[to] = max(rank[to], rank[id] + 1)

    columns: list[list[str]] = []
    row: dict[str, float] = {}
    for level in sorted(set(rank.values())):
        members = [id for id in ids if rank[id] == level]

        before = {id: [row[a] for a, b in links if b == id and a in row] for id in members}
        members.sort(key=lambda id, at=before: sum(at[id]) / len(at[id]) if at[id] else 0)
        row |= {id: i - (len(members) - 1) / 2 for i, id in enumerate(members)}
        columns.append(members)
    return columns


def arrange(
    parts: list[tuple[str, str, str]], links: list[tuple[str, str]]
) -> tuple[dict[str, dict], dict[str, dict]]:
    """The boxes of the parts, by id, and the frames of the areas, by name. `parts` are (id, text,
    area), and `links` the pairs of ids with an arrow."""
    text = {id: words for id, words, _ in parts}
    block = {id: f"area {area}" if area else f"part {id}" for id, _, area in parts}
    members: dict[str, list[str]] = {}
    for id in text:
        members.setdefault(block[id], []).append(id)

    # Each block by itself, from its own corner.
    inside: dict[str, dict[str, dict]] = {}
    size: dict[str, tuple[int, int]] = {}
    for name, ids in members.items():
        columns = []
        for column in columns_of(ids, links):
            parts_of = -(-len(column) // ROWS)  # as even as possible: 10 become 5 and 5
            each = -(-len(column) // parts_of)
            columns += [column[i : i + each] for i in range(0, len(column), each)]
        tallest = max(map(len, columns))
        boxes, x = {}, PAD
        for n, column in enumerate(columns):
            # Every second column is half a row lower, so that an arrow over it hits no part.
            top = PAD + (tallest - len(column)) // 2 * ROW + n % 2 * ROW // 2
            wide = max(TICKET["width"], *(part_size(text[id])["width"] for id in column))
            for i, id in enumerate(column):
                box = part_size(text[id])
                boxes[id] = {"x": x + (wide - box["width"]) // 2, "y": top + i * ROW, **box}
            x += wide + ACROSS
        inside[name] = boxes
        lower = max(box["y"] for box in boxes.values()) + ROW + PAD - 32
        size[name] = (x - ACROSS + PAD, lower)

    # Then the blocks, in columns too.
    between = [(block[a], block[b]) for a, b in links if a in block and b in block]
    levels = columns_of(list(members), between)
    gap = 80
    heights = [sum(size[n][1] for n in level) + gap * (len(level) - 1) for level in levels]
    placed: dict[str, dict] = {}
    frames: dict[str, dict] = {}
    x = 0
    for level, height in zip(levels, heights, strict=True):
        y = (max(heights) - height) // 2
        wide = max(size[name][0] for name in level)
        for name in level:
            left = x + (wide - size[name][0]) // 2
            for id, box in inside[name].items():
                placed[id] = {**box, "x": left + box["x"], "y": y + box["y"]}
            if name.startswith("area "):
                width, tall = size[name]
                frames[name[5:]] = {"x": left, "y": y, "width": width, "height": tall}
            y += size[name][1] + gap
        x += wide + ACROSS
    return placed, frames


def sides(start: dict, end: dict) -> dict[str, str]:
    """Where an arrow leaves and arrives. From the side it runs between the columns, and not
    through the other parts of one."""
    if end["x"] >= start["x"] + start["width"]:
        return {"fromSide": "right", "toSide": "left"}
    if start["x"] >= end["x"] + end["width"]:
        return {"fromSide": "left", "toSide": "right"}
    return {}


def overlap(a: dict, b: dict, margin: int = 0) -> bool:
    if a.get("x") is None or b.get("x") is None:
        return False

    def meet(start: str, size: str) -> bool:
        return (
            a[start] < b[start] + (b.get(size) or 0) + margin
            and b[start] < a[start] + (a.get(size) or 0) + margin
        )

    return meet("x", "width") and meet("y", "height")


def beside(part: dict, taken: list[dict]) -> dict:
    """The free place for a ticket's card that is closest to its part, and under it if it can be."""
    x = round(part["x"] + ((part.get("width") or 0) - TICKET["width"]) / 2)
    y = round(part["y"] + (part.get("height") or 0) + GAP)
    wide, tall = TICKET["width"] + 2 * GAP, TICKET["height"] + GAP
    steps = [(i * wide, j * tall) for i in range(-6, 7) for j in range(-12, 13)]
    # Above the part costs a bit more than below it.
    steps.sort(key=lambda s: (abs(s[0]) + abs(s[1]) + (tall if s[1] < 0 else 0), s))
    for dx, dy in steps:
        box = {"x": x + dx, "y": y + dy, **TICKET}
        if not any(overlap(box, other, GAP - 1) for other in taken):
            return {"x": box["x"], "y": box["y"]}
    return {"x": x, "y": y}


def under(nodes: list[dict]) -> dict:
    """The place and the size of the legend: under everything, on the left."""
    left = min((node["x"] for node in nodes), default=0)
    bottom = max((node["y"] + (node.get("height") or 0) for node in nodes), default=0)
    return {"x": left, "y": bottom + 60, "width": 190, "height": 88}
