"""What the live tests and the screenshots of Banjo share: the scripted machine (machine/)
connected to Open-WebUI, and the board as a person makes and uses it in the browser."""

from __future__ import annotations

import json
import re
import shlex
import time

from owpp.live import send, url
from owpp.live.client import Api, account

REPO = "ada/owl-post"
CHECKOUT = "/home/user/code/owl-post"
MODEL = "banjo-assistant"
MACHINE = {
    "id": "box",
    "name": "Workstation",
    "url": "http://machine:8000",
    "key": "machine-key",
    "config": {"access_grants": []},  # for admins only: no other test's page shows it
}
VALVES = "/api/v1/functions/id/banjo/valves"
SETTINGS = "/api/v1/auths/admin/config"
MACHINES = "/api/v1/configs/machines"


def inside(page, name: str):
    """What an artifact's page or widget shows: Open-WebUI puts it in a frame in a frame. Another tab of
    Open-WebUI can have the same one, out of sight."""
    return page.frame_locator(f'iframe[title="{name}"]:visible').frame_locator("iframe")


class Stage:
    """The admin's Open-WebUI with the machine, and with Tasks and comments on, which are off by
    default. `with Stage() as stage` puts all of it back at the end."""

    def __init__(self):
        self.api = Api(account("ADMIN")["token"])
        self.folder = ""

    def __enter__(self) -> Stage:
        self.before = (
            self.ask("GET", MACHINES),
            self.ask("GET", SETTINGS),
            self.ask("GET", VALVES),
        )
        self.ask("POST", MACHINES, {"MACHINE_CONNECTIONS": [MACHINE]})
        on = {"ENABLE_TASKS": True, "ENABLE_COMMENTS": True}
        self.ask("POST", SETTINGS, {**self.before[1], **on})
        # An ordinary model with the tool on. A coding agent would do the same with the same tool.
        assistant = {"id": MODEL, "base_model_id": "screenshot-model", "name": "Assistant"}
        assistant |= {"meta": {"toolIds": ["banjo"]}, "params": {"function_calling": "native"}}
        self.ask("POST", "/api/v1/models/create", assistant)
        self.run("rm", "-f", "/tmp/hold")
        self.run("python3", "/machine/github.py", "reset")
        return self

    def __exit__(self, *_) -> None:
        machines, settings, valves = self.before
        self.run("rm", "-f", "/tmp/hold")
        self.ask("POST", f"{VALVES}/update", valves or {})
        if self.folder:
            self.ask("DELETE", f"/api/v1/folders/{self.folder}?delete_contents=true")
        self.ask("POST", "/api/v1/models/model/delete", {"id": MODEL})
        home = {"homeWidgets": None, "artifactTools": None}  # null resets a setting
        self.ask("POST", "/api/v1/users/user/settings/update", {"ui": home})
        self.ask("POST", SETTINGS, settings)
        self.ask("POST", MACHINES, machines)

    def ask(self, method: str, path: str, body=None):
        status, answer = self.api(method, path, body)
        assert status == 200, f"{method} {path}: {answer}"
        return answer

    # The machine, and GitHub

    def run(self, *command: str) -> str:
        """What a command prints on the machine."""
        done = self.ask(
            "POST", "/api/v1/machines/box/execute?wait=60", {"command": shlex.join(command)}
        )
        output = "".join(part["data"] for part in done["output"])
        assert done["exit_code"] == 0, output
        return output

    def git(self, *arguments: str) -> str:
        """Git in the checkout, without a pager: the machine runs commands in a terminal."""
        return self.run("git", "--no-pager", "-C", CHECKOUT, *arguments)

    @property
    def github(self) -> dict:
        """What the stand-in for GitHub has: its issues, comments and pull requests, by number."""
        return json.loads(self.on_github("state"))

    def on_github(self, *command: str) -> str:
        """What another person does on GitHub's pages: `say` or `merge` (machine/github.py)."""
        return self.run("python3", "/machine/github.py", *command)

    def hold(self) -> None:
        """The agent waits before it ends, until `release`."""
        self.run("touch", "/tmp/hold")

    def release(self) -> None:
        self.run("rm", "-f", "/tmp/hold")

    # The board

    def valves(self, **changes) -> None:
        """Save the valves. The schedule also runs at once when they change."""
        self.ask("POST", f"{VALVES}/update", {**(self.ask("GET", VALVES) or {}), **changes})

    def sync(self) -> None:
        """Do not wait for the schedule: a change of a valve makes it run."""
        minutes = (self.ask("GET", VALVES) or {}).get("MAX_RUN_MINUTES", 120)
        self.valves(MAX_RUN_MINUTES=119 if minutes == 120 else 120)

    def cards(self) -> dict[int, dict]:
        """The cards of the board, by the number of their issue. A new card has none for a moment."""
        tasks = self.ask("GET", f"/api/v1/tasks/?folder_id={self.folder}")["tasks"]
        kept = [((t["data"] or {}).get("banjo") or {}, t) for t in tasks]
        return {data["issue"]: task for data, task in kept if data.get("issue")}

    def wait(self, check, what: str, seconds: float = 30):
        """The first true answer of `check()`."""
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if found := check():
                return found
            time.sleep(0.3)
        columns = {number: card["status"] for number, card in self.cards().items()}
        raise AssertionError(f"{what}: the cards are in {columns}")

    def wait_for(self, number: int, column: str) -> dict:
        """The card, once it is in the column."""

        def there():
            card = self.cards().get(number)
            return card if card and card["status"] == column else None

        return self.wait(there, f"#{number} never came to {column}")

    # The pages

    def ask_for_a_board(self, page) -> None:
        """Type /banjo in a new chat on the machine, and send the filled-in prompt. The model
        finds the repository and asks whether to go on."""
        page.goto(f"{url()}/?models={MODEL}")
        machine = page.get_by_role("button", name=re.compile("^(Machine|Workstation)$"))
        machine.wait_for()
        if machine.get_attribute("aria-label") == "Machine":  # else the page remembered it
            machine.click()
            page.get_by_text("Workstation").first.click()
        page.locator("#chat-input").click()
        page.keyboard.type("/banjo")
        page.locator("button", has_text="Banjo: set up").first.click()
        page.get_by_placeholder("a name, owner/name, or empty to choose").fill("owl-post")
        page.get_by_role("button", name="Save").click()
        page.locator("#send-message-button").click()
        page.get_by_text("Shall I make the board?").wait_for(timeout=60_000)

    def say_yes(self, page) -> None:
        send(page, "Yes, make the board")
        page.get_by_text("The board is ready").wait_for(timeout=60_000)
        folders = self.ask("GET", "/api/v1/folders/")
        self.folder = next(f["id"] for f in folders if f["name"] == REPO)

    def open_board(self, page) -> None:
        page.goto(f"{url()}/folders/{self.folder}")
        page.locator("#chat-panel-main-chat").click()  # it opens on the tab that was last used
        page.get_by_role("tab", name="Tasks", exact=True).click()
        page.get_by_role("button", name="Display options").click()
        page.get_by_text("Board", exact=True).click()
        page.keyboard.press("Escape")
        page.get_by_text("Layout", exact=True).wait_for(state="detached")
        page.get_by_text("#8 Import the sightings of the bird club", exact=True).wait_for()

    def add_to_home(self, page, name: str) -> None:
        """Open one of Banjo's lists, such as "Banjo: triage", let it read the tasks, and put its
        widget on Home."""
        page.goto(f"{url()}/library/artifacts")
        page.get_by_role("link", name=name, exact=True).click()
        page.get_by_role("button", name="Allow", exact=True).click()
        inside(page, name).locator(".task").first.wait_for()
        page.get_by_role("button", name="More").first.click()
        page.get_by_role("menuitem", name="Add to Home").click()
        page.get_by_role("menuitem", name="Add to Home").wait_for(state="detached")

    def new_card(self, page, title: str, text: str) -> None:
        """Fill in the dialog for a new card, on the board that is open."""
        page.get_by_role("button", name="New task").click()
        page.locator("#task-title").fill(title)
        page.locator("#task-new-description").click()
        page.keyboard.type(text)

    def open_card(self, page, number: int) -> None:
        page.goto(f"{url()}/tasks/{self.cards()[number]['id']}")

    def comment(self, page, text: str) -> None:
        """Write a comment on the card that is open."""
        page.get_by_role("textbox", name="Add a comment…").click()
        page.keyboard.type(text)
        page.keyboard.press("ControlOrMeta+Enter")

    def open_prepared_chat(self, page, number: int) -> None:
        """The chat of a card in which the user starts the agent, with WORK_ISSUES off."""

        def there():
            return self.cards()[number]["data"]["banjo"].get("chat")

        page.goto(f"{url()}/c/{self.wait(there, f'#{number} got no chat')}")
        page.get_by_text("I have not started").wait_for()

    def canvas(self) -> dict:
        """The diagram of the architecture, in the board's folder."""
        path = f"/api/v1/canvases/search?folder_id={self.folder}"
        return self.ask("GET", path)["items"][0]

    def marked(self, text: str) -> bool:
        """The diagram says this on one of its parts."""
        return text in str(self.ask("GET", f"/api/v1/canvases/{self.canvas()['id']}"))

    def drag(self, page, title: str, column: str) -> None:
        """Drag a card to a column with the mouse, as a person does."""
        card = page.get_by_text(title, exact=True).bounding_box()
        head = page.get_by_text(column, exact=True).first.bounding_box()
        page.mouse.move(card["x"] + 20, card["y"] + 8)
        page.mouse.down()
        page.mouse.move(card["x"] + 60, card["y"] + 20, steps=5)
        page.mouse.move(head["x"] + 5, head["y"] + 60, steps=15)
        page.wait_for_timeout(300)
        page.mouse.up()
