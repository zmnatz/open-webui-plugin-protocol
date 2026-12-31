# The paths of the arrows on the architecture diagram: around the parts, and beside each other. Only
# numbers: nothing here reads or writes a canvas.

from __future__ import annotations

import heapq
from itertools import pairwise

from shared.layout import GROW, STEP, Box, Places, overlap

# What a path costs, in steps of the grid. A longer way is better than one that is hard to follow.
BEND, CROSSING, STRANGER, CLOSE, LABEL_ROOM = 3, 8, 1, 1, 12
ROUTE_WORK = 400_000  # how many steps it looks at, before the best diagram so far is good enough
WAYS = ((1, 0), (0, 1), (-1, 0), (0, -1))  # right, down, left, up
SIDES = ("right", "bottom", "left", "top")

Point = tuple[int, int]


def size_of(label: str) -> tuple[int, int]:
    lines = label.split("\n")
    return round(max(map(len, lines)) * 6.8) + 12, 16 * len(lines)


def name_of(frame: Box, name: str) -> Box:
    """Where the name of an area is: above the corner of its frame."""
    return {"x": frame["x"], "y": frame["y"] - 26, "width": 10 + len(name) * 8, "height": 26}


class Routes:
    """Finds the arrows' paths, one after the other. No two share a stretch: they can only cross."""

    def __init__(
        self,
        boxes: dict[str, Box],
        frames: dict[str, Box],
        areas: dict[str, str],
        shapes: dict[str, str],
    ) -> None:
        self.boxes, self.areas, self.shapes = boxes, areas, shapes
        self.work = 0
        self.labels: dict[Point, int] = {}  # where the labels of the other arrows are
        self.names = [name_of(frame, name) for name, frame in frames.items()]
        self.used: dict[Point, int] = {}  # 1 has an arrow across, 2 one down, 3 is full
        self.ports: set[Point] = set()
        self.closed: set[Point] = set()
        self.area_at: dict[Point, str] = {}
        for box in boxes.values():
            self.closed |= set(self.points(box, STEP))
        for name in self.names:
            self.closed |= set(self.points(name, 0))
        for name, frame in frames.items():
            self.area_at |= dict.fromkeys(self.points(frame, 0), name)
        around = [*boxes.values(), *frames.values()]
        self.left = min(box["x"] for box in around) - 8 * STEP
        self.top = min(box["y"] for box in around) - 8 * STEP
        self.right = max(box["x"] + box["width"] for box in around) + 8 * STEP
        self.bottom = max(box["y"] + box["height"] for box in around) + 8 * STEP

    @staticmethod
    def points(box: Box, below: int) -> list[Point]:
        """The points of the grid in a box, and in the room under it that it can grow into."""
        across = range(-(-box["x"] // STEP) * STEP, box["x"] + box["width"] + 1, STEP)
        down = range(-(-box["y"] // STEP) * STEP, box["y"] + box["height"] + below + 1, STEP)
        return [(x, y) for x in across for y in down]

    def ports_of(self, id: str, start: bool) -> list[tuple[Point, Point, int, float]]:
        """Where an arrow can touch a part: that point, the first one outside, the side, and what
        it costs. Arrows run from left to right if they can, and touch the middle of a side."""
        box = self.boxes[id]
        x, y, wide, tall = box["x"], box["y"], box["width"], box["height"]
        found = []
        for side, (dx, dy) in enumerate(WAYS):
            length = tall if dx else wide
            for at in range(STEP, length, STEP):
                port = (
                    (x + (wide if dx > 0 else 0), y + at)
                    if dx
                    else (x + at, y + (tall if dy > 0 else 0))
                )
                out = GROW if dy > 0 else STEP
                outside = (port[0] + dx * out, port[1] + dy * out)
                if port in self.ports or outside in self.closed:
                    continue
                # Only a rectangle reaches the sides of its box everywhere.
                off = 0.6 if self.shapes[id] == "rectangle" else 8
                cost = abs(at - length / 2) / STEP * off
                cost += 0 if side == (0 if start else 2) else 2 if dy else 4
                # Two arrows with a free line between them have room for their labels.
                cost += 4 * sum(
                    (port[0] + STEP * dy * n, port[1] + STEP * dx * n) in self.ports
                    for n in (-1, 1)
                )
                found.append((port, outside, side, cost))
        return found

    def step(self, at: Point, way: int, to: int) -> float | None:
        """What it costs to go on through a point, or None if there is no room."""
        used = self.used.get(at, 0)
        if way != to:
            return BEND if not used and (way - to) % 2 else None
        if used & (1 if WAYS[way][0] else 2):
            return None
        return CROSSING if used else 0

    def find(self, start: str, end: str) -> tuple[list[Point], int, int] | None:
        """The corners of the best path between two parts, and the sides that it touches."""
        goals: dict[Point, list] = {}
        for port, outside, side, cost in self.ports_of(end, False):
            goals.setdefault(outside, []).append((port, side, cost))
        if not goals:
            return None
        box = self.boxes[end]
        low, high = box["x"] - STEP, box["x"] + box["width"] + STEP
        above, below = box["y"] - STEP, box["y"] + box["height"] + GROW
        own = {self.areas[start], self.areas[end], ""}

        def left(at: Point) -> float:
            x, y = at
            return (max(low - x, x - high, 0) + max(above - y, y - below, 0)) / STEP

        queue: list = []
        came: dict = {}
        best: dict = {}

        def add(state: tuple, cost: float, before: tuple | None, rest: float) -> None:
            if cost < best.get(state, 1e9):
                best[state], came[state] = cost, before
                heapq.heappush(queue, (cost + rest, state))

        for port, outside, side, cost in self.ports_of(start, True):
            first = (port, side, "start")
            came[first] = None
            add((outside, side, ""), cost, first, left(outside))
        while queue:
            total, state = heapq.heappop(queue)
            self.work += 1
            at, way, kind = state
            cost = best[state]
            if kind == "end":
                corners, sides, here = [], (came_side(came, state), way), state
                while here:
                    corners.append(here[0])
                    here = came[here]
                return straight(corners[::-1]), sides[0], sides[1]
            if total > cost + left(at) + 0.001:
                continue
            for port, side, extra in goals.get(at, ()):
                turn = self.step(at, way, (side + 2) % 4)
                if turn is not None:
                    add((port, side, "end"), cost + turn + extra, state, 0)
            for to, (dx, dy) in enumerate(WAYS):
                turn = self.step(at, way, to)
                x, y = there = at[0] + dx * STEP, at[1] + dy * STEP
                if turn is None or there in self.closed:
                    continue
                if not (self.left <= x <= self.right and self.top <= y <= self.bottom):
                    continue
                strange = 0 if self.area_at.get(there, "") in own else STRANGER
                same = 1 if dx else 2
                close = CLOSE * sum(
                    self.used.get((x + STEP * dy * n, y + STEP * dx * n), 0) == same
                    for n in (-1, 1)
                )
                hidden = LABEL_ROOM * self.labels.get(there, 0)
                more = 1 + turn + strange + close + hidden
                add((there, to, ""), cost + more, state, left(there))
        return None

    def mark(self, corners: list[Point], sign: int) -> None:
        """Take the points of a path, or give them back."""
        for a, b in pairwise(corners):
            across = a[1] == b[1]
            for at in between(a, b)[1:-1]:
                self.used[at] = self.used.get(at, 0) + sign * (1 if across else 2)
        for at in corners[1:-1]:
            self.used[at] = 3 if sign > 0 else 0
        for at in (corners[0], corners[-1]):
            (self.ports.add if sign > 0 else self.ports.discard)(at)


def came_side(came: dict, state: tuple) -> int:
    while came[state]:
        state = came[state]
    return state[1]


def between(a: Point, b: Point) -> list[Point]:
    steps = max(abs(b[0] - a[0]), abs(b[1] - a[1])) // STEP
    dx, dy = (b[0] > a[0]) - (b[0] < a[0]), (b[1] > a[1]) - (b[1] < a[1])
    return [(a[0] + dx * STEP * i, a[1] + dy * STEP * i) for i in range(steps + 1)]


def straight(points: list[Point]) -> list[Point]:
    """Only the ends and the corners of a path."""
    kept = [
        b
        for a, b, c in zip(points, points[1:], points[2:], strict=False)
        if not (a[0] == b[0] == c[0] or a[1] == b[1] == c[1])
    ]
    return [points[0], *kept, points[-1]]


def rounded(corners: list[Point]) -> list[list[int]]:
    """The points as Open-WebUI draws them: it bends a line at each point, and passes the middle
    between two. A point on both sides of a corner keeps the rest of the line straight."""
    points = [corners[0]]
    for a, b, c in zip(corners, corners[1:], corners[2:], strict=False):
        for end in (a, None, c):
            if end is None:
                points.append(b)
            else:
                dx, dy = (end[0] > b[0]) - (end[0] < b[0]), (end[1] > b[1]) - (end[1] < b[1])
                points.append((b[0] + 10 * dx, b[1] + 10 * dy))
    return [list(point) for point in [*points, corners[-1]]]


def as_box(a: Point, b: Point) -> Box:
    return {
        "x": min(a[0], b[0]),
        "y": min(a[1], b[1]),
        "width": abs(a[0] - b[0]) or 1,
        "height": abs(a[1] - b[1]) or 1,
    }


def place_labels(
    routes: dict[int, list[Point]], labels: dict[int, str], solid: list[Box]
) -> tuple[dict[int, tuple[Point, Box]], int]:
    """A place on its own arrow for each label, away from everything else, and how many have none."""
    lines = {i: [as_box(a, b) for a, b in pairwise(corners)] for i, corners in routes.items()}
    taken, places, bad = list(solid), {}, 0
    for i in sorted(labels, key=lambda i: (-len(labels[i]), i)):
        wide, tall = size_of(labels[i])
        choices = []
        whole = [at for a, b in pairwise(routes[i]) for at in between(a, b)]
        for n, (x, y) in enumerate(whole):
            box = {"x": x - wide // 2, "y": y - tall // 2, "width": wide, "height": tall}
            hidden = sum(overlap(box, other, 3) for other in taken)
            hidden += sum(overlap(box, one, 2) for j in lines if j != i for one in lines[j])
            # Both ends stay visible: where it comes from, and where it points to.
            hidden += sum(overlap(box, as_box(end, end), 14) for end in (whole[0], whole[-1]))
            choices.append((hidden, abs(n - len(whole) / 2), n, box))
        hidden, _, n, box = min(choices, key=lambda choice: choice[:3])
        bad += hidden > 0
        places[i] = whole[n], box
        taken.append(box)
    return places, bad


def draw(
    places: Places,
    areas: dict[str, str],
    shapes: dict[str, str],
    labels: list[str],
    across: int,
    down: int,
) -> tuple[float, dict[str, Box], dict[str, Box], list[dict], int]:
    """The whole diagram with this much room between the parts, how bad it is, and what it took."""
    boxes, frames = places.boxes(across, down)
    routes = Routes(boxes, frames, areas, shapes)
    links = places.links

    def far(i: int) -> tuple[int, int]:
        a, b = (boxes[id] for id in links[i])
        return abs(a["x"] - b["x"]) + abs(a["y"] - b["y"]), i

    solid = [*boxes.values(), *routes.names]
    order = sorted(range(len(links)), key=far)
    found: dict[int, tuple[list[Point], int, int]] = {}
    at: dict[int, tuple[Point, Box]] = {}
    best = None
    # Short ones first. Then each one again, now that it can see all the others and their labels.
    for turn in range(6):
        for i in order:
            if i in found:
                routes.mark(found.pop(i)[0], -1)
            routes.labels = {}
            for n, (_, box) in at.items():
                if n != i:
                    for point in routes.points(box, 0):
                        routes.labels[point] = routes.labels.get(point, 0) + 1
            if path := routes.find(*links[i]):
                found[i] = path
                routes.mark(path[0], 1)
        if turn:
            named = {i: labels[i] for i in found if labels[i]}
            at, hidden = place_labels({i: path[0] for i, path in found.items()}, named, solid)
            bad = 10 * (len(links) - len(found)) + hidden
            if best is None or bad < best[0]:
                best = bad, dict(found), at
            if not bad or routes.work > ROUTE_WORK:
                break
    bad, found, at = best
    drawn = []
    for i, (a, b) in enumerate(links):
        if i not in found:
            drawn.append({"fromSide": "right", "toSide": "left", "route": None})
            continue
        path, start, end = found[i]
        route = {"points": rounded(path), "from": corner(boxes[a]), "to": corner(boxes[b])}
        if i in at:
            route["label"] = list(at[i][0])
        drawn.append({"fromSide": SIDES[start], "toSide": SIDES[end], "route": route})
    return bad, boxes, frames, drawn, routes.work


def grown(route: dict, old: dict, new: dict) -> dict:
    """The route after one of its boxes became taller or shorter, at its bottom."""
    before, after = corner(old), corner(new)
    ends = [end for end in ("from", "to") if route[end] == before]
    points = [list(point) for point in route["points"]]
    for end in ends:
        at = points[0 if end == "from" else -1]
        if at[1] == before[1] + before[3]:
            at[1] = after[1] + after[3]
    return {**route, "points": points, **dict.fromkeys(ends, after)}


def reach(route: dict) -> Box:
    """The box around a whole path."""
    across, down = zip(*route["points"], strict=True)
    return as_box((min(across), min(down)), (max(across), max(down)))


def corner(box: dict) -> list[int]:
    """A box as a route keeps it: the browser drops the route when one of its boxes is different."""
    return [round(box[key]) for key in ("x", "y", "width", "height")]


def arrange(
    sizes: dict[str, Box],
    areas: dict[str, str],
    shapes: dict[str, str],
    links: list[tuple[str, str, str]],
) -> tuple[dict[str, Box], dict[str, Box], list[dict]]:
    """The boxes of the parts, by id, the frames of the areas, by name, and for each link (from,
    to, label) the sides and the path of its arrow."""
    ends = [(a, b) for a, b, _ in links]
    places = Places(sizes, areas, ends)
    places.improve()
    known = [n for n, (a, b) in enumerate(ends) if a != b and a in sizes and b in sizes]
    labels = [links[n][2] for n in known]
    wide = max((size_of(label)[0] for label in labels if label), default=0)
    # More room, until each arrow has a path and each label a place.
    best, work = None, 0
    for more in range(5):
        across = max(6, -(-wide // STEP) + 3) + 2 * more
        result = draw(places, areas, shapes, labels, across * STEP, (2 + more) * STEP)
        if best is None or result[0] < best[0]:
            best = result
        work += result[4]
        if not best[0] or work > ROUTE_WORK:
            break
    _, boxes, frames, drawn, _ = best
    arrows: list[dict] = [{} for _ in links]
    for n, arrow in zip(known, drawn, strict=True):
        arrows[n] = arrow
    return boxes, frames, arrows
