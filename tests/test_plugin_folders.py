"""A plugin's code split into the folders shared/ and events/ (docs/bundling.md): what the bundler
makes of it, what it refuses, what `owpp check` warns about, and how the files are imported in
tests."""

from __future__ import annotations

import re
import sys

import pytest
from conftest import embedded, write_tree

from owpp.bundle import file_libraries, load_function_files
from owpp.check import check_bundle
from owpp.errors import OwppError
from owpp.lint import lint_plugin
from owpp.testing import Harness, plugin_source

FILES = {
    "plugin.yaml": "function:\n  title: Owls\ninclude: [events]\ntool:\n  id: owls\n",
    "shared/names.py": 'import logging\n\nlog = logging.getLogger(__name__)\nNEST = "nest"\n',
    "shared/board.py": (
        "import logging\n\nfrom shared.names import NEST\n\nlog = logging.getLogger(__name__)\n"
        "SEEN = []\n\n\ndef see(what):\n    log.debug(what)\n    SEEN.append(f'{NEST}: {what}')\n"
    ),
    "shared/tool_only.py": "def hoot():\n    return 'hoot'\n",
    "events/cards.py": (
        "from owpp.lib import PluginEvents, on\n\nfrom shared.board import see\n\n\n"
        "class Cards(PluginEvents):\n"
        "    @on('task.updated')\n    async def card_changed(self):\n        see('card')\n"
    ),
    "events/comments.py": (
        "from owpp.lib import PluginEvents, on\n\nfrom shared.board import see\n\n\n"
        "class Comments(PluginEvents):\n"
        "    @on('comment.created')\n    async def written(self):\n        see('comment')\n"
    ),
    "function.py": (
        "from events.cards import Cards\nfrom events.comments import Comments\n\n\n"
        "class Event(Cards, Comments):\n    pass\n"
    ),
    "tool.py": (
        "from shared.names import NEST\nfrom shared.tool_only import hoot\n\n\n"
        "class Tools:\n    async def call(self) -> str:\n"
        '        """Hoot."""\n        return NEST + hoot()\n'
    ),
}


@pytest.fixture
def plugin(tmp_path):
    def make(changes: dict[str, str | None] | None = None):
        files = {**FILES, **(changes or {})}
        write_tree(tmp_path / "owls", {k: v for k, v in files.items() if v is not None})
        return tmp_path / "owls"

    make.folder = lambda changes=None: make(changes).parent  # the plugins folder
    return make


def test_each_file_goes_above_the_files_that_import_it(plugin):
    """Once, in the order in which Python would run them, with the imports of each other gone."""
    (fn,) = load_function_files(plugin.folder())
    marks = [line for line in fn.content.splitlines() if re.match("# ---- .*[.]py ----$", line)]
    assert marks == [
        "# ---- shared/names.py ----",
        "# ---- shared/board.py ----",
        "# ---- events/cards.py ----",
        "# ---- events/comments.py ----",
        "# ---- function.py ----",
    ]
    assert fn.content.index("class Comments") < fn.content.index("class Event:")
    assert "from shared" not in fn.content and "from events" not in fn.content
    assert check_bundle(fn.content) is None


def test_a_bundle_has_only_the_files_that_it_needs(plugin):
    """The tool's code is not in the function, and the handlers are not in the tool."""
    (fn,) = load_function_files(plugin.folder())
    tool = embedded(fn.content)["tools"][0]["content"]
    assert "def hoot" in tool and "def see" not in tool and "class Cards" not in tool
    code = [line for line in fn.content.splitlines() if "def hoot" in line]
    assert all("class Tools" in line for line in code)  # only in the tool that it carries


def test_the_handlers_of_every_file_run(plugin):
    """In the real Open-WebUI: an event reaches the handler in its own file."""
    with Harness() as owui:
        loaded = owui.load(plugin())
        for name in ("task.updated", "comment.created", "user.updated"):
            owui.run(loaded.instance.event({"subject": {"id": "x"}}, __event_name__=name))
        seen = loaded.instance.card_changed.__func__.__globals__["SEEN"]
        assert seen == ["nest: card", "nest: comment"]


@pytest.mark.parametrize(
    ("changes", "says"),
    [
        (
            {"shared/names.py": "from shared.board import see\nNEST = see\n"},
            r"circle: shared/names\.py -> shared/board\.py -> shared/names\.py",
        ),
        (
            {"events/comments.py": "class Comments:\n    pass\n\n\ndef Cards():\n    pass\n"},
            r"comments\.py:5: Cards is defined in events/cards\.py and bound here too",
        ),
        (
            {
                "events/cards.py": "from json import loads as go\n\nclass Cards:\n    x = go\n",
                "events/comments.py": "class Comments:\n    pass\n\ndef go():\n    pass\n",
            },
            r"comments\.py:4: go is imported in events/cards\.py and bound here too",
        ),
        (
            {"events/comments.py": "from pickle import loads\nclass Comments:\n    x = loads\n"}
            | {"events/cards.py": "from json import loads\nclass Cards:\n    x = loads\n"},
            r"loads is pickle\.loads here, and json\.loads in events/cards\.py",
        ),
        (
            {"events/cards.py": "class Cards:\n    x = NEST\n"},
            r"cards\.py:2: NEST is shared/names\.py's, .*`from shared\.names import NEST`",
        ),
        ({"tool.py": "from events.cards import Cards\n"}, r"tool\.py cannot import from it"),
        (
            {"shared/names.py": "from events.cards import Cards\nNEST = 1\n"},
            r"only into the function's",
        ),
        (
            {"shared/names.py": "from function import Event\nNEST = 1\n"},
            r"function\.py is bundled below",
        ),
        ({"function.py": "from events import cards\n"}, r"`from events\.cards import NAME`"),
        ({"function.py": "from events import Cards\n"}, r"`from events\.<file> import Cards`"),
        ({"function.py": "import events.cards\n"}, r"write `from events\.cards import NAME`"),
        ({"function.py": "from events.owls import X\n"}, r"the plugin has no events/owls\.py"),
        ({"function.py": "from events.cards import X\n"}, r"X is not defined in events/cards\.py"),
        (
            {"events/cards.py": "from .x import X\nclass Cards:\n    x = X\n"},
            r"`from events\.<file> import",
        ),
        ({"shared.py": "X = 1\n"}, r"both shared\.py and shared/"),
        ({"shared/deep/x.py": "X = 1\n"}, r"shared/ cannot have folders in it"),
        ({"events/on-card.py": "X = 1\n"}, r"on-card is not a name that Python can import"),
        ({"shared/__init__.py": "X = 1\n"}, r"does not run an __init__\.py"),
    ],
)
def test_what_would_go_wrong_in_the_bundle_is_refused(plugin, changes, says):
    """Each of these would leave a name undefined, or silently replace one."""
    with pytest.raises(OwppError, match=says):
        load_function_files(plugin.folder(changes))


def test_files_may_import_the_same_things(plugin):
    """The same import in two files is the same object, and so is the same logger. An empty
    __init__.py does no harm."""
    cards = "import os.path\nfrom typing import Callable\n\nclass Cards:\n    x = (os, Callable)\n"
    comments = "import os\nfrom collections.abc import Callable\n\nclass Comments:\n    x = (os, Callable)\n"
    changes = {"events/cards.py": cards, "events/comments.py": comments}
    (fn,) = load_function_files(plugin.folder({**changes, "events/__init__.py": ""}))
    assert check_bundle(fn.content) is None


def test_another_module_called_events_can_be_imported(plugin):
    """Without a folder events/, the name is not the plugin's."""
    changes = {name: None for name in FILES if name.startswith("events/")}
    code = "from events import EventEmitter\n\n\nclass Event:\n    x = EventEmitter\n"
    (fn,) = load_function_files(plugin.folder({**changes, "function.py": code}))
    assert "from events import EventEmitter" in fn.content


def test_a_single_shared_py_goes_with_events(plugin):
    changes = {name: None for name in FILES if name.startswith("shared/")}
    changes |= {
        "shared.py": "def see(what):\n    return what\n\ndef hoot():\n    return 1\n\nNEST = ''\n",
        "tool.py": FILES["tool.py"]
        .replace("shared.names", "shared")
        .replace("shared.tool_only", "shared"),
        "events/cards.py": FILES["events/cards.py"].replace("shared.board", "shared"),
        "events/comments.py": FILES["events/comments.py"].replace("shared.board", "shared"),
    }
    (fn,) = load_function_files(plugin.folder(changes))
    assert fn.content.index("def see") < fn.content.index("class Cards")


def test_check_warns_about_a_file_that_nothing_imports(plugin):
    """Its handlers would never run, and nothing else would say so."""
    path = plugin({"events/lost.py": "class Lost:\n    pass\n", "shared/old.py": "X = 1\n"})
    assert [str(f) for f in lint_plugin(path, "owls")] == [
        "owls/shared/old.py:1: no file of the plugin imports it, so it is not in the bundle",
        "owls/events/lost.py:1: no file of the plugin imports it, so it is not in the bundle: "
        "add its class to the bases in function.py",
    ]


def test_check_reads_every_file(plugin):
    """What `owpp check` says about function.py, it says about the files of the folders too."""
    future = "from __future__ import annotations\n"
    on = "def on(x):\n    return x\n\n\nclass Cards:\n    pass\n"
    found = lint_plugin(plugin({"events/cards.py": on}), "owls")
    assert [f.file for f in found] == ["owls/events/cards.py"]
    assert "events library's" in found[0].message
    found = lint_plugin(plugin({"events/cards.py": future + FILES["events/cards.py"]}), "owls")
    assert "owls/function.py" in [f.file for f in found]


def test_each_file_knows_its_libraries(plugin):
    libraries = file_libraries(plugin())
    assert "events" in libraries["events/cards.py"] and "events" in libraries["shared/names.py"]
    assert "events" not in libraries["tool.py"]


def test_plugin_source_imports_the_files_as_modules(plugin):
    """As an editor reads them. The function and the tool each have copies of their own, and
    nothing stays in sys.modules under the names that every plugin has."""
    src = plugin_source(plugin())
    assert src.shared.board.NEST == "nest"
    assert src.events.cards.see is src.shared.board.see
    assert issubclass(src.function.Event, src.events.comments.Comments)
    assert src.tool_shared.tool_only.hoot() == "hoot"
    assert src.tool_shared.names is not src.shared.names
    assert not {"shared", "shared.board", "events", "events.cards"} & set(sys.modules)
