# Where things go on the architecture diagram. Only numbers: nothing here reads or writes a canvas.

from __future__ import annotations

import textwrap

# Open-WebUI's own layout knows arrows and no frames, and its arrows run through the boxes between
# their ends. So the parts get their places here, and the arrows their paths in shared/routes.py.
# Everything is on a grid: boxes begin and end on its lines, and the arrows run on them.
STEP = 20
LINE = 20  # a line of text in a box
GROW = 2 * STEP  # free under a part: it gets a line for each state of the tickets on it
PAD = 30  # between a frame and its parts. Its border is then never on a line of the grid.
ROWS = 5  # an area starts another column after this many parts
WORK = 2_000_000  # how much is compared at most. A count, so that a slow computer draws the same
LAYOUT = 2  # raise it to have every diagram arranged again

# What a shape needs around its text, as Open-WebUI draws it. Its arrows' paths only hold while a
# box is as big as the canvas says, so a box must never have to grow for its text.
AROUND = {"cylinder": (40, 44), "cloud": (120, 52), "hexagon": (64, 28), "person": (16, 56)}

Box = dict[str, int]
Block = list[list[str]]  # columns of ids


def part_text(name: str, about: str = "") -> str:
    """What a part's box says: its name, and what it does."""
    return "\n".join([*textwrap.wrap(name, 28), *textwrap.wrap(about, 32)])


def label_text(label: str) -> str:
    """An arrow's label, in lines short enough to stand between two columns."""
    return "\n".join(textwrap.wrap(label, max(20, len(label) // 2 + 4)))


def part_size(text: str, shape: str = "rectangle", arrows: int = 0) -> Box:
    """The size of a part's box, with room for a line about a ticket."""
    lines = text.split("\n")
    wide, tall = AROUND.get(shape, (32, 16))
    width = max(240, wide + round(max(map(len, lines)) * 7.8))
    height = max(tall + LINE * (len(lines) + 1), 120 if arrows > 6 else 0)
    # Its middle is on a line of the grid, too.
    return {"width": -(-width // 40) * 40, "height": -(-height // 40) * 40}


def columns_of(ids: list[str], links: list[tuple[str, str]]) -> Block:
    """The ids in columns, so that arrows point to the right. An arrow back in a circle is left out."""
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
    columns = [[id for id in ids if rank[id] == level] for level in sorted(set(rank.values()))]
    return [column[i : i + ROWS] for column in columns for i in range(0, len(column), ROWS)]


def overlap(a: dict, b: dict, margin: int = 0) -> bool:
    if a.get("x") is None or b.get("x") is None:
        return False

    def meet(start: str, size: str) -> bool:
        return (
            a[start] < b[start] + (b.get(size) or 0) + margin
            and b[start] < a[start] + (a.get(size) or 0) + margin
        )

    return meet("x", "width") and meet("y", "height")


def middle(box: dict) -> tuple[float, float]:
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def cross(a: tuple, b: tuple, c: tuple, d: tuple) -> bool:
    """Whether the straight lines a-b and c-d cross."""

    def side(p: tuple, q: tuple, r: tuple) -> bool:
        return (r[1] - p[1]) * (q[0] - p[0]) > (q[1] - p[1]) * (r[0] - p[0])

    return side(a, c, d) != side(b, c, d) and side(a, b, c) != side(a, b, d)


def hits(a: tuple, b: tuple, box: dict) -> bool:
    """Whether the straight line a-b runs through a box."""
    left, top = box["x"], box["y"]
    right, bottom = left + box["width"], top + box["height"]
    if max(a[0], b[0]) < left or min(a[0], b[0]) > right:
        return False
    if max(a[1], b[1]) < top or min(a[1], b[1]) > bottom:
        return False
    corners = ((left, top), (right, bottom)), ((left, bottom), (right, top))
    return any(cross(a, b, *ends) for ends in corners)


class Places:
    """The parts of a diagram in their areas. An area is a block with columns of its own, and the
    blocks stand in columns, too. A part without an area is a block by itself."""

    def __init__(
        self, sizes: dict[str, Box], areas: dict[str, str], links: list[tuple[str, str]]
    ) -> None:
        self.sizes = sizes
        self.links = [(a, b) for a, b in links if a in sizes and b in sizes and a != b]
        self.block = {id: f"area {areas[id]}" if areas[id] else f"part {id}" for id in sizes}
        members: dict[str, list[str]] = {}
        for id in sizes:
            members.setdefault(self.block[id], []).append(id)
        self.inside = {name: columns_of(ids, self.links) for name, ids in members.items()}
        between = [(self.block[a], self.block[b]) for a, b in self.links]
        self.blocks = columns_of(list(members), between)

    def boxes(self, across: int, down: int) -> tuple[dict[str, Box], dict[str, Box]]:
        """The boxes of the parts, by id, and the frames of the areas, by name, with this much
        room between the columns and between the rows."""

        def even(length: float) -> int:
            return int(length // (2 * STEP)) * STEP  # half of it, on the grid

        def height(id: str) -> int:
            return self.sizes[id]["height"] + GROW

        # Each block by itself, from its own corner.
        inside: dict[str, dict[str, Box]] = {}
        size: dict[str, tuple[int, int]] = {}
        for name, columns in self.inside.items():
            tall = [sum(map(height, column)) + down * (len(column) - 1) for column in columns]
            boxes, x = {}, 0
            for column, length in zip(columns, tall, strict=True):
                y, wide = even(max(tall) - length), max(self.sizes[id]["width"] for id in column)
                for id in column:
                    left = x + even(wide - self.sizes[id]["width"])
                    boxes[id] = {"x": left, "y": y, **self.sizes[id]}
                    y += height(id) + down
                x += wide + across
            inside[name], size[name] = boxes, (x - across, max(tall))

        # Then the blocks. Between two frames is the same room as between two columns, and the
        # name of a frame is above it.
        gap = down + 3 * STEP
        tall = [sum(size[n][1] for n in level) + gap * (len(level) - 1) for level in self.blocks]
        placed: dict[str, Box] = {}
        frames: dict[str, Box] = {}
        x = 0
        for level, length in zip(self.blocks, tall, strict=True):
            y, wide = even(max(tall) - length), max(size[name][0] for name in level)
            for name in level:
                left = x + even(wide - size[name][0])
                for id, box in inside[name].items():
                    placed[id] = {**box, "x": left + box["x"], "y": y + box["y"]}
                if name.startswith("area "):
                    width, bottom = size[name]
                    frames[name[5:]] = {
                        "x": left - PAD,
                        "y": y - PAD,
                        "width": width + 2 * PAD,
                        "height": bottom - GROW + 2 * PAD + STEP,
                    }
                y += size[name][1] + gap
            x += wide + across + 2 * STEP
        return placed, frames

    def cost(self) -> float:
        """How hard the diagram is to read, with straight lines for its arrows: long ones, ones
        that cross or run through a part, and ones that point back to the left."""
        boxes, _ = self.boxes(160, 80)
        at = {id: middle(box) for id, box in boxes.items()}
        lines = [(at[a], at[b]) for a, b in self.links]
        total = 0.0
        for i, (a, b) in enumerate(lines):
            total += abs(a[0] - b[0]) + abs(a[1] - b[1]) + (250 if b[0] < a[0] else 0)
            ends = self.links[i]
            for j in range(i):
                if not set(ends) & set(self.links[j]) and cross(a, b, *lines[j]):
                    total += 300
            total += 400 * sum(hits(a, b, box) for id, box in boxes.items() if id not in ends)
        wide = max(box["x"] + box["width"] for box in boxes.values())
        tall = max(box["y"] + box["height"] for box in boxes.values())
        return total + 2 * max(wide, 1.7 * tall)  # as a screen is

    def improve(self) -> None:
        """Move one part or one area at a time for as long as that makes it easier to read. The
        same parts and arrows always give the same places."""
        best, tries, better = self.cost(), 0, True
        arrows = len(self.links)
        most = WORK // (arrows * arrows // 2 + arrows * len(self.sizes) + 1)
        while better:
            better = False
            for columns, limit in [*((c, ROWS) for c in self.inside.values()), (self.blocks, 99)]:
                for id in [id for column in columns for id in column]:
                    for other in elsewhere(columns, id, limit):
                        if tries >= min(most, 4000):
                            return
                        tries += 1
                        before, columns[:] = list(columns), other
                        if (cost := self.cost()) < best - 1:
                            best, better = cost, True
                        else:
                            columns[:] = before


def elsewhere(columns: Block, id: str, limit: int) -> list[Block]:
    """The columns with one id in each other place: in one of them, or in a new one."""
    rest = [column for old in columns if (column := [other for other in old if other != id])]
    found = [
        [*rest[:n], [*column[:row], id, *column[row:]], *rest[n + 1 :]]
        for n, column in enumerate(rest)
        if len(column) < limit
        for row in range(len(column) + 1)
    ]
    found += [[*rest[:n], [id], *rest[n:]] for n in range(len(rest) + 1)]
    return [other for other in found if other != columns]


def under(nodes: list[dict]) -> Box:
    """The place and the size of the legend: under everything, on the left."""
    left = min((node["x"] for node in nodes), default=0)
    bottom = max((node["y"] + (node.get("height") or 0) for node in nodes), default=0)
    return {"x": left, "y": bottom + 60, "width": 220, "height": 100}


def card_size(title: str) -> Box:
    """The size of a ticket's card. Open-WebUI writes its title on one line, however long it is."""
    return {"width": max(240, 40 + round(len(title) * 7.8)), "height": 72}


def beside(legend: dict, size: Box, taken: list[dict]) -> Box:
    """The first free place for a ticket's card in the list next to the legend, under the diagram.
    There it hides no part and no arrow."""
    x = legend["x"] + legend["width"] + 40
    box = {"x": x, "y": legend["y"], **size}
    while any(overlap(box, other, 11) for other in taken):
        box["y"] += size["height"] + 12
    return box
