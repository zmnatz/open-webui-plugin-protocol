"""Prompts and workspace models: `prompts/<command>.md` and `models:`, bundled into the function,
and installed, updated and removed by its runtime on the real Open-WebUI (the test harness)."""

from __future__ import annotations

import ast
import functools
import logging
import sys
from dataclasses import replace
from pathlib import Path

import pytest
from conftest import embedded

from owpp import envtemplate, models
from owpp.build import Build
from owpp.bundle import bundle_function, env_references, function_file
from owpp.check import check_bundle, check_plugins
from owpp.deploy import (
    Choices,
    Instance,
    Result,
    missing_models_warning,
    required_plugins_warning,
    run_deploy,
)
from owpp.errors import OwppError
from owpp.importer import import_code
from owpp.manifest import read_manifest
from owpp.openwebui import HttpResponse
from owpp.runtime import plugin_runtime
from owpp.sources import Sources
from owpp.testing import Harness
from owpp.testing.harness import BASE_URL

TOOL = '''
class Tools:
    async def draw(self, what: str) -> str:
        """Draw something.
        :param what: what to draw
        """
        return what
'''
SKILL = "---\nname: {0}\ndescription: How to {0}\n---\n\nDo {0}.\n"
SYSTEM = "You draw diagrams.\n"
PUBLIC = [{"principal_type": "user", "principal_id": "*", "permission": "read"}]


def write(root: Path, plugin_id: str, manifest: str, files: dict[str, str] | None = None) -> Path:
    folder = root / plugin_id
    for path, text in {"plugin.yaml": manifest, **(files or {})}.items():
        target = folder / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    return folder


def helper(root: Path, settings: str = "", files: dict[str, str] | None = None) -> Path:
    """A plugin `helper` with one model, `diagrams`. `settings` are more of its keys, as YAML."""
    return write(
        root,
        "helper",
        "function:\n  title: Helper\nmodels:\n  diagrams:\n    name: Diagrams\n"
        + "".join(f"    {line}\n" for line in settings.splitlines()),
        {"models/diagrams.md": SYSTEM, **(files or {})},
    )


def drawing(root: Path, extra: str = "", skill: bool = True) -> Path:
    """Another plugin, `drawing`: a tool `draw_tool` and a skill `sketching`."""
    return write(
        root,
        "drawing",
        f"function:\n  title: Drawing\ntool:\n  id: draw_tool\n  title: Draw\n{extra}",
        {
            "tool.py": TOOL,
            **({"skills/sketching/SKILL.md": SKILL.format("sketch")} if skill else {}),
        },
    )


def edit(owui: Harness, model_id: str, **changes) -> None:
    """An admin saved the model in Workspace > Models, as the editor sends it: the whole model."""
    model = owui.models[model_id]
    form = {
        "id": model.id,
        "name": model.name,
        "base_model_id": model.base_model_id,
        "params": model.params.model_dump(),
        "meta": model.meta.model_dump(),
        "is_active": model.is_active,
    }
    for key, value in changes.items():
        form[key] = {**form[key], **value} if isinstance(form[key], dict) else value
    status, body = owui.api.request("POST", "/api/v1/models/model/update", form)
    assert status == 200, body


def meta(owui: Harness, key: str, model_id: str = "diagrams"):
    return owui.models[model_id].meta.model_dump().get(key)


def refresh(owui: Harness, function_id: str = "helper") -> None:
    """What the runtime does every few minutes."""
    state = sys.modules[f"_plugin_runtime_{function_id}"]
    owui.run(owui.functions and state.sink.handle_event(None, {"event": "model.available"}))


@pytest.fixture
def owui():
    with Harness() as h:
        h.serve_model("gpt-5")
        h.serve_model("acme.claude-sonnet-5")
        yield h


# ---- bundling ------------------------------------------------------------------------


class TestBundle:
    def test_a_model_is_embedded_with_its_instructions(self, tmp_path):
        (model,) = embedded(
            bundle_function(
                helper(
                    tmp_path,
                    "description: Draws\naccess: public\nbase: {prefer: gpt-*, needs: [vision]}\n"
                    "params: {temperature: 0.2}\ntags: [art]\nsuggestions: [Draw a cat]",
                )
            )
        )["models"]
        assert model["params"] == {"temperature": 0.2, "system": "You draw diagrams."}
        assert model["base"] == {"prefer": ["gpt-*"], "needs": ["vision"], "required": False}
        assert model["uses"] == [{"plugin": "self", "required": False}]
        assert model["meta"]["suggestion_prompts"] == [{"title": ["", ""], "content": "Draw a cat"}]

    def test_a_prompt_is_a_file_with_optional_front_matter(self, tmp_path):
        files = {
            "prompts/plain.md": "Say hi\n",
            "prompts/full.md": "---\nname: Full\ntags: [a]\naccess: public\n---\n\nHello {{NAME}}\n",
        }
        folder = write(tmp_path, "demo", "function:\n  title: Demo\n", files)
        full, plain = embedded(bundle_function(folder))["prompts"]
        assert plain == {
            "id": "plain",
            "name": "plain",
            "tags": [],
            "access": "private",
            "content": "Say hi",
        }
        assert (full["name"], full["tags"], full["access"]) == ("Full", ["a"], "public")
        assert full["content"] == "Hello {{NAME}}"

    @pytest.mark.parametrize(
        "settings, error",
        [
            ("colour: red", "unknown key colour"),
            ("base_model_id: gpt-5", "cannot name its base model"),
            ("base: {like: gpt}", "unknown key like"),
            ("base: {required: maybe}", "must be true or false"),
            ("uses: drawing", "must be a list"),
            ("uses: [Not-an-id]", "is not a plugin id"),
            ("uses: [drawing, drawing]", "names drawing twice"),
            ("uses: [{plugin: drawing, tool: x}]", "unknown key tool"),
            ("knowledge: ['kb-${ID}']", "must be the whole entry"),
            ("knowledge: ['${1}']", "is not a template"),
            ("params: {system: Hi}", "goes in models/diagrams.md"),
            ("access: everyone", "access must be public or private"),
        ],
    )
    def test_a_wrong_model_is_refused(self, tmp_path, settings, error):
        with pytest.raises(OwppError, match=error):
            bundle_function(helper(tmp_path, settings))

    def test_instructions_without_a_model_are_refused(self, tmp_path):
        with pytest.raises(OwppError, match=r"models/other.md has no model other"):
            bundle_function(helper(tmp_path, files={"models/other.md": "x"}))

    def test_two_models_with_the_same_valves_are_refused(self, tmp_path):
        folder = write(tmp_path, "demo", "function: {title: D}\nmodels: {a-b: {}, a_b: {}}\n")
        with pytest.raises(OwppError, match="the same valves"):
            bundle_function(folder)

    @pytest.mark.parametrize(
        "function",
        [
            None,
            "class Filter:\n    pass\n",
            "from pydantic import BaseModel, Field\n\n\nclass Filter:\n"
            "    class Valves(BaseModel):\n        X: str = Field(default='', description='x')\n",
            "from pydantic import BaseModel, Field\n\n\nclass Filter:\n    pass\n",
        ],
    )
    def test_the_bundle_has_the_models_valves_and_compiles(self, tmp_path, function):
        folder = helper(tmp_path, files={"function.py": function} if function else None)
        code = bundle_function(folder)
        assert check_bundle(code) is None
        if function != "class Filter:\n    pass\n":  # no pydantic to declare them with
            assert "MODEL_BASE_DIAGRAMS" in code and "MODEL_KNOWLEDGE_DIAGRAMS" in code
            ast.parse(code)

    def test_the_bundler_and_the_runtime_name_the_valves_alike(self):
        assert models.base_valve("a-b_c") == plugin_runtime._plugin_base_valve("a-b_c")
        assert models.knowledge_valve("a-b_c") == plugin_runtime._plugin_knowledge_valve("a-b_c")

    def test_the_variables_of_knowledge_are_listed(self, tmp_path):
        folder = helper(tmp_path, "knowledge: ['${KB_DOCS}', '${KB_MORE:-x}']")
        assert env_references(folder) == [("KB_DOCS", None), ("KB_MORE", "x")]
        assert envtemplate.TEMPLATE.fullmatch("${KB_DOCS}")


def test_owpp_import_brings_prompts_and_models_back(tmp_path):
    settings = (
        "description: 'Draws: things'\naccess: public\nbase: {prefer: [gpt-*], required: true}\n"
        "uses:\n  - self\n  - {plugin: drawing, tools: [draw_tool], required: true}\n"
        "knowledge: [kb1, '${KB}', '${KB2:-x}']\nparams: {temperature: 0.2}\n"
        "capabilities: {vision: true}\ntags: [art]\nsuggestions: [Draw a cat]"
    )
    files = {"prompts/hi.md": "---\nname: 'Hi: you'\ntags: [a]\naccess: public\n---\nHello\n"}
    content = bundle_function(helper(tmp_path / "src", settings, files))
    imported = import_code(tmp_path / "plugins", content, "helper", "test")
    assert (imported.folder / "models/diagrams.md").read_text() == "You draw diagrams."
    assert read_manifest(imported.folder)["models"]["diagrams"]["knowledge"][1] == "${KB}"
    with Sources() as sources:
        assert bundle_function(sources.resolve(imported.folder)) == content


def test_check_notes_a_public_model_with_a_private_tool(tmp_path):
    helper(tmp_path, "access: public\nuses: [drawing]")
    drawing(tmp_path)
    notes = [f.message for f in check_plugins(tmp_path) if f.kind == "note"]
    assert any("model diagrams is public, but its tool draw_tool is not" in n for n in notes)
    assert any("skill sketching is not" in n for n in notes)


# ---- prompts on Open-WebUI --------------------------------------------------------------


def prompts(owui: Harness) -> dict:
    from open_webui.models.prompts import Prompts

    return {p.command: p for p in owui.run(Prompts.get_prompts())}


def with_prompts(root: Path, **texts: str) -> Path:
    files = {f"prompts/{name}.md": text for name, text in texts.items()}
    return write(root, "demo", "function:\n  title: Demo\n", files)


def test_prompts_are_installed_updated_and_removed(tmp_path, owui):
    public = "---\nname: Greet\naccess: public\n---\nHello\n"
    owui.load(with_prompts(tmp_path, greet=public, old="Old"))
    assert prompts(owui)["greet"].name == "Greet"
    (grant,) = prompts(owui)["greet"].access_grants
    assert (grant.principal_type, grant.principal_id) == ("user", "*")
    assert not prompts(owui)["old"].access_grants
    before = prompts(owui)["greet"]
    owui.set_valves("demo", SHARE_WITH_ADMINS=True)
    assert prompts(owui)["greet"].version_id == before.version_id
    assert [g.principal_id for g in prompts(owui)["old"].access_grants] == [owui.admin.id]
    owui.update("demo", with_prompts(tmp_path / "v2", greet=public.replace("Hello", "Hey")))
    assert prompts(owui)["greet"].content == "Hey" and "old" not in prompts(owui)
    assert prompts(owui)["greet"].access_grants, "an update keeps who may read it"
    owui.set_valves("demo", INSTALL_PROMPTS=False)
    assert "greet" not in prompts(owui)
    owui.set_valves("demo", INSTALL_PROMPTS=True)
    assert "greet" in prompts(owui)
    owui.disable("demo")
    assert "greet" not in prompts(owui)


def test_a_prompt_someone_made_is_left_alone(tmp_path, owui, caplog):
    form = {"command": "greet", "name": "Mine", "content": "Mine"}
    assert owui.api.request("POST", "/api/v1/prompts/create", form)[0] == 200
    with caplog.at_level(logging.WARNING):
        owui.load(with_prompts(tmp_path, greet="Hello"))
    assert "prompt /greet exists and is not this plugin's" in caplog.text
    owui.disable("demo")
    assert prompts(owui)["greet"].content == "Mine"


def test_a_prompt_changed_in_open_webui_is_put_back_with_a_warning(tmp_path, owui, caplog):
    owui.load(with_prompts(tmp_path, greet="Hello"))
    prompt = prompts(owui)["greet"]
    form = {"command": "greet", "name": "greet", "content": "Edited"}
    status, body = owui.api.request("POST", f"/api/v1/prompts/id/{prompt.id}/update", form)
    assert status == 200, body
    with caplog.at_level(logging.WARNING):
        owui.set_valves("demo", ACCESS_GROUPS="")
    assert prompts(owui)["greet"].content == "Hello"
    assert "prompt /greet was changed in Open-WebUI" in caplog.text


# ---- models: the base ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "base, default, expected",
    [
        ("{prefer: [nothing-*, claude-sonnet-*, gpt-*]}", None, "acme.claude-sonnet-5"),
        ("{prefer: [GPT-*]}", None, "gpt-5"),
        ("{prefer: [nothing-*]}", "gone,gpt-5", "gpt-5"),
        ("{prefer: [nothing-*]}", None, None),
        ("{prefer: [nothing-*], required: true}", "gpt-5", None),
        ("{}", "gpt-5", "gpt-5"),
    ],
)
def test_the_base_is_the_first_preferred_model_else_the_default(
    tmp_path, owui, caplog, base, default, expected
):
    owui.config["ui.default_models"] = default
    with caplog.at_level(logging.WARNING):
        owui.load(helper(tmp_path, f"base: {base}"))
    if expected is None:
        assert "diagrams" not in owui.models
        assert "no base model fits" in caplog.text and "MODEL_BASE_DIAGRAMS" in caplog.text
    else:
        model = owui.models["diagrams"]
        assert model.base_model_id == expected
        assert model.params.model_dump()["system"] == "You draw diagrams."


def test_a_base_that_cannot_do_what_the_model_needs_is_passed_over(tmp_path, owui):
    owui.add_model("gpt-5")
    edit(owui, "gpt-5", meta={"capabilities": {"vision": False}})
    owui.load(helper(tmp_path, "base: {prefer: [gpt-*, claude-*], needs: [vision]}"))
    assert owui.models["diagrams"].base_model_id == "acme.claude-sonnet-5"


@pytest.mark.parametrize("change", [{"is_active": False}, {"meta": {"hidden": True}}])
def test_a_base_that_is_off_or_hidden_is_passed_over(tmp_path, owui, change):
    owui.add_model("gpt-5")
    edit(owui, "gpt-5", **change)
    owui.load(helper(tmp_path, "base: {prefer: [gpt-*, claude-*]}"))
    assert owui.models["diagrams"].base_model_id == "acme.claude-sonnet-5"


def test_the_valve_chooses_the_base_and_lists_the_models(tmp_path, owui):
    owui.load(helper(tmp_path, "base: {required: true}"))
    assert "diagrams" not in owui.models
    status, spec = owui.api.request("GET", "/api/v1/functions/id/helper/valves/spec")
    assert status == 200
    choice = spec["properties"]["MODEL_BASE_DIAGRAMS"]["input"]
    assert choice["type"] == "select"
    values = [o["value"] for o in choice["options"]]
    assert values[0] == "" and {"gpt-5", "acme.claude-sonnet-5"} <= set(values)
    owui.set_valves("helper", MODEL_BASE_DIAGRAMS="gpt-5")
    assert owui.models["diagrams"].base_model_id == "gpt-5"
    owui.set_valves("helper", MODEL_BASE_DIAGRAMS="acme.claude-sonnet-5")
    assert owui.models["diagrams"].base_model_id == "acme.claude-sonnet-5"
    # Another workspace model is not a base.
    spec = owui.api.request("GET", "/api/v1/functions/id/helper/valves/spec")[1]
    options = spec["properties"]["MODEL_BASE_DIAGRAMS"]["input"]["options"]
    assert "diagrams" not in [o["value"] for o in options]


def test_a_picked_base_stays(tmp_path, owui, caplog):
    """A base chosen in the model editor stays, and so does one whose provider is gone."""
    owui.load(helper(tmp_path, "base: {prefer: [gpt-*]}"))
    edit(owui, "diagrams", base_model_id="acme.claude-sonnet-5")
    owui.update("helper", helper(tmp_path / "v2", "description: New\nbase: {prefer: [gpt-*]}"))
    assert owui.models["diagrams"].base_model_id == "acme.claude-sonnet-5"
    assert meta(owui, "description") == "New"
    del owui.app.state.MODELS["acme.claude-sonnet-5"]
    with caplog.at_level(logging.WARNING):
        refresh(owui)
        refresh(owui)
    assert owui.models["diagrams"].base_model_id == "acme.claude-sonnet-5"
    assert caplog.text.count("is not available now; kept") == 1, "said once, not at every look"


def test_models_wait_for_the_providers_after_a_restart(tmp_path, owui, monkeypatch, caplog):
    """No page has asked for the models yet: the runtime asks the providers. When they give
    none, that is not "no model fits", and the next look finds them."""
    import open_webui.utils.models as listing

    listed = dict(owui.app.state.MODELS)
    owui.app.state.MODELS.clear()
    real = listing.get_all_base_models

    async def down(request, user=None):
        return []

    monkeypatch.setattr(listing, "get_all_base_models", down)
    with caplog.at_level(logging.WARNING):
        owui.load(helper(tmp_path, "base: {prefer: [gpt-*]}"))
    assert "diagrams" not in owui.models and "lists no models yet" in caplog.text
    monkeypatch.setattr(listing, "get_all_base_models", real)
    refresh(owui)
    assert listed and owui.models["diagrams"].base_model_id == "gpt-5"


def test_a_chat_with_the_model_uses_its_base_and_instructions(tmp_path, owui):
    owui.load(drawing(tmp_path, "  access: public\n", skill=False))
    owui.add_model("gpt-5")  # public
    owui.load(helper(tmp_path, "access: public\nbase: {prefer: [gpt-*]}\nuses: [drawing]"))
    owui.run(owui._rt.refresh_models())
    owui.send(owui.add_user("Ada"), "A cat", model="diagrams")
    request = owui.completions[-1]
    assert request["model"] == "gpt-5"
    assert "You draw diagrams." in str(request["messages"][0]["content"])


# ---- models: who owns what --------------------------------------------------------------------


def test_the_plugin_owns_its_part_and_the_admin_the_rest(tmp_path, owui, caplog):
    settings = "params: {temperature: 0.2, top_p: 0.5}\ncapabilities: {vision: true}\ntags: [art]\n"
    settings += "base: {prefer: [gpt-*]}"
    owui.load(helper(tmp_path, settings))
    edit(
        owui,
        "diagrams",
        name="Renamed",
        params={"system": "Changed", "max_tokens": 9},
        meta={
            "tags": [{"name": "art"}, {"name": "ours"}],
            "toolIds": ["my_tool"],
            "capabilities": {"vision": False, "usage": True},
        },
        is_active=False,
    )
    with caplog.at_level(logging.WARNING):
        owui.update(
            "helper",
            helper(tmp_path / "v2", settings.replace(", top_p: 0.5", "").replace("[art]", "[new]")),
        )
    model = owui.models["diagrams"]
    params = model.params.model_dump()
    assert (model.name, params["system"]) == ("Diagrams", "You draw diagrams.")
    assert params["max_tokens"] == 9 and params["temperature"] == 0.2
    assert "top_p" not in params, "what the plugin set and no longer does goes"
    assert [t["name"] for t in meta(owui, "tags")] == ["ours", "new"]
    assert meta(owui, "toolIds") == ["my_tool"]
    assert meta(owui, "capabilities") == {"vision": True, "usage": True}
    assert not model.is_active, "the admin's switch"
    assert "model 'diagrams' was changed in Open-WebUI" in caplog.text


def test_an_unchanged_model_is_not_written_again(tmp_path, owui, caplog):
    owui.load(helper(tmp_path, "base: {prefer: [gpt-*]}\ntags: [a]\nknowledge: [none]"))
    before = owui.models["diagrams"]
    with caplog.at_level(logging.INFO):
        refresh(owui)
        owui.set_valves("helper", ACCESS_GROUPS="")
    after = owui.models["diagrams"]
    assert (after.version_id, after.updated_at) == (before.version_id, before.updated_at)
    assert "updated model" not in caplog.text


def test_a_model_someone_made_is_left_alone(tmp_path, owui, caplog):
    form = {"id": "diagrams", "name": "Mine", "base_model_id": "gpt-5", "meta": {}, "params": {}}
    assert owui.api.request("POST", "/api/v1/models/create", form)[0] == 200
    with caplog.at_level(logging.WARNING):
        owui.load(helper(tmp_path, "base: {prefer: [gpt-*]}"))
    assert "a model with this id exists and is not this plugin's" in caplog.text
    owui.disable("helper")
    assert owui.models["diagrams"].name == "Mine"


def test_a_model_with_a_providers_id_is_not_installed(tmp_path, owui, caplog):
    owui.serve_model("diagrams")
    with caplog.at_level(logging.WARNING):
        owui.load(helper(tmp_path, "base: {prefer: [gpt-*]}"))
    assert "diagrams" not in owui.models
    assert "a provider has a model with this id" in caplog.text


def test_models_come_and_go_with_the_function(tmp_path, owui):
    folder = helper(tmp_path, "base: {prefer: [gpt-*]}")
    owui.load(folder)
    owui.disable("helper")
    assert "diagrams" not in owui.models
    owui.enable("helper")
    assert "diagrams" in owui.models
    owui.set_valves("helper", INSTALL_MODELS=False)
    assert "diagrams" not in owui.models
    owui.set_valves("helper", INSTALL_MODELS=True)
    v2 = write(
        tmp_path / "v2",
        "helper",
        "function: {title: H}\nmodels: {other: {base: {prefer: gpt-*}}}\n",
    )
    owui.update("helper", v2)
    assert "other" in owui.models and "diagrams" not in owui.models
    owui.delete("helper")
    assert "other" not in owui.models


@pytest.mark.parametrize("bypass", [False, True])
def test_a_base_that_users_cannot_reach_is_said(tmp_path, owui, caplog, monkeypatch, bypass):
    """Not when Open-WebUI lets every user use every model."""
    import open_webui.env

    monkeypatch.setattr(open_webui.env, "BYPASS_MODEL_ACCESS_CONTROL", bypass)
    with caplog.at_level(logging.WARNING):
        owui.load(helper(tmp_path, "access: public\nbase: {prefer: [gpt-*]}"))
    assert ("not its base model 'gpt-5'" in caplog.text) is not bypass


def test_access_is_given_once_and_groups_are_added(tmp_path, owui):
    owui.load(helper(tmp_path, "access: public\nbase: {prefer: [gpt-*]}"))
    grants = [(g.principal_type, g.principal_id) for g in owui.models["diagrams"].access_grants]
    assert grants == [("user", "*")]
    assert "gpt-5" not in owui.models, "nobody's access to the base is widened"
    owui.set_valves("helper", SHARE_WITH_ADMINS=True, INSTALL_MODELS=True)
    assert len(owui.models["diagrams"].access_grants) == 1


# ---- models: what they use ------------------------------------------------------------------------

USES = "base: {prefer: [gpt-*]}\nuses: [self, drawing]"


@pytest.mark.parametrize("first", ["helper", "drawing"])
def test_a_model_gets_another_plugins_items_whichever_comes_first(tmp_path, owui, first):
    folders = {"helper": helper(tmp_path, USES), "drawing": drawing(tmp_path)}
    owui.load(folders.pop(first))
    owui.load(*folders.values())
    assert meta(owui, "toolIds") == ["draw_tool"] and meta(owui, "skillIds") == ["sketching"]
    assert not meta(owui, "filterIds"), "a global filter runs for every model already"


def test_the_references_follow_the_other_plugin(tmp_path, owui):
    owui.load(drawing(tmp_path))
    owui.load(helper(tmp_path, USES))
    edit(owui, "diagrams", meta={"toolIds": ["draw_tool", "my_tool"]})
    owui.disable("drawing")
    assert meta(owui, "toolIds") == ["my_tool"] and meta(owui, "skillIds") == []
    owui.enable("drawing")
    assert meta(owui, "toolIds") == ["my_tool", "draw_tool"]
    owui.update("drawing", drawing(tmp_path / "v2", "x-note: v2\n", skill=False))
    owui.set_valves("drawing", INSTALL_TOOLS=False)
    assert meta(owui, "toolIds") == ["my_tool"]
    owui.set_valves("drawing", INSTALL_TOOLS=True)
    owui.delete("drawing")
    assert meta(owui, "toolIds") == ["my_tool"]


def test_a_tool_an_admin_had_added_stays_theirs(tmp_path, owui):
    """The admin attached the tool before the plugin asked for it: it is not the plugin's to
    remove."""
    owui.load(drawing(tmp_path))
    owui.load(helper(tmp_path, "base: {prefer: [gpt-*]}"))
    edit(owui, "diagrams", meta={"toolIds": ["draw_tool"]})
    owui.update("helper", helper(tmp_path / "v2", USES))
    owui.update("helper", helper(tmp_path / "v3", "base: {prefer: [gpt-*]}\nuses: []"))
    assert meta(owui, "toolIds") == ["draw_tool"]


def test_uses_can_name_some_items(tmp_path, owui):
    owui.load(drawing(tmp_path))
    owui.load(
        helper(tmp_path, "base: {prefer: gpt-*}\nuses: [{plugin: drawing, skills: [sketching]}]")
    )
    assert meta(owui, "skillIds") == ["sketching"] and not meta(owui, "toolIds")


def test_a_model_uses_its_own_plugin_by_default(tmp_path, owui):
    folder = helper(tmp_path, "base: {prefer: gpt-*}", {"tool.py": TOOL})
    manifest = folder / "plugin.yaml"
    manifest.write_text(manifest.read_text() + "tool: {id: own_tool, title: Own}\n")
    owui.load(folder)
    assert meta(owui, "toolIds") == ["own_tool"]


@pytest.mark.parametrize("kind, key", [("Filter", "filterIds"), ("Action", "actionIds")])
def test_a_filter_or_action_that_is_not_global_is_attached(tmp_path, owui, kind, key):
    code = f"class {kind}:\n    pass\n"
    manifest = "function:\n  title: Extra\n  global: false\n"
    owui.load(helper(tmp_path, "base: {prefer: gpt-*}\nuses: [extra]"))
    owui.load(write(tmp_path, "extra", manifest, {"function.py": code}))
    refresh(owui)
    assert meta(owui, key) == ["extra"]
    owui.disable("extra")
    assert meta(owui, key) == []


REQUIRED = "base: {prefer: [gpt-*]}\nuses: [{plugin: drawing, tools: [draw_tool], required: true}]"


def test_a_model_waits_for_a_plugin_it_requires(tmp_path, owui, caplog):
    with caplog.at_level(logging.WARNING):
        owui.load(helper(tmp_path, REQUIRED))
    assert "diagrams" not in owui.models
    assert (
        "not installed until what it requires is there (drawing: tool 'draw_tool')" in caplog.text
    )
    owui.load(drawing(tmp_path))
    assert meta(owui, "toolIds") == ["draw_tool"]


def test_a_model_is_off_while_what_it_requires_is_gone(tmp_path, owui):
    """Switched off, not removed, so its base, its access and what an admin added stay."""
    owui.load(drawing(tmp_path))
    owui.load(helper(tmp_path, REQUIRED))
    edit(owui, "diagrams", base_model_id="acme.claude-sonnet-5")
    owui.disable("drawing")
    assert not owui.models["diagrams"].is_active
    refresh(owui)
    owui.enable("drawing")
    model = owui.models["diagrams"]
    assert model.is_active and model.base_model_id == "acme.claude-sonnet-5"
    # One that the admin switched off does not come back on by itself.
    edit(owui, "diagrams", is_active=False)
    owui.disable("drawing")
    owui.enable("drawing")
    assert not owui.models["diagrams"].is_active


def test_two_plugins_can_use_each_other(tmp_path, owui):
    folder = drawing(tmp_path, "models:\n  artist: {base: {prefer: gpt-*}, uses: [helper]}\n")
    owui.load(folder)
    owui.load(helper(tmp_path, USES))
    assert meta(owui, "toolIds") == ["draw_tool"] and "artist" in owui.models


def test_a_plugin_that_does_not_say_it_synced_is_found_at_the_next_look(tmp_path, owui):
    """A plugin that an older owpp built, or one another worker installed, tells nothing."""
    owui.load(helper(tmp_path, USES))
    sys.modules["_plugin_runtime_helper"].peer_synced = None
    owui.load(drawing(tmp_path))
    refresh(owui)
    assert meta(owui, "toolIds") == ["draw_tool"]


def test_deploy_warns_about_a_required_plugin_that_is_not_there(tmp_path, owui):
    folder = helper(tmp_path, REQUIRED)
    instance = Instance(base_url=BASE_URL, fetch=owui._fetch, api_key=owui.admin.token)
    with Sources() as sources:
        build = Build([function_file(folder, sources)], complete=False)
    assert "`helper` requires `drawing`" in required_plugins_warning(instance, build)
    owui.load(drawing(tmp_path))
    assert required_plugins_warning(instance, build) is None


def deployed(owui, folder) -> tuple[Instance, Build, list[Result]]:
    """What `run_deploy` gives the warning about missing models, for a loaded plugin."""
    instance = Instance(base_url=BASE_URL, fetch=owui._fetch, api_key=owui.admin.token)
    with Sources() as sources:
        build = Build([function_file(folder, sources)], complete=False)
    return instance, build, [Result("helper", "helper/", "created")]


def test_deploy_warns_about_a_model_that_was_not_installed(tmp_path, owui):
    """No base model fits. The warning names the model and its valve, and goes when an admin
    chooses a base there. It also stays away when the admin turned the models off, and for a
    plugin that the deploy left at its live version."""
    folder = helper(tmp_path, "base: {prefer: nothing-*}")
    owui.load(folder)
    instance, build, results = deployed(owui, folder)
    text = missing_models_warning(instance, build, results, seconds=0)
    assert "model `diagrams` (plugin `helper`, valve `MODEL_BASE_DIAGRAMS`)" in text
    kept = [Result("helper", "helper/", "kept", kept=True)]
    assert missing_models_warning(instance, build, kept, seconds=0) is None
    owui.set_valves("helper", INSTALL_MODELS=False)
    assert missing_models_warning(instance, build, results, seconds=0) is None
    owui.set_valves("helper", INSTALL_MODELS=True, MODEL_BASE_DIAGRAMS="gpt-5")
    assert missing_models_warning(instance, build, results, seconds=0) is None


def test_deploy_waits_for_a_model_that_is_still_being_installed(tmp_path, owui):
    folder = helper(tmp_path, "base: {prefer: nothing-*}")
    owui.load(folder)
    slept = []

    def sleep(seconds):
        slept.append(seconds)
        owui.set_valves("helper", MODEL_BASE_DIAGRAMS="gpt-5")

    assert missing_models_warning(*deployed(owui, folder), sleep=sleep) is None
    assert len(slept) == 1


def test_an_instance_that_cannot_be_read_gives_no_warning(tmp_path, owui):
    """The plugins are deployed by then: a server error must not fail the deploy, or say that a
    model is missing."""
    folder = helper(tmp_path, "base: {prefer: nothing-*}")
    owui.load(folder)
    instance, build, results = deployed(owui, folder)

    def failing(part):
        def fetch(method, url, headers=None, body=None):
            if part in url:
                return HttpResponse(500, "")
            return owui._fetch(method, url, headers, body)

        return replace(instance, fetch=fetch)

    for part in ("/models/model", "/functions/list"):
        assert missing_models_warning(failing(part), build, results, seconds=0) is None


def test_the_deploy_report_has_the_warning(tmp_path, owui, capsys, monkeypatch):
    """A deploy says it, and still succeeds. A dry run installs nothing, so it does not."""
    at_once = functools.partial(missing_models_warning, seconds=0)
    monkeypatch.setattr("owpp.deploy.missing_models_warning", at_once)
    helper(tmp_path, "base: {prefer: nothing-*}")
    instance = Instance(base_url=BASE_URL, fetch=owui._fetch, api_key=owui.admin.token)
    for dry_run in (True, False):
        with Sources() as sources:
            choices = Choices(dir=tmp_path, sources=sources, dry_run=dry_run)
            assert run_deploy(instance, choices, env={}) == 0
        assert ("Warning: not installed: model `diagrams`" in capsys.readouterr().out) != dry_run


# ---- models: knowledge ------------------------------------------------------------------------------


def knowledge_base(owui: Harness, name: str) -> str:
    form = {"name": name, "description": f"About {name}"}
    status, body = owui.api.request("POST", "/api/v1/knowledge/create", form)
    assert status == 200, body
    return body["id"]


def test_knowledge_bases_are_added_by_id(tmp_path, owui, monkeypatch, caplog):
    """From plugin.yaml, from the environment (the variable that oikb's config can use too), and
    from the valve. The ones an admin added stay."""
    docs, wiki, extra, own = (knowledge_base(owui, n) for n in ("Docs", "Wiki", "Extra", "Own"))
    monkeypatch.setenv("KB_WIKI_ID", wiki)
    settings = f"base: {{prefer: gpt-*}}\nknowledge: [{docs}, '${{KB_WIKI_ID}}', '${{KB_UNSET}}']"
    with caplog.at_level(logging.WARNING):
        owui.load(helper(tmp_path, settings))
    assert [k["id"] for k in meta(owui, "knowledge")] == [docs, wiki]
    assert meta(owui, "knowledge")[0] == {
        "id": docs,
        "name": "Docs",
        "description": "About Docs",
        "type": "collection",
    }
    assert "the environment does not set KB_UNSET" in caplog.text
    owui.set_valves("helper", MODEL_KNOWLEDGE_DIAGRAMS=f" {extra}, ")
    entries = [*meta(owui, "knowledge"), {"id": own, "name": "Own", "type": "collection"}]
    edit(owui, "diagrams", meta={"knowledge": entries})
    owui.set_valves("helper", MODEL_KNOWLEDGE_DIAGRAMS="")
    assert [k["id"] for k in meta(owui, "knowledge")] == [docs, wiki, own]


def publish(owui: Harness, knowledge_id: str) -> None:
    path = f"/api/v1/knowledge/{knowledge_id}/access/update"
    status, body = owui.api.request("POST", path, {"access_grants": PUBLIC})
    assert status == 200, body


def attached(owui) -> list[str]:
    return [k["id"] for k in meta(owui, "knowledge") or []]


def test_a_knowledge_base_can_be_given_by_name(tmp_path, owui, monkeypatch):
    """In plugin.yaml, in the environment and in the valve. An id still works beside it."""
    docs, wiki, extra = (knowledge_base(owui, n) for n in ("Our Docs", "Wiki", "Extra"))
    monkeypatch.setenv("KB_WIKI", "Wiki")
    owui.load(helper(tmp_path, "base: {prefer: gpt-*}\nknowledge: [Our Docs, '${KB_WIKI}']"))
    assert attached(owui) == [docs, wiki]
    owui.set_valves("helper", MODEL_KNOWLEDGE_DIAGRAMS=f"Extra, {docs}")
    assert attached(owui) == [docs, wiki, extra]


def test_of_knowledge_bases_with_one_name_the_public_one_wins(tmp_path, owui, caplog):
    """With several and no single public one, none is attached, and the log names their ids."""
    first, second = knowledge_base(owui, "Docs"), knowledge_base(owui, "Docs")
    with caplog.at_level(logging.WARNING):
        owui.load(helper(tmp_path, "base: {prefer: gpt-*}\nknowledge: [Docs]"))
    assert attached(owui) == []
    assert "2 knowledge bases have the name 'Docs'" in caplog.text
    assert first in caplog.text and second in caplog.text
    publish(owui, second)
    assert attached(owui) == [second]
    publish(owui, first)
    assert attached(owui) == []


def test_a_users_private_knowledge_base_is_not_found_by_name(tmp_path, owui, caplog):
    """Else a public model would show it to everyone."""
    from open_webui.models.knowledge import KnowledgeForm, Knowledges

    ada = owui.add_user("Ada Lovelace")
    form = KnowledgeForm(name="Diary", description="Mine")
    diary = owui.run(Knowledges.insert_new_knowledge(ada.id, form)).id
    with caplog.at_level(logging.WARNING):
        owui.load(helper(tmp_path, "base: {prefer: gpt-*}\nknowledge: [Diary]"))
    assert attached(owui) == []
    assert "private to a user who is not an admin" in caplog.text
    publish(owui, diary)
    assert attached(owui) == [diary]


def test_a_renamed_knowledge_base_is_found_or_dropped(tmp_path, owui):
    docs = knowledge_base(owui, "Old name")
    owui.load(helper(tmp_path, "base: {prefer: gpt-*}\nknowledge: [Docs]"))
    assert attached(owui) == []
    for name, expected in (("Docs", [docs]), ("Other", [])):
        form = {"name": name, "description": ""}
        assert owui.api.request("POST", f"/api/v1/knowledge/{docs}/update", form)[0] == 200
        assert attached(owui) == expected


def test_a_knowledge_base_that_is_gone_is_left_out(tmp_path, owui, caplog):
    docs = knowledge_base(owui, "Docs")
    owui.load(helper(tmp_path, f"base: {{prefer: gpt-*}}\nknowledge: [{docs}]"))
    with caplog.at_level(logging.WARNING):
        assert owui.api.request("DELETE", f"/api/v1/knowledge/{docs}/delete")[0] == 200
    assert not meta(owui, "knowledge")
    assert f"knowledge base '{docs}' is not on this instance" in caplog.text
