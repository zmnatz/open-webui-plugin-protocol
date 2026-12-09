"""What `owpp test` runs (owpp.plugintests): the test folders, the notes and the environment,
and how the command applies that environment."""

from __future__ import annotations

import os

import pytest
from conftest import FakeRepo, write_tree

from owpp import plugintests
from owpp.check import UnknownPlugin
from owpp.cli import main
from owpp.sources import Sources

GIT = "https://github.com/owner/repo.git"
SHA = "a" * 40
ENV = {"OPEN_WEBUI_API_KEY": "sk-secret", "OPEN_WEBUI_URL": "http://x", "KEPT": "yes"}


def repository() -> FakeRepo:
    return FakeRepo(
        GIT,
        {
            "viz/plugin.yaml": 'protocol: "0.10"\nfunction: {title: Viz}\n',
            "viz/function.py": "class Event:\n    pass\n",
            "viz/tests/test_viz.py": "",
        },
        sha=SHA,
    )


@pytest.fixture
def plugins(tmp_path):
    """A plugin with tests, one without, and one taken whole from git."""
    return write_tree(
        tmp_path,
        {
            "here/plugin.yaml": 'protocol: "0.10"\nfunction: {title: Here}\n',
            "here/tests/test_here.py": "",
            "bare/plugin.yaml": 'protocol: "0.10"\nfunction: {title: Bare}\n',
            "viz/plugin.yaml": f'protocol: "0.10"\nsource: {{git: "{GIT}", ref: {SHA}, path: viz, plugin: true}}\n',
        },
    )


def plan(directory, ids=(), upstream=False, env=ENV, sources=None):
    return plugintests.plan(
        directory,
        list(ids),
        upstream=upstream,
        env=env,
        sources=sources or repository().sources(),
    )


class TestThePlan:
    def test_it_runs_the_tests_folders_here_and_says_what_it_leaves_out(self, plugins):
        made = plan(plugins)
        assert made.paths == [str(plugins / "here" / "tests")]
        assert made.notes == [
            "taken whole from git, upstream tests not run (`owpp test --upstream` runs them): viz",
            "no tests/ folder: bare",
        ]
        assert made.env == ENV and not made.upstream

    def test_upstream_tests_run_from_the_pinned_commit_without_credentials(self, plugins):
        before = dict(os.environ)
        with repository().sources() as sources:
            made = plan(plugins, upstream=True, sources=sources)
            assert made.paths[0] == str(plugins / "here" / "tests")
            assert made.paths[1].endswith(os.path.join("viz", "tests"))
        assert made.notes == [
            "viz: running the upstream plugin's tests, from the pinned commit",
            "no tests/ folder: bare",
        ]
        assert made.env == {"KEPT": "yes"} and made.upstream
        assert dict(os.environ) == before

    def test_the_credentials_stay_when_nothing_is_from_git(self, plugins):
        made = plan(plugins, ["here"], upstream=True)
        assert made.env == ENV and not made.upstream

    def test_an_unknown_plugin_is_refused(self, plugins):
        with pytest.raises(UnknownPlugin, match="no plugin nope in "):
            plan(plugins, ["nope"])

    def test_pytest_loads_the_fixtures_when_plugins_do_not_load_themselves(self, plugins):
        args = plan(plugins, env={"PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"}).pytest_args(["-x"])
        assert args[0] == str(plugins / "here" / "tests")
        assert args[-3:] == ["-x", "-p", "owpp.testing.pytest_plugin"]
        assert f"owpp_plugins_dir={plugins}" in args


class TestTheCommand:
    @pytest.fixture
    def ran(self, monkeypatch):
        """pytest is not run: what its environment would have been is recorded."""
        seen: dict = {}

        def run(args, **kwargs):
            seen["env"] = dict(os.environ)
            return 0

        monkeypatch.setattr(pytest, "main", run)
        for name, value in ENV.items():
            monkeypatch.setenv(name, value)
        monkeypatch.delenv("GIVEN", raising=False)
        return seen

    def test_the_tests_get_the_environment_main_was_given(self, plugins, ran):
        before = dict(os.environ)
        argv = ["test", "here", "--dir", str(plugins)]
        assert main(argv, env={"GIVEN": "1"}, sources=Sources) == 0
        assert ran["env"] == {"GIVEN": "1"}
        assert dict(os.environ) == before

    def test_credentials_stay_out_after_upstream_tests(self, plugins, ran):
        """Their code is still in the process: an exit hook must not find the credentials."""
        before = dict(os.environ)
        argv = ["test", "--upstream", "--dir", str(plugins)]
        assert main(argv, env=os.environ, sources=repository().sources) == 0
        assert ran["env"]["KEPT"] == "yes"
        assert not [n for n in ran["env"] if n.startswith("OPEN_WEBUI_")]
        assert dict(os.environ) == plugintests.without_credentials(before)
