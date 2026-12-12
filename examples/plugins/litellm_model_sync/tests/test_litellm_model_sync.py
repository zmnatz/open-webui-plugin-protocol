"""LiteLLM Model Sync on the test harness and a stand-in LiteLLM gateway on localhost.
Run with `owpp test litellm_model_sync`."""

import copy
import json
import logging
import shutil
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from owpp.testing import grants

PUBLIC = {"principal_type": "user", "principal_id": "*", "permission": "read"}


def deployment(
    name,
    display=None,
    provider="openai",
    family=None,
    mode="chat",
    order=None,
    max_input_tokens=None,
    **caps,
):
    """One row of LiteLLM's /model/info: a deployment of `name`."""
    model_info = {
        "display_name": display,
        "litellm_provider": provider,
        "model_family": family,
        "mode": mode,
        "capabilities": {k: v for k, v in caps.items()},
    }
    if max_input_tokens is not None:
        model_info["max_input_tokens"] = max_input_tokens
    return {
        "model_name": name,
        "litellm_params": {"order": order} if order is not None else {},
        "model_info": model_info,
    }


MODELS = [
    deployment(
        "gpt-fast",
        "GPT Fast",
        family="gpt",
        max_input_tokens=128000,
        vision=True,
        tools=True,
    ),
    deployment("embed", "Embeddings", mode="embedding", max_input_tokens=8192),
    # Served by two providers: the lower order names it, a capability needs both tiers,
    # and the compaction threshold takes the smallest positive max_input_tokens.
    deployment(
        "smart",
        "Smart",
        provider="anthropic",
        family="claude",
        order=1,
        max_input_tokens=200000,
        vision=True,
    ),
    deployment(
        "smart",
        "Smart (backup)",
        provider="openai",
        family="gpt",
        order=2,
        max_input_tokens=100000,
        vision=False,
    ),
]


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("LITELLM_SYNC_MINUTES", raising=False)
    for name in (
        "http_proxy",
        "https_proxy",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "all_proxy",
        "ALL_PROXY",
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def gateway():
    """A LiteLLM gateway serving MODELS at /model/info, which wants the key "gw-key"."""
    state = {"models": copy.deepcopy(MODELS), "requests": 0, "status": 200}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            state["requests"] += 1
            if self.path != "/model/info" or self.headers.get("Authorization") != "Bearer gw-key":
                self.send_response(404 if self.path != "/model/info" else 401)
                self.end_headers()
                return
            self.send_response(state["status"])
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"data": state["models"]}).encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    ).start()
    state["url"] = f"http://127.0.0.1:{server.server_address[1]}/v1"
    yield state
    server.shutdown()
    server.server_close()


@pytest.fixture
def connected(owui, gateway):
    """Open-WebUI has one OpenAI connection: the gateway, with prefix "gw"."""
    owui.config.update(
        {
            "openai.enable": True,
            "openai.api_base_urls": [gateway["url"]],
            "openai.api_keys": ["gw-key"],
            "openai.api_configs": {"0": {"enable": True, "prefix_id": "gw"}},
        }
    )
    return gateway


def sync(owui, **valves):
    """Save the valves: that runs a sync."""
    owui.set_valves("litellm_model_sync", SYNC_INTERVAL_MINUTES=0, **valves)


def edit_by_hand(owui, model_id, name=None, meta=None, params=None):
    """Save a model config as Admin Settings > Models does: a new name, meta, or params."""
    from open_webui.models.models import ModelForm, Models

    row = owui.models[model_id]
    form = ModelForm(
        id=row.id,
        base_model_id=row.base_model_id,
        name=name or row.name,
        meta=row.meta if meta is None else type(row.meta).model_validate(meta),
        params=row.params if params is None else type(row.params).model_validate(params),
        access_grants=grants(row),
    )
    owui.run(Models.update_model_by_id(model_id, form))


def tags(row):
    return [t["name"] for t in row.meta.model_dump()["tags"]]


# ---- what it writes ---------------------------------------------------------------------


def test_each_model_gets_its_display_name_tags_and_vision(owui, plugin, connected):
    """Every model the gateway serves gets a model config under the id Open-WebUI gives it
    (prefix.name): its display name, vendor and family tags, the vision capability, and a
    public read grant so users can pick it.

    By hand: point an OpenAI connection at a LiteLLM gateway and save this function's valves.
    Admin Settings > Models shows the friendly names and tags, and a user who is not an admin
    sees the models in the selector.
    """
    sync(owui)
    fast = owui.models["gw.gpt-fast"]
    assert fast.name == "GPT Fast"
    assert tags(fast) == ["openai", "gpt"]
    assert fast.meta.model_dump()["capabilities"] == {"vision": True}
    assert grants(fast) == [PUBLIC]
    assert fast.meta.model_dump()["managed_by"] == "litellm_model_sync"
    assert fast.user_id == owui.admin.id


def test_non_chat_models_are_hidden_but_stay_usable(owui, plugin, connected):
    """Embedding (and decision, transcription) models are hidden from the model selector, but
    stay enabled, so Open-WebUI can still call them.

    By hand: after a sync, the embedding model is marked hidden in Admin Settings > Models and
    is missing from the chat's model selector, but it is still switched on.
    """
    sync(owui)
    embed = owui.models["gw.embed"]
    assert embed.meta.model_dump()["hidden"] is True and embed.is_active


def test_a_model_on_two_providers_is_named_by_the_first_and_needs_both_for_a_capability(
    owui, plugin, connected
):
    """A name served by several deployments is named by the one tried first (the lowest
    order), and a capability counts only if every deployment has it.

    By hand: give a model two deployments with different orders in LiteLLM, one with vision
    and one without. After a sync it carries the first one's name and tags, and no vision.
    """
    sync(owui)
    smart = owui.models["gw.smart"]
    assert smart.name == "Smart" and tags(smart) == ["anthropic", "claude"]
    assert smart.meta.model_dump()["capabilities"] == {"vision": False}


def test_native_function_calling_is_only_set_when_asked(owui, plugin, connected):
    """NATIVE_FUNCTION_CALLING sets native tool calling on models that state tool support.
    It is off by default, because it changes how tool calls are made.

    By hand: turn NATIVE_FUNCTION_CALLING on and save. GPT Fast's advanced parameters show
    function calling: native; the others are unchanged.
    """
    sync(owui)
    assert "function_calling" not in owui.models["gw.gpt-fast"].params.model_dump()
    sync(owui, NATIVE_FUNCTION_CALLING=True)
    assert owui.models["gw.gpt-fast"].params.model_dump()["function_calling"] == "native"
    assert "function_calling" not in owui.models["gw.smart"].params.model_dump()


def test_tags_a_person_added_are_kept(owui, plugin, connected):
    """Tags someone added by hand survive a sync; only the tags it wrote are replaced.

    By hand: add a tag to a synced model in Admin Settings > Models, then save this
    function's valves. Your tag is still there beside the synced ones.
    """
    sync(owui)
    meta = owui.models["gw.gpt-fast"].meta.model_dump()
    edit_by_hand(owui, "gw.gpt-fast", meta={**meta, "tags": meta["tags"] + [{"name": "favourite"}]})
    connected["models"][0]["model_info"]["model_family"] = "gpt-5"
    sync(owui)
    assert tags(owui.models["gw.gpt-fast"]) == ["favourite", "openai", "gpt-5"]


def test_capability_tags_are_optional(owui, plugin, connected):
    """TAG_CAPABILITIES also tags vision, tools and reasoning where a model states them.

    By hand: turn TAG_CAPABILITIES on and save. GPT Fast is tagged vision and tools too.
    """
    sync(owui, TAG_CAPABILITIES=True)
    assert tags(owui.models["gw.gpt-fast"]) == ["openai", "gpt", "vision", "tools"]


def test_compaction_threshold_uses_ratio_across_all_models(owui, plugin, connected):
    """Every model with a positive max_input_tokens—including hidden non-chat models—gets
    params.compact_token_threshold set to round(max_input_tokens * COMPACTION_THRESHOLD_RATIO)
    (at least 1), defaulting to 0.8.

    By hand: after a sync with default valves, open Admin Settings > Models > GPT Fast (and
    Embeddings) and check Advanced Params: Context Compaction Threshold is 80% of the gateway's
    max_input_tokens. Change COMPACTION_THRESHOLD_RATIO to 0.5 and save: both thresholds update.
    """
    sync(owui)
    assert owui.models["gw.gpt-fast"].params.model_dump()["compact_token_threshold"] == 102400
    assert owui.models["gw.embed"].params.model_dump()["compact_token_threshold"] == 6554

    connected["models"].append(
        deployment("tiny", "Tiny", max_input_tokens=1),
    )
    sync(owui, COMPACTION_THRESHOLD_RATIO=0.5)
    assert owui.models["gw.gpt-fast"].params.model_dump()["compact_token_threshold"] == 64000
    assert owui.models["gw.embed"].params.model_dump()["compact_token_threshold"] == 4096
    assert owui.models["gw.tiny"].params.model_dump()["compact_token_threshold"] == 1


def test_compaction_threshold_uses_minimum_across_deployments(owui, plugin, connected):
    """When a model name has multiple deployments in /model/info, compact_token_threshold is
    computed from the smallest positive max_input_tokens among deployments that declare it.

    By hand: configure two deployments under one model name with different max_input_tokens (say
    200000 and 100000), or omit it on one deployment. After a sync, the model's Context
    Compaction Threshold uses 80% of the smaller positive limit.
    """
    sync(owui)
    assert owui.models["gw.smart"].params.model_dump()["compact_token_threshold"] == 80000

    # One deployment omitting max_input_tokens falls back to the remaining positive one.
    del connected["models"][3]["model_info"]["max_input_tokens"]
    sync(owui)
    assert owui.models["gw.smart"].params.model_dump()["compact_token_threshold"] == 160000


def test_set_compaction_threshold_off_leaves_thresholds_untouched(owui, plugin, connected):
    """With SET_COMPACTION_THRESHOLD off, sync does not write compact_token_threshold on new
    models and leaves existing thresholds untouched.

    By hand: turn SET_COMPACTION_THRESHOLD off and save. Existing Context Compaction Threshold
    values stay as they are, and newly added models keep the default (unset).
    """
    sync(owui)
    assert owui.models["gw.gpt-fast"].params.model_dump()["compact_token_threshold"] == 102400
    connected["models"][0]["model_info"]["max_input_tokens"] = 64000
    connected["models"].append(deployment("extra", "Extra", max_input_tokens=32000))

    sync(owui, SET_COMPACTION_THRESHOLD=False)
    assert owui.models["gw.gpt-fast"].params.model_dump()["compact_token_threshold"] == 102400
    assert "compact_token_threshold" not in owui.models["gw.extra"].params.model_dump()


def test_missing_or_non_positive_max_input_tokens_leaves_threshold_untouched(
    owui, plugin, connected
):
    """Models without a positive max_input_tokens keep whatever compact_token_threshold they
    already have; when a positive max_input_tokens is present on a managed config, sync
    overwrites any edited threshold.

    By hand: remove max_input_tokens from a model in LiteLLM (or set it to 0) and save valves:
    its existing Context Compaction Threshold is kept. Edit a synced model's Context Compaction
    Threshold by hand while max_input_tokens is set and save valves: sync restores the gateway's
    computed value.
    """
    connected["models"].extend(
        [
            deployment("no-limit", "No Limit"),
            deployment("zero-limit", "Zero Limit", max_input_tokens=0),
            deployment("neg-limit", "Negative Limit", max_input_tokens=-100),
            deployment("bool-limit", "Bool Limit", max_input_tokens=True),
        ]
    )
    sync(owui)
    for mid in ("gw.no-limit", "gw.zero-limit", "gw.neg-limit", "gw.bool-limit"):
        assert "compact_token_threshold" not in owui.models[mid].params.model_dump()

    # Hand-editing compact_token_threshold on a managed config is overwritten when present...
    edit_by_hand(owui, "gw.gpt-fast", params={"compact_token_threshold": 42000})
    sync(owui)
    assert owui.models["gw.gpt-fast"].params.model_dump()["compact_token_threshold"] == 102400

    # ...but if max_input_tokens disappears later, the prior threshold stays untouched.
    del connected["models"][0]["model_info"]["max_input_tokens"]
    sync(owui)
    assert owui.models["gw.gpt-fast"].params.model_dump()["compact_token_threshold"] == 102400


# ---- what it leaves alone ---------------------------------------------------------------


def test_a_config_someone_named_by_hand_is_left_alone(owui, plugin, connected, caplog):
    """A model config someone renamed by hand is not overwritten, unless ADOPT_EXISTING is on.
    A config nobody named (still the raw id) is taken over either way.

    By hand: rename a model in Admin Settings > Models, then save this function's valves.
    Your name stays, and the log says it was left alone. Turn ADOPT_EXISTING on and save: it
    gets the gateway's name.
    """
    sync(owui)
    edit_by_hand(owui, "gw.gpt-fast", name="My GPT", meta={})  # renamed, and no longer marked
    with caplog.at_level(logging.INFO):
        sync(owui)
    assert owui.models["gw.gpt-fast"].name == "My GPT"
    assert "leaving hand-edited config gw.gpt-fast" in caplog.text
    sync(owui, ADOPT_EXISTING=True)
    assert owui.models["gw.gpt-fast"].name == "GPT Fast"


def test_a_model_gone_from_the_gateway_is_pruned(owui, plugin, connected):
    """A config it wrote whose model the gateway no longer serves is deleted; configs it did
    not write are not.

    By hand: remove a model from LiteLLM's config, restart it, and save this function's
    valves. That model's config is gone from Admin Settings > Models; one you made is kept.
    """
    sync(owui)
    connected["models"] = [m for m in MODELS if m["model_name"] != "embed"]
    sync(owui)
    assert "gw.embed" not in owui.models and "gw.gpt-fast" in owui.models


def test_an_empty_or_failed_answer_deletes_nothing(owui, plugin, connected):
    """An empty list, or an error from the gateway, is not taken to mean the models are gone.

    By hand: stop LiteLLM and save this function's valves. Every synced model is still in
    Admin Settings > Models, and the log says the gateway did not answer.
    """
    sync(owui)
    before = set(owui.models)
    connected["models"] = []
    sync(owui)
    connected["status"] = 500
    sync(owui)
    assert set(owui.models) == before


def test_connections_that_are_not_litellm_are_skipped(owui, plugin, connected):
    """A connection that does not answer /model/info (say, OpenAI itself) is skipped quietly,
    and INCLUDE_CONNECTIONS limits the sync to the connections it names.

    By hand: with a second OpenAI connection that is not LiteLLM, save the valves. Only the
    gateway's models are written, and the log notes the other one has no /model/info.
    """
    owui.config["openai.api_base_urls"] = [connected["url"], "http://127.0.0.1:9/v1"]
    owui.config["openai.api_keys"] = ["gw-key", ""]
    sync(owui)
    assert "gw.gpt-fast" in owui.models
    from open_webui.models.models import Models

    owui.run(Models.delete_all_models())
    sync(owui, INCLUDE_CONNECTIONS="127.0.0.1:9")
    assert owui.models == {}


def test_adopted_markers_count_as_its_own(owui, tmp_path, plugin_dir, connected):
    """With plugin.yaml's jobs: adopt_markers naming an earlier sync's marker, configs that
    sync wrote are updated and pruned like this function's own.

    By hand: on an instance an earlier sync wrote to (marked, say, litellm-model-sync), add
    `adopt_markers: [litellm-model-sync]` under `jobs:` in plugin.yaml and deploy. Its configs
    take this function's marker, and those the gateway no longer serves are removed.
    """

    def load(adopt: bool):
        folder = tmp_path / ("adopting" if adopt else "plain") / "litellm_model_sync"
        shutil.copytree(plugin_dir, folder, ignore=shutil.ignore_patterns("tests"))
        if adopt:
            manifest = folder / "plugin.yaml"
            text = manifest.read_text().replace(
                "jobs:\n", "jobs:\n  adopt_markers: [litellm-model-sync]\n"
            )
            manifest.write_text(text)
        owui.load(folder)

    load(adopt=False)
    sync(owui)
    for id, row in owui.models.items():
        edit_by_hand(owui, id, meta={**row.meta.model_dump(), "managed_by": "litellm-model-sync"})
    connected["models"] = [m for m in MODELS if m["model_name"] != "embed"]
    sync(owui)  # not adopted: the old configs are left as they are
    assert "gw.embed" in owui.models
    load(adopt=True)
    sync(owui)
    assert "gw.embed" not in owui.models
    assert owui.models["gw.gpt-fast"].meta.model_dump()["managed_by"] == "litellm_model_sync"


def hidden(row):
    return row.meta.model_dump().get("hidden", False)


def test_models_the_deny_list_matches_are_hidden(owui, plugin, connected):
    """DENY_MODELS is a regular expression searched for in the gateway's model name, ignoring
    case. A model it matches is hidden from the model selector but stays enabled.

    By hand: set DENY_MODELS to inkling and save. Each model with inkling in its name is gone
    from the chat's model selector; the others are still there.
    """
    connected["models"].append(deployment("openrouter/Inkling-mini", "Inkling Mini"))
    sync(owui, DENY_MODELS="inkling|^smart$")
    inkling = owui.models["gw.openrouter/Inkling-mini"]
    assert hidden(inkling) and inkling.is_active
    assert hidden(owui.models["gw.smart"])
    assert not hidden(owui.models["gw.gpt-fast"])


def test_an_allow_list_hides_every_other_model(owui, plugin, connected):
    """With ALLOW_MODELS set, a model whose name it does not match is hidden. DENY_MODELS
    wins over it.

    By hand: set ALLOW_MODELS to gpt|smart and DENY_MODELS to smart, then save. Of the chat
    models, only GPT Fast is in the model selector.
    """
    connected["models"].append(deployment("other", "Other"))
    sync(owui, ALLOW_MODELS="gpt|smart", DENY_MODELS="smart")
    assert not hidden(owui.models["gw.gpt-fast"])
    assert hidden(owui.models["gw.other"])
    assert hidden(owui.models["gw.smart"])


def test_a_model_that_is_no_longer_filtered_comes_back(owui, plugin, connected):
    """Removing the pattern that hid a model shows it again. A model that was already hidden
    by hand, or that HIDE_MODES hides, stays hidden.

    By hand: hide a model in Admin Settings > Models. Set DENY_MODELS to . and save, then
    empty it and save. Only your hidden model and the non-chat models are still hidden.
    """
    sync(owui)
    meta = owui.models["gw.smart"].meta.model_dump()
    edit_by_hand(owui, "gw.smart", meta={**meta, "hidden": True})
    sync(owui, DENY_MODELS=".")
    assert hidden(owui.models["gw.gpt-fast"])
    sync(owui, DENY_MODELS="")
    assert not hidden(owui.models["gw.gpt-fast"])
    assert hidden(owui.models["gw.smart"])
    assert hidden(owui.models["gw.embed"])


def test_a_pattern_that_is_not_a_regular_expression_changes_nothing(
    owui, plugin, connected, caplog
):
    """When ALLOW_MODELS or DENY_MODELS is not a valid regular expression, the sync logs an
    error and writes nothing, so a typo does not show the models that were hidden.

    By hand: set DENY_MODELS to *inkling* and save. The log names the valve, and no model
    config changes.
    """
    sync(owui, DENY_MODELS="gpt")
    connected["models"].append(deployment("extra", "Extra"))
    with caplog.at_level(logging.ERROR):
        sync(owui, DENY_MODELS="*gpt*")
    assert "DENY_MODELS" in caplog.text
    assert hidden(owui.models["gw.gpt-fast"])
    assert "gw.extra" not in owui.models


# ---- valves -----------------------------------------------------------------------------
