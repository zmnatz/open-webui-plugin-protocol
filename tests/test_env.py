"""${NAME:-default} templates: resolved from the container's environment when the plugin loads,
never when it is bundled."""

from __future__ import annotations

import logging

import pytest
from conftest import EVENT, FN, library, running, with_imports, write_plugin

from owpp import envtemplate
from owpp.bundle import bundle_function, env_references
from owpp.check import Finding, check_plugins, failed
from owpp.errors import OwppError

SYNC = with_imports("class Event(PluginScheduledSync):\n    async def sync(self):\n        pass\n")


@pytest.fixture
def resolve():
    return library("plugin_identity", "plugin_core").plugin_env


@pytest.fixture
def env(monkeypatch):
    for name in ("N", "FLAG", "HOST", "EMPTY", "MISSING"):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


class TestTheResolver:
    @pytest.mark.parametrize(
        "text, expected",
        [
            ("60", 60),
            ("-5", -5),
            ("+7", 7),
            ("1.5", 1.5),
            (".5", 0.5),
            ("1e3", 1000.0),
            ("true", True),
            ("True", True),
            ("false", False),
            ("FALSE", False),
            ("null", None),
            ("~", None),
            ("soon", "soon"),
            ("yes", "yes"),
            ("12:30", "12:30"),
            ("0x10", "0x10"),
            ("http://x", "http://x"),
        ],
    )
    def test_a_whole_template_is_typed_like_a_yaml_scalar(self, resolve, env, text, expected):
        """And so is its default."""
        from_default = resolve(f"${{N:-{text}}}")
        env.setenv("N", text)
        for result in (resolve("${N}"), from_default):
            assert result == expected and type(result) is type(expected), result

    def test_the_default_applies_when_unset_or_empty(self, resolve, env):
        assert resolve("${N:-60}") == 60
        env.setenv("N", "")
        assert resolve("${N:-60}") == 60  # like the shell's :-
        env.setenv("N", "30")
        assert resolve("${N:-60}") == 30

    def test_unset_with_no_default_is_none_and_warns(self, resolve, env, caplog):
        with caplog.at_level(logging.WARNING):
            assert resolve("${MISSING}") is None
        assert "MISSING is not set and has no default" in caplog.text

    def test_a_template_inside_a_longer_string_is_text(self, resolve, env, caplog):
        env.setenv("HOST", "mcpo")
        assert resolve("http://${HOST}:${N:-8000}/x") == "http://mcpo:8000/x"
        with caplog.at_level(logging.WARNING):
            assert resolve("a-${MISSING}-b") == "a--b"
        assert "MISSING" in caplog.text

    def test_it_reaches_into_dicts_and_lists_and_leaves_everything_else_alone(self, resolve, env):
        env.setenv("N", "3")
        data = {"${N}": ["${N}", {"k": "${N:-9}"}, 5, None, True, 1.5], "plain": "text"}
        assert resolve(data) == {
            "${N}": [3, {"k": 3}, 5, None, True, 1.5],
            "plain": "text",
        }  # keys are not templates

    def test_a_doubled_dollar_writes_a_literal_template(self, resolve, env):
        env.setenv("N", "3")
        assert resolve("$${N}") == "${N}"
        assert resolve("cost $${N} or ${N}") == "cost ${N} or 3"

    @pytest.mark.parametrize("text", ["$HOME", "{N}", "${", "${N", "${1X}", "${}", "$ {N}"])
    def test_a_value_that_is_not_a_template_is_untouched(self, resolve, env, text):
        assert resolve(text) == text

    def test_the_pattern_matches_the_one_the_bundler_validates_with(self):
        assert (
            library("plugin_identity", "plugin_core")._ENV_TEMPLATE.pattern
            == envtemplate.TEMPLATE.pattern
        )


class TestTheBundlerNeverReadsTheEnvironment:
    def files(self, minutes="${N:-60}"):
        return {
            "plugin.yaml": f"{FN}jobs:\n  sync_every_minutes: {minutes}\n",
            "config.yaml": "flag: ${FLAG:-true}\n",
            "function.py": SYNC,
        }

    def test_the_bundle_is_the_same_whatever_the_machine_that_builds_it_has_set(
        self, tmp_path, env
    ):
        folder = write_plugin(tmp_path / "p", self.files())
        before = bundle_function(folder)
        env.setenv("N", "999777")
        env.setenv("FLAG", "false")
        env.setenv("HOST", "leaked.example")
        after = bundle_function(folder)
        assert before == after  # a bundle depends on the folder, not on where it was built
        assert "999777" not in after and "leaked.example" not in after
        assert "${N:-60}" in after and "${FLAG:-true}" in after  # embedded as written

    @pytest.mark.parametrize(
        "template, value, minutes",
        [
            ("${N:-60}", None, 60),
            ("${N:-60}", "15", 15),
            ("${N:-60}", "0", 0),
            ("${N}", None, 60),
            # These fall back with a warning.
            ("${N:-60}", "soon", 60),
            ("${N:-60}", "-3", 60),
            ("${N:-60}", "1.5", 60),
            ("${N:-60}", "false", 60),
        ],
    )
    def test_the_running_plugin_resolves_the_interval(
        self, tmp_path, env, caplog, template, value, minutes
    ):
        if value is not None:
            env.setenv("N", value)
        with caplog.at_level(logging.WARNING):
            names = running(tmp_path / "p", self.files(template))
        assert minutes == names["Event"].Valves().SYNC_INTERVAL_MINUTES
        refused = value is not None and value != str(minutes)
        assert ("is not a whole number of minutes, using 60" in caplog.text) is refused

    def test_the_running_plugin_resolves_its_config(self, tmp_path, env):
        for value, expected in ((None, True), ("false", False)):
            if value:
                env.setenv("FLAG", value)
            config = running(tmp_path / "p", self.files())["plugin_config"]
            # Defaults written in code are not templates: only the file's values are.
            assert config({"literal": "${N}"}) == {"flag": expected, "literal": "${N}"}


class TestMalformedTemplatesAreRefusedWhenBundling:
    @pytest.mark.parametrize("value", ["${}", "${1X}", "${N", "${N:60}", "${ N }", "x ${N-60}"])
    def test_config_values(self, bundled, value):
        with pytest.raises(OwppError, match="is not a template"):
            bundled(FN, {"config.yaml": f'a: "{value}"\n', "function.py": EVENT})

    def test_an_escaped_one_is_fine(self, bundled):
        files = {"config.yaml": 'a: "cost $${N}"\n', "function.py": EVENT}
        assert bundled(FN, files).type == "event"

    @pytest.mark.parametrize(
        "minutes", ["${N:-soon}", "${N:--5}", "${N:-1.5}", "every ${N} minutes", "${N}${M}", "a"]
    )
    def test_the_jobs_interval(self, bundled, minutes):
        with pytest.raises(OwppError, match="whole number of minutes, or a template"):
            bundled(f'{FN}jobs:\n  sync_every_minutes: "{minutes}"\n', {"function.py": SYNC})

    @pytest.mark.parametrize("minutes", ["${N}", "${N:-60}", "${MCPO_SYNC_MINUTES:-0}"])
    def test_valid_interval_templates(self, bundled, minutes):
        manifest = f"{FN}jobs:\n  sync_every_minutes: {minutes}\n"
        assert bundled(manifest, {"function.py": SYNC}).type == "event"


class TestWhichVariablesAPluginReads:
    def test_they_are_listed_with_their_defaults(self, tmp_path):
        files = {
            "plugin.yaml": f"{FN}jobs:\n  sync_every_minutes: ${{N:-60}}\n",
            "config.yaml": "a: ${FLAG:-true}\nb: http://${HOST}:${N:-8000}\n"
            "c: ${FLAG:-false}\nd: $${NOT_ONE}\n",
            "function.py": SYNC,
        }
        folder = write_plugin(tmp_path / "p", files)
        assert env_references(folder) == [("N", "60"), ("FLAG", "true"), ("HOST", None)]

    def test_check_lists_them_and_does_not_fail_on_them(self, tmp_path):
        files = {"plugin.yaml": FN, "function.py": EVENT}
        write_plugin(tmp_path / "p", files)
        assert "env" not in [f.kind for f in check_plugins(tmp_path)]
        write_plugin(tmp_path / "p", {"config.yaml": "a: ${FLAG:-true}\nb: ${HOST}\n"})
        found = list(check_plugins(tmp_path))
        assert [f for f in found if f.kind == "env"] == [
            Finding("env", "FLAG (default true)"),
            Finding("env", "HOST (no default)"),
        ]
        assert not failed(found)
