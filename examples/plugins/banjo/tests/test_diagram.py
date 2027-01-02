"""The architecture diagram: the map, its layout, and the tickets on it."""

import asyncio

import pytest
from banjo_bench import PARTS, add_files, by_hand, drawing, owner, tree_of

LINKS = [
    {"from": "app", "to": "nest", "label": "shows"},
    {"from": "nest", "to": "store", "label": "saves", "dashed": True},
]


def test_the_diagram_shows_the_tickets_in_work(board, github):
    """The diagram marks the parts that a ticket touches, in the color of its column, and drops the
    ticket when it is done. Before the agent changed a file, the paths in the issue count.

    By hand: ask to map the architecture, start an issue, and keep the canvas open."""
    from open_webui.models.users import Users

    add_files(board, "src/app.ts", "src/nest/owl.ts", "src/store.ts", "README.md")
    board.make()
    parts = [{**PARTS[0], "paths": ["src/"]}, *PARTS[1:]]
    answer = board.step("map_architecture", parts=parts, connections=LINKS)
    assert answer["files_of_no_part"] == ["README.md"], answer
    nodes, edges = drawing(board)
    assert nodes["part-store"]["shape"] == "cylinder"
    assert nodes["area-0"]["label"] == "Browser"
    assert len(edges) == 2 and not any(id.startswith("ticket-") for id in nodes)

    github.add(1, "HANG", "ready-for-agent", body="Fix `src/nest/owl.ts`, please.")
    github.add(2, "Not started", "ready-for-agent", body="src/store.ts")
    board.sync(work=True)
    board.step("sync_board")
    nodes, edges = drawing(board)
    assert nodes["ticket-1"]["ref"] == {"type": "task", "id": board.cards()[1].id}
    assert nodes["part-nest"]["text"] == "Nest\n▶ #1 in progress"
    assert nodes["part-nest"]["color"] == nodes["ticket-1"]["color"] == "3"
    # The card is in the list next to the legend, and no line runs from it over the diagram.
    assert nodes["ticket-1"]["x"] > nodes["legend"]["x"] and len(edges) == 2
    assert "ticket-2" not in nodes and "color" not in nodes["part-store"]

    # The files that its worktree really changed win over the ones that the issue names.
    tree = tree_of(board, 1)
    (tree / "src/store.ts").write_text("changed")
    (tree / "src/new.ts").write_text("new")
    run = type(board.owui.tool("banjo").instance).start_issue.__globals__
    card = board.cards()[1].id

    async def look():
        user = await Users.get_user_by_id(board.ada.id)
        [found] = await run["load_boards"](user.id)
        await run["note_files"](user, found, 1, card)

    board.owui.run(look())
    nodes, _ = drawing(board)
    assert all("#1 in progress" in nodes[id]["text"] for id in ("part-app", "part-store"))
    assert nodes["part-nest"]["text"] == "Nest" and "color" not in nodes["part-nest"]

    board.step("stop_issue", issue=1)
    board.until(1, "ready-for-human")
    board.step("sync_board")
    nodes, _ = drawing(board)
    assert nodes["part-store"]["text"] == "Scores\n✋ #1 needs you: failure"
    assert nodes["part-store"]["color"] == "1"

    github.issues[1] |= {"state": "CLOSED", "state_reason": "COMPLETED"}
    board.step("sync_board")
    nodes, edges = drawing(board)
    assert not any(id.startswith("ticket-") for id in [*nodes, *edges])
    assert nodes["part-store"]["text"] == "Scores" and "color" not in nodes["part-store"]


def test_a_path_can_have_brackets(board):
    """In Next.js, the file of a page with a variable in its address has brackets in its name.

    By hand: map a repository with pages/[id].tsx."""
    add_files(board, "pages/[id].tsx", "pages/i.tsx", "pages/[club]/index.tsx")
    parts = [
        {"id": "page", "name": "Page", "paths": ["pages/[id].tsx"]},
        {"id": "club", "name": "Club", "paths": ["pages/[club]/"]},
    ]
    assert board.create(parts=parts)["files_of_no_part"] == ["pages/i.tsx"]


@pytest.mark.parametrize("wrong", [False, True])
def test_the_work_on_a_ticket_changes_the_diagram(board, github, wrong):
    """The agent of a ticket gets the diagram, and says which parts it added. They are on the canvas
    before the merge, with the ticket on them. What a person drew stays. A mistake in it stops
    nothing, and the status tells it.

    By hand: let an agent work an issue that adds a module, and look at the canvas."""
    add_files(board, "src/nest/owl.ts", "src/store.ts")
    parts = [PARTS[1], PARTS[2]]
    board.create(parts=parts, connections=[LINKS[1]])
    mine = {"id": "mine", "text": "Mine", "x": -500, "y": 0, "width": 100, "height": 40}
    arrow = {"id": "my-arrow", "fromNode": "mine", "toNode": "part-nest"}
    by_hand(board, {"action": "add_node", "node": mine}, {"action": "add_edge", "edge": arrow})
    github.add(1, "ARCHITECT" + " WRONG" * wrong, "ready-for-agent")
    board.sync(work=True)
    kept = board.until(1, "in-review").data["banjo"]
    board.owui.run(asyncio.sleep(0.3))
    prompt = (tree_of(board, 1) / "work.txt").read_text()
    assert '"src/nest/"' in prompt and '"saves"' in prompt
    nodes, edges = drawing(board)
    assert "mine" in nodes and "my-arrow" in edges
    assert ("part-work" in nodes) != wrong
    status = board.step("board_status")[0]
    if wrong:
        assert "nowhere/" in kept["map_problem"] and "1" in status["not_on_the_canvas"]
        return
    assert "not_on_the_canvas" not in status
    assert nodes["part-work"]["text"] == "Work log\n👁 #1 in review"  # its checks did not run yet
    [number] = github.pulls
    github.check(number, "test")
    board.step("follow_pull_requests")
    nodes, edges = drawing(board)
    assert nodes["part-work"]["text"] == "Work log\n✋ #1 needs you: review"
    ends = {(e["fromNode"], e["toNode"]): e.get("label") for e in edges.values()}
    assert ends["part-nest", "part-work"] == "writes"
    assert ends["part-nest", "part-store"] == "saves"


def test_a_chat_can_update_the_diagram(board, github):
    """The folder's instructions tell each chat in it to keep the diagram true, beside the user's
    own instructions. A chat changes only what is different, also for files that are not committed.

    By hand: write instructions for the folder, sync, and read them again. Then change the code in a
    chat of the folder."""
    from open_webui.models.folders import Folders, FolderUpdateForm

    add_files(board, "src/nest/owl.ts", "src/store.ts")
    made = board.create(parts=PARTS[1:], connections=[LINKS[1]])
    id = made["folder"].split("/")[-1]

    def instructions():
        folder = board.owui.run(Folders.get_folder_by_id(id))
        return folder.data["system_prompt"]

    assert (
        "update_architecture" in instructions() and made["canvas"].split("/")[-1] in instructions()
    )
    form = FolderUpdateForm(data={"system_prompt": "Hoot."})
    board.owui.run(Folders.update_folder_by_id_and_user_id(id, board.ada.id, form))
    board.step("sync_board")
    board.step("sync_board")
    assert instructions().startswith("Hoot.\n\n<banjo>")
    assert instructions().count("<banjo>") == 1

    (board.checkout / "src/moon.ts").write_text("x")  # not committed
    moon = {"id": "moon", "name": "Moon", "paths": ["src/moon.ts"], "area": "Sky"}
    arrow = {"from": "moon", "to": "nest", "label": "lights"}
    answer = board.step("update_architecture", parts=[moon], connections=[arrow], remove=["store"])
    assert answer["canvas"] == made["canvas"], answer
    nodes, edges = drawing(board)
    assert {n for n in nodes if n.startswith("part-")} == {"part-moon", "part-nest"}
    assert [e["label"] for e in edges.values()] == ["lights"]
    read = board.step("read_architecture")
    assert [part["id"] for part in read["parts"]] == ["nest", "moon"]
    assert read["connections"] == [{**arrow, "dashed": False}]
    assert (
        "mars/" in board.step("update_architecture", parts=[{**moon, "paths": ["mars/"]}])["error"]
    )
    assert "what changed" in board.step("update_architecture")["error"]


def lines_of(route) -> list[dict]:
    """The stretches of an arrow's path, as thin boxes. The first and the last are at its parts."""
    points = route["points"]
    return [
        {"x": min(a[0], b[0]), "y": min(a[1], b[1])}
        | {"width": abs(a[0] - b[0]) or 1, "height": abs(a[1] - b[1]) or 1}
        for a, b in zip(points, points[1:], strict=False)
    ]


def check_tidy(nodes, edges, overlap, size_of) -> None:
    """Nothing on the diagram hides something else."""
    frames = [node for id, node in nodes.items() if id.startswith("area-")]
    boxes = {id: node for id, node in nodes.items() if not id.startswith("area-")}
    for some in (frames, list(boxes.values())):
        assert not [1 for i, a in enumerate(some) for b in some[:i] if overlap(a, b)]

    labels, stretches = [], []
    for edge in edges.values():
        route = edge["route"]
        for end, key in (("fromNode", "from"), ("toNode", "to")):
            box = nodes[edge[end]]
            # The browser only uses the path when the boxes are as it knows them.
            assert route[key] == [box[k] for k in ("x", "y", "width", "height")]
            x, y = route["points"][0 if end == "fromNode" else -1]
            across = x in (box["x"], box["x"] + box["width"]) and 0 < y - box["y"] < box["height"]
            down = y in (box["y"], box["y"] + box["height"]) and 0 < x - box["x"] < box["width"]
            assert across or down
        lines = lines_of(route)
        ends = (edge["fromNode"], edge["toNode"])
        for id, box in boxes.items():
            inner = lines[1:-1] if id in ends else lines
            assert not any(overlap(line, box) for line in inner), (ends, id)
        # Two arrows can cross, but not run over each other.
        for old in stretches:
            for a in lines:
                for b in old:
                    same = (a["width"] == 1) == (b["width"] == 1)
                    assert not (same and overlap(a, b)), ends
        stretches.append(lines)
        if edge.get("label"):
            (x, y), (wide, tall) = route["label"], size_of(edge["label"])
            labels.append({"x": x - wide / 2, "y": y - tall / 2, "width": wide, "height": tall})
            assert not any(overlap(labels[-1], box) for box in boxes.values()), edge["label"]
    assert not [1 for i, a in enumerate(labels) for b in labels[:i] if overlap(a, b)]
    for i, label in enumerate(labels):
        mine = [n for n, edge in enumerate(edges.values()) if edge.get("label")][i]
        others = [line for n, lines in enumerate(stretches) if n != mine for line in lines]
        assert not any(overlap(label, line) for line in others)


def test_the_diagram_is_tidy(board, github):
    """No frame lies over another one, and no box over a box. The arrows go around the parts and not
    over each other, and each label has a place of its own. The cards of the tickets are in a list
    under it, also with long titles. A diagram from an older version is arranged again, once.

    By hand: map a repository with several areas, and open the canvas."""
    from open_webui.models.canvases import Canvases
    from open_webui.utils.canvases import write_canvas

    files = [f"src/{area}/{n}.ts" for area in ("a", "b", "c") for n in range(6)]
    add_files(board, *files)
    board.make()
    parts = [
        {"id": f"{area}{n}", "name": f"Part {area}{n}", "paths": [f"src/{area}/{n}.ts"]}
        | {"area": area, "about": "Does one thing for the people who use it"}
        for area in ("a", "b", "c")
        for n in range(6)
    ]
    links = [{"from": f"{x}0", "to": f"{x}{n}"} for x in ("a", "b", "c") for n in range(1, 6)]
    links += [{"from": "a1", "to": "b3"}, {"from": "b3", "to": "c0"}, {"from": "c1", "to": "a2"}]
    links = [{**link, "label": "sends the new orders to"} for link in links]
    board.step("map_architecture", parts=parts, connections=links)
    for n in range(1, 5):
        body = "src/a/3.ts" if n < 4 else "src/c/2.ts and src/b/5.ts"
        github.add(n, "A long title " * 8, "ready-for-human", body=body)
    board.step("sync_board")
    names = type(board.owui.tool("banjo").instance).start_issue.__globals__
    for card in board.cards().values():
        note = names["note"](
            board.owui.run(owner(board)), card.id, worked=True, error="It stopped."
        )
        board.owui.run(note)

    def check():
        board.step("sync_board")
        nodes, edges = drawing(board)
        assert not any("layout" in node for node in nodes.values())
        assert sum(id.startswith("area-") for id in nodes) == 3
        assert sum(id.startswith("ticket-") for id in nodes) == 4
        assert len(edges) == len(links)
        check_tidy(nodes, edges, names["overlap"], names["size_of"])
        lowest = max(n["y"] + n["height"] for id, n in nodes.items() if id.startswith("area-"))
        assert all(n["y"] > lowest for id, n in nodes.items() if id.startswith("ticket-"))
        assert nodes["part-a3"]["text"].endswith("✋ #1, #2 +1 needs you: failure")
        return nodes

    nodes = check()
    [canvas] = board.owui.run(Canvases.search_canvases(board.ada.id, {})).items
    mess = [
        {"action": "update", "id": id, "changes": {"x": 0, "y": 0}}
        for id in nodes
        if id.startswith(("part-", "area-"))
    ]
    # An older version had a line from a card to each of its parts.
    line = {"id": "ticket-1-a3", "fromNode": "ticket-1", "toNode": "part-a3", "dashed": True}
    mess.append({"action": "add_edge", "edge": line})
    board.owui.run(write_canvas(canvas.id, mess, board.ada.id))
    folder = canvas.folder_id
    board.owui.run(names["change_board"](board.ada.id, folder, layout=0))
    tidy = check()
    # The cards' own old places are free: arranged again, it is the same.
    board.owui.run(names["change_board"](board.ada.id, folder, layout=0))
    again = check()
    assert all((again[id]["x"], again[id]["y"]) == (tidy[id]["x"], tidy[id]["y"]) for id in tidy)
    # What a person moves afterwards stays there.
    mine = {"action": "update", "id": "part-a0", "changes": {"x": -900, "y": -900}}
    board.owui.run(write_canvas(canvas.id, [mine], board.ada.id))
    board.step("sync_board")
    assert drawing(board)[0]["part-a0"]["x"] == -900


def test_the_arrows_stay_on_a_part_that_grows(board, github):
    """A part has room for one line about its tickets. With tickets in two states it becomes taller,
    and its arrows still go around everything. Without tickets, all is as before.

    By hand: have a ticket in review and one that needs a person, both for the same part."""
    add_files(board, "src/a.ts", "src/b.ts", "src/c.ts")
    parts = [
        {"id": id, "name": f"Part {id}", "about": "Does one thing", "paths": [f"src/{id}.ts"]}
        for id in "abc"
    ]
    links = [{"from": "a", "to": "b", "label": "asks"}, {"from": "b", "to": "c", "label": "tells"}]
    links += [{"from": "c", "to": "a", "label": "answers"}]
    board.create(parts=parts, connections=links)
    names = type(board.owui.tool("banjo").instance).start_issue.__globals__
    before = drawing(board)
    github.add(1, "One", "ready-for-human", body="src/b.ts")
    github.add(2, "Two", "in-review", body="src/b.ts")
    github.add(3, "Three", "in-progress", body="src/b.ts")
    board.step("sync_board")
    for card in board.cards().values():
        note = names["note"](board.owui.run(owner(board)), card.id, chat="c")
        board.owui.run(note)

    async def redraw():
        user = await owner(board)
        [found] = await names["load_boards"](user.id)
        await names["redraw"](user, found.folder_id)

    board.owui.run(redraw())
    nodes, edges = drawing(board)
    assert nodes["part-b"]["height"] > before[0]["part-b"]["height"], nodes["part-b"]
    check_tidy(nodes, edges, names["overlap"], names["size_of"])
    for number in (1, 2, 3):
        github.issues[number] |= {"state": "CLOSED", "state_reason": "COMPLETED"}
    board.step("sync_board")
    nodes, edges = drawing(board)
    assert nodes["part-b"]["height"] == before[0]["part-b"]["height"]
    assert [e["route"] for e in edges.values()] == [e["route"] for e in before[1].values()]


def test_a_map_that_is_hard_to_read_gets_advice(board):
    """The answer to a map says what makes it hard to read for somebody who does not write code, and
    says nothing about one that is clear.

    By hand: ask to map a repository with 20 parts, and look at the answer of the tool."""
    add_files(board, *(f"src/{n}.ts" for n in range(16)))
    poor = [{"id": f"p{n}", "name": f"src/{n}.ts", "paths": [f"src/{n}.ts"]} for n in range(16)]
    links = [{"from": "p0", "to": f"p{n}"} for n in range(1, 15)]
    links += [{"from": f"p{n}", "to": f"p{n + 1}", "label": "x " * 20} for n in range(1, 12)]
    said = "\n".join(board.create(parts=poor, connections=links)["make_it_clearer"])
    for problem in (
        *("16 parts", "25 arrows", "`about`", "look like code", "have no label", "too long"),
        "No arrow touches these. Connect them, or join them with a part: src/15.ts.",
    ):
        assert problem in said, said
    clear = [
        {"id": "shop", "name": "Shop", "about": "Sells the seeds", "paths": ["src/"]},
        {"id": "bank", "name": "Bank", "about": "Takes the money", "shape": "cloud"},
    ]
    arrow = {"from": "shop", "to": "bank", "label": "asks for the money"}
    answer = board.step("map_architecture", parts=clear, connections=[arrow])
    assert "make_it_clearer" not in answer and "error" not in answer, answer
    assert drawing(board)[0]["part-shop"]["text"] == "Shop\nSells the seeds"
    assert board.step("read_architecture")["parts"][0]["about"] == "Sells the seeds"


def test_the_name_of_an_outside_service_does_not_look_like_code(board):
    """The names of outside services are right as they are, also inside the name of another part.
    Names from the code still get the advice.

    By hand: ask to map a repository with GitHub as a `cloud` part, and with the parts "GitHub sync"
    and "OrderRepo". Open the answer of the tool: only "OrderRepo" looks like code."""
    board.create()

    def advice(*names):
        # "Git" and "Order" are also the start of other names, and must not hide those.
        clouds = [
            {"id": f"cloud{n}", "name": name, "about": "Helps from outside", "shape": "cloud"}
            for n, name in enumerate(("Git", "GitHub", "Open WebUI", "Order"))
        ]
        parts = [
            {"id": f"p{n}", "name": name, "about": "Does one thing", "shape": "rectangle"}
            for n, name in enumerate(names)
        ]
        ids = [part["id"] for part in clouds + parts]
        links = [{"from": a, "to": b, "label": "asks"} for a, b in zip(ids, ids[1:], strict=False)]
        answer = board.step("map_architecture", parts=clouds + parts, connections=links)
        assert "error" not in answer, answer
        return answer.get("make_it_clearer", [])

    assert advice() == []
    assert advice("GitHub sync", "Chats of Open WebUI") == []
    code = ["OrderRepo", "src/orders", "order_history", "orders.py", "GitHubSync", "GitHub.ts"]
    assert advice("GitHub sync", *code) == [
        f"These names look like code. Say what the part is: {', '.join(code)}."
    ]


def test_a_map_that_does_not_fit_the_repository_is_refused(board, github):
    """Paths that fit no file, and arrows to nowhere, go back to the model. A new map replaces the
    old one, and what people drew stays.

    By hand: ask to map a folder that is not there."""
    from open_webui.models.canvases import Canvases
    from open_webui.utils.canvases import write_canvas

    add_files(board, "src/nest/owl.ts", "src/store.ts", "work.txt")
    board.make()
    wrong = [{"id": "x", "name": "X", "paths": ["lib/"]}]
    assert "lib/" in board.step("map_architecture", parts=wrong, connections=[])["error"]
    arrow = [{"from": "app", "to": "moon"}]
    assert "moon" in board.step("map_architecture", parts=PARTS, connections=arrow)["error"]
    first = board.step("map_architecture", parts=PARTS, connections=LINKS)["canvas"]
    mine = {"action": "add_node", "node": {"id": "mine", "text": "Remember this"}}
    board.owui.run(write_canvas(first.split("/")[-1], [mine], board.ada.id))
    assert board.step("map_architecture", parts=PARTS[:1], connections=[])["canvas"] == first
    nodes, edges = drawing(board)
    assert set(nodes) == {"mine", "part-app", "area-0", "legend"} and not edges
    assert board.owui.run(Canvases.search_canvases(board.ada.id, {})).total == 1


def test_a_board_comes_with_its_diagram(board, github):
    """The setup draws the architecture on a canvas in the board's folder. A map that is missing or
    wrong is refused before anything is made. The status says when the canvas is gone.

    By hand: make a board, and open the canvas in its folder. Delete it, and ask for the status."""
    from open_webui.models.canvases import Canvases

    def canvases():
        return board.owui.run(Canvases.search_canvases(board.ada.id, {})).items

    wrong = [{"id": "x", "name": "X", "paths": ["nowhere/"]}]
    assert "nowhere/" in board.create(parts=wrong)["error"]
    assert "parts" in board.create(parts=[])["error"]
    assert not canvases() and not board.step("board_status")
    made = board.create()
    [canvas] = canvases()
    assert made["canvas"] == f"/canvases/{canvas.id}"
    assert made["folder"] == f"/folders/{canvas.folder_id}"
    assert "part-all" in drawing(board)[0]
    assert board.step("board_status")[0]["canvas"] == made["canvas"]
    board.owui.run(Canvases.delete_canvas_by_id(canvas.id))
    assert "map_architecture" in board.step("board_status")[0]["canvas_missing"]
