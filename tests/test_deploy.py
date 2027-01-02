"""Deploying: create, update, global, prune, valves, --only, against the real Open-WebUI (the
test harness, `real_open_webui`); sign-in methods and faults it cannot give on demand against
the fake (`open_webui`)."""

from __future__ import annotations

import pytest
from conftest import EVENT, FILTER, TOOLS

from owpp.bundle import FunctionFile, load_function_files
from owpp.deploy import (
    MANAGED_BY,
    Choices,
    choices_from_env,
    deploy,
    edited_tools_warning,
    iframe_sandbox_warning,
    instance_from_env,
    plan_deploy,
    plan_prune,
    plugins_for,
    render_report,
    run_deploy,
    sign_in,
)
from owpp.errors import OwppError
from owpp.openwebui import FunctionMeta
from owpp.sources import Sources
from owpp.testing.harness import PASSWORD

LIST = "GET /api/v1/functions/list"
CREATE = "POST /api/v1/functions/create"


@pytest.fixture
def demo(functions_dir):
    """A plugins folder with one global filter, `demo`."""
    return functions_dir({"demo.py": FILTER})


GLOBAL = FILTER.replace("author: me\n", "author: me\nglobal: true\n")
TOGGLE = FILTER.replace("author: me\n", "author: me\nglobal: false\n")
EVENT_FN = (
    '"""\ntitle: Demo\n"""\nclass Event:\n    async def event(self, *a, **k):\n        pass\n'
)
ACTION = (
    '"""\ntitle: Demo Action\nglobal: true\n"""\n'
    "class Action:\n    async def action(self, body):\n        pass\n"
)
OLD = {"content": "old", "type": "filter"}
UNMARKED = {"meta": {"description": "old"}}
ON, OFF = True, False

GET_DEMO = "GET /api/v1/functions/id/demo"
DEMO = "POST /api/v1/functions/id/demo"
WRITES = {
    "create": CREATE,
    "update": f"{DEMO}/update",
    "activate": f"{DEMO}/toggle",
    "make global": f"{DEMO}/toggle/global",
    "make not global": f"{DEMO}/toggle/global",
}


class TestThePlanIsWhatTheDeployDoes:
    """`plan_deploy` decides every step of a function. The dry run prints those steps, and the
    real run carries out the same ones, each with one call."""

    # The code, what is live before (None: nothing), the steps, what the deploy reports, and
    # whether the function is active and global after it.
    @pytest.mark.parametrize(
        "code, live, steps, done, after",
        [
            # Open-WebUI creates a function switched off. Only a filter is made global.
            pytest.param(code, None, steps, done, after, id=f"new {name}")
            for name, code, steps, done, after in [
                (
                    "filter",
                    FILTER,
                    ["create", "activate", "make global"],
                    "created, activated, made global",
                    (ON, ON),
                ),
                (
                    "declared global",
                    GLOBAL,
                    ["create", "activate", "make global"],
                    "created, activated, made global",
                    (ON, ON),
                ),
                ("toggle", TOGGLE, ["create", "activate"], "created, activated", (ON, OFF)),
                ("event", EVENT_FN, ["create", "activate"], "created, activated", (ON, OFF)),
            ]
        ]
        + [
            pytest.param(
                code, {**live, "is_active": a, "is_global": g}, steps, done, after, id=name
            )
            for name, code, live, (a, g), steps, done, after in [
                (
                    "changed code",
                    FILTER,
                    {**OLD, **UNMARKED},
                    (ON, ON),
                    ["update"],
                    "updated",
                    (ON, ON),
                ),
                (
                    "changed code, declared global",
                    GLOBAL,
                    {**OLD, **UNMARKED},
                    (ON, OFF),
                    ["update", "make global"],
                    "updated, made global",
                    (ON, ON),
                ),
                # The same code made by hand: the update marks it as git-controlled.
                ("unmarked", FILTER, UNMARKED, (ON, ON), ["update"], "updated", (ON, ON)),
                ("same, not declared", FILTER, {}, (ON, OFF), [], "unchanged", (ON, OFF)),
                (
                    "same, declared global",
                    GLOBAL,
                    {},
                    (ON, OFF),
                    ["make global"],
                    "unchanged, made global",
                    (ON, ON),
                ),
                # Someone switched it off: it becomes global, and stays off.
                (
                    "switched off, declared global",
                    GLOBAL,
                    {},
                    (OFF, OFF),
                    ["make global"],
                    "unchanged, made global",
                    (OFF, ON),
                ),
                ("already global", GLOBAL, {}, (ON, ON), [], "unchanged", (ON, ON)),
                # `global: false`: a filter that each user switches on is never global.
                (
                    "toggle that is global",
                    TOGGLE,
                    {},
                    (ON, ON),
                    ["make not global"],
                    "unchanged, made not global",
                    (ON, OFF),
                ),
                ("toggle", TOGGLE, {}, (ON, OFF), [], "unchanged", (ON, OFF)),
                ("action, off and global", ACTION, {}, (OFF, ON), [], "unchanged", (OFF, ON)),
            ]
        ],
    )
    def test_every_step(
        self, real_open_webui, functions_dir, git_fn, code, live, steps, done, after
    ):
        folder = functions_dir({"demo.py": code})
        (file,) = load_function_files(folder)
        before = []
        if live is not None:
            before = [{**git_fn("demo", code, type=file.type), **live}]
        m = real_open_webui(live=before)
        as_it_was = m.state
        reads = [LIST, GET_DEMO] if before else [LIST]  # the list has no content

        (item,) = plan_deploy([file], before)
        assert item.steps == steps

        res = deploy(*m.options(folder, dry_run=True))
        assert res[0].action == ("would " + ", ".join(steps) if steps else "unchanged")
        assert render_report(res, True).startswith("Dry run:")
        assert m.calls == reads and m.state == as_it_was

        m.calls.clear()
        assert deploy(*m.options(folder))[0].action == done
        assert m.calls == reads + [WRITES[step] for step in steps]
        now = m.state["demo"]
        assert (now["is_active"], now["is_global"]) == after
        assert now["content"] == code and now["type"] == file.type
        assert now["meta"]["managed_by"] == MANAGED_BY

    def test_a_metadata_change_alone_is_an_update(self, real_open_webui, demo, git_fn):
        live = git_fn("demo", FILTER)
        live["meta"] = {**live["meta"], "description": "an old description"}
        (item,) = plan_deploy(load_function_files(demo), [live])
        assert item.steps == ["update"] and item.comparison.unchanged
        m = real_open_webui(live=[live])
        assert deploy(*m.options(demo, dry_run=True))[0].action == "would update"
        assert deploy(*m.options(demo))[0].action == "updated"
        description = m.state["demo"]["meta"]["description"]
        assert description.startswith("Git-controlled")
        assert description.endswith("A demo filter.")


class TestDeploy:
    def test_import_rewriting_open_webui_applies_on_save_counts_as_unchanged(
        self, real_open_webui, functions_dir, git_fn
    ):
        m = real_open_webui(live=[git_fn("demo", f"{FILTER}from open_webui.config import X\n")])
        res = deploy(*m.options(functions_dir({"demo.py": f"{FILTER}from config import X\n"})))
        assert res[0].action == "unchanged"
        assert not any("/update" in c for c in m.calls)

    def test_a_tool_open_webui_rewrote_on_save_is_not_reported_as_changed(
        self, real_open_webui, functions_dir
    ):
        """Open-WebUI rewrites old import prefixes (`from utils`) when it stores code, embedded
        tools included. The dry run after a deploy compares against that, and reports nothing."""
        folder = functions_dir(
            {
                "p/plugin.yaml": "function:\n  title: P\ntool:\n  id: p_tool\n",
                "p/function.py": EVENT,
                "p/tool.py": '"""\ntitle: T\n"""\nfrom utils.misc import '
                f"get_last_user_message_item\n\n\n{TOOLS}",
            }
        )
        m = real_open_webui()
        deploy(*m.options(folder))
        (res,) = deploy(*m.options(folder, dry_run=True))
        assert res.action == "unchanged" and not any(d.startswith("tool") for d in res.details)

    def test_fails_on_a_bad_key_before_writing_anything(self, real_open_webui, demo):
        m = real_open_webui()
        with pytest.raises(OwppError, match="HTTP 401"):
            deploy(*m.options(demo, api_key="sk-wrong"))
        assert m.calls == []

    def test_fails_on_an_empty_functions_directory(self, real_open_webui, functions_dir):
        with pytest.raises(OwppError, match="no functions"):
            deploy(*real_open_webui().options(functions_dir({"README.md": "none"})))


class TestPruning:
    def test_deletes_a_git_controlled_function_whose_folder_is_gone_and_leaves_hand_made_ones(
        self, real_open_webui, functions_dir, demo, git_fn
    ):
        m = real_open_webui(
            live=[
                git_fn("demo", FILTER),
                git_fn("retired", FILTER),
                git_fn("retired2", FILTER),
                {"id": "handmade", "name": "mine", "content": "x", "meta": {"description": ""}},
            ]
        )
        # 2 of 3 managed would go: over half, so the guard stops it.
        with pytest.raises(OwppError, match="refusing to delete 2 of 3"):
            deploy(*m.options(demo))
        assert m.calls == [LIST]
        # one orphan out of three is fine. Its code is not read, and that of the others is.
        res = deploy(*m.options(functions_dir({"demo.py": FILTER, "retired2.py": FILTER})))
        read = {c for c in m.calls if c.startswith("GET /api/v1/functions/id/")}
        assert read == {f"GET /api/v1/functions/id/{i}" for i in ("demo", "retired2")}
        assert any(r.id == "retired" and r.action == "deleted" for r in res)
        assert set(m.state) == {"demo", "retired2", "handmade"}
        deploy(*m.options(functions_dir({"new.py": FILTER}), force_prune=True))
        assert set(m.state) == {"new", "handmade"}, "force_prune overrides the guard"

    def test_deletes_a_single_orphan_even_when_it_is_the_only_managed_function(
        self, real_open_webui, demo, git_fn
    ):
        m = real_open_webui(live=[git_fn("retired", FILTER)])
        res = deploy(*m.options(demo, dry_run=True))
        assert any(r.id == "retired" and r.action == "would delete" for r in res)
        # The code of an orphan is not read.
        assert m.calls == [LIST] and set(m.state) == {"retired"}
        deploy(*m.options(demo))
        assert set(m.state) == {"demo"}

    def test_plan_prune_only_returns_marked_functions_that_have_no_folder(self, git_fn):
        live = [
            git_fn("a", FILTER),
            git_fn("gone", FILTER),
            {"id": "mine", "meta": {}},
            {"id": "noMeta"},
        ]
        assert [f["id"] for f in plan_prune([FunctionFile(id="a")], live)] == ["gone"]


class TestValves:
    """Against the real Open-WebUI, which checks the valves against the function's Valves."""

    def test_sets_only_the_declared_valves_and_keeps_the_rest(self, real_open_webui, functions_dir):
        m = real_open_webui()
        from open_webui.models.functions import Functions

        folder = functions_dir(
            {
                "p/plugin.yaml": "function:\n  title: T\n  valves: {LEVEL: strict, N: 2}\n",
                "p/function.py": "from pydantic import BaseModel\n\n\nclass Event:\n"
                "    class Valves(BaseModel):\n        LEVEL: str = 'loose'\n"
                "        N: int = 0\n        OTHER: str = ''\n",
            }
        )
        update = "POST /api/v1/functions/id/p/valves/update"
        assert "set valves" in deploy(*m.options(folder))[0].action
        m.calls.clear()
        assert deploy(*m.options(folder))[0].action == "unchanged"
        assert update not in m.calls

        # An admin saves others.
        m.owui.run(Functions.update_function_valves_by_id("p", {"LEVEL": "loose", "OTHER": "keep"}))
        assert deploy(*m.options(folder))[0].action == "set valves"
        assert update in m.calls
        assert m.valves["p"] == {"LEVEL": "strict", "OTHER": "keep", "N": 2}


class TestOnly:
    def test_deploys_only_the_named_plugins_and_never_prunes_then(
        self, functions_dir, real_open_webui
    ):
        folder = functions_dir({"first.py": FILTER, "second.py": FILTER})
        m = real_open_webui(live=[{"id": "gone", "meta": {"managed_by": MANAGED_BY}}])
        instance, choices = m.options(folder, dry_run=True, only=["first"])
        assert [r.id for r in deploy(instance, choices)] == ["first"]
        assert not any(c.startswith("DELETE") for c in m.calls)
        choices.only = ["nope"]
        with pytest.raises(OwppError, match="no such plugin function nope"):
            deploy(instance, choices)


class TestStandaloneUse:
    ENV = {
        "OPEN_WEBUI_URL": "https://chat.example.com/",
        "OPEN_WEBUI_API_KEY": "k",
        "OWPP_PLUGINS_DIR": "/srv/p",
        "OWPP_MANAGED_BY": "git:me/repo",
    }

    def test_flags_win_over_the_environment(self):
        assert instance_from_env(self.ENV).base_url == "https://chat.example.com"
        a = choices_from_env(self.ENV, sources=Sources(), only="a,b", dry_run=True)
        assert str(a.dir) == "/srv/p"
        assert a.managed_by == "git:me/repo"
        assert a.only == ["a", "b"]
        assert a.dry_run is True
        b = choices_from_env(self.ENV, sources=Sources(), dir="/x", managed_by="m")
        assert str(b.dir) == "/x" and b.managed_by == "m"
        assert choices_from_env({}, sources=Sources()).managed_by == MANAGED_BY

    def test_marks_compares_and_prunes_with_the_configured_marker_only(self):
        files = [FunctionFile(id="a", content="x", meta=FunctionMeta(MANAGED_BY, "d"))]
        live = [
            {"id": "a", "content": "x", "meta": {"managed_by": "mine", "description": "d"}},
            {"id": "gone", "meta": {"managed_by": "mine"}},
            {"id": "theirs", "meta": {"managed_by": MANAGED_BY}},
        ]
        assert plan_deploy(files, live, "mine")[0].action == "unchanged"
        assert plan_deploy(files, live)[0].action == "update"  # the default marker does not own it
        assert [f["id"] for f in plan_prune(files, live, "mine")] == ["gone"]


# ---- what a deploy reports, in versions ------------------------------------------------

PINNED = "a1" * 20
LATEST = "b2" * 20
REPO_GIT = "https://github.com/owner/repo.git"


def versioned(version: str, tool_version: str = "1.0", skill: str = "Draw.") -> dict:
    """A plugin folder with a function, a tool and a skill, each at a version."""
    return {
        "viz/plugin.yaml": (
            f"function:\n  title: Viz\n  version: {version}\n"
            f"tool:\n  id: viz\n  title: Viz Tool\n  version: '{tool_version}'\n"
        ),
        "viz/function.py": "class Filter:\n    pass\n",
        "viz/tool.py": "class Tools:\n    pass\n",
        "viz/skills/draw/SKILL.md": f"---\nname: draw\n---\n{skill}\n",
    }


def sourced(ref: str = PINNED) -> dict:
    return {
        "up/plugin.yaml": (
            f"source:\n  git: {REPO_GIT}\n  ref: {ref}\n  path: ''\n  track: main\n"
            "function:\n  title: Up\n  version: 1.0.0\n  global: true\n"
            "tool:\n  id: up\n  file: tool.py\n"
        )
    }


def repo_fetcher(git, ref, paths):
    """The upstream tool.py: version 1.0 at the pinned commit, 2.0 at the latest."""
    version = "2.0" if ref == LATEST else "1.0"
    return {p: f'"""\ntitle: Up\nversion: {version}\n"""\nclass Tools:\n    pass\n' for p in paths}


class TestVersionReport:
    """A deploy (and above all a dry run) says what changes in versions: the function, each
    tool and skill it installs, and the commit of the repository it takes code from."""

    def deployed(self, open_webui, directory, **kw):
        m = open_webui()
        deploy(*m.options(directory, sources=Sources(repo_fetcher), **kw))
        return m

    def test_a_dry_run_lists_the_versions_that_change(self, real_open_webui, functions_dir):
        m = self.deployed(real_open_webui, functions_dir(versioned("1.0.0")))
        newer = functions_dir(versioned("1.1.0", tool_version="2.0", skill="Draw better."))
        res = deploy(*m.options(newer, dry_run=True))
        (r,) = res
        assert r.action == "would update"
        assert r.details == [
            "function: 1.0.0 -> 1.1.0",
            "tool `viz`: 1.0 -> 2.0",
            "skill `draw`: changed, still (no version)",
        ]
        report = render_report(res, True)
        assert (
            "- filter function `viz` (viz/): would update\n  - function: 1.0.0 -> 1.1.0" in report
        )

    def test_code_that_changed_without_a_new_version_is_flagged(
        self, real_open_webui, functions_dir
    ):
        files = versioned("1.0.0")
        m = self.deployed(real_open_webui, functions_dir(files))
        res = deploy(*m.options(functions_dir(files), dry_run=True))
        assert res[0].details == []
        assert "`viz` (viz/): unchanged (1.0.0)" in render_report(res, True)
        files["viz/function.py"] += "X = 1\n"
        (r,) = deploy(*m.options(functions_dir(files), dry_run=True))
        assert r.details == ["function: code changed, still 1.0.0"]

    def test_a_new_plugin_lists_everything_it_brings(self, real_open_webui, functions_dir):
        m = real_open_webui()
        (r,) = deploy(*m.options(functions_dir(versioned("1.0.0")), dry_run=True))
        assert r.details == ["function: new (1.0.0)", "tool `viz`: new (1.0)", "skill `draw`: new"]

    def test_the_source_commit_is_recorded_and_reported(self, real_open_webui, functions_dir):
        m = self.deployed(real_open_webui, functions_dir(sourced()))
        assert m.state["up"]["meta"]["sources"] == {REPO_GIT: PINNED}
        again = deploy(*m.options(functions_dir(sourced()), sources=Sources(repo_fetcher)))
        assert again[0].action == "unchanged" and again[0].details == []
        moved = deploy(
            *m.options(functions_dir(sourced(LATEST)), sources=Sources(repo_fetcher), dry_run=True)
        )
        assert moved[0].details == [
            "tool `up`: 1.0 -> 2.0",
            f"source {REPO_GIT}: {PINNED[:7]} -> {LATEST[:7]}",
        ]

    def test_latest_reports_against_the_latest_commits_and_changes_no_file(
        self, real_open_webui, functions_dir
    ):
        d = functions_dir(sourced())
        m = self.deployed(real_open_webui, d)
        before = (d / "up" / "plugin.yaml").read_text()
        looked_up = []
        res = deploy(
            *m.options(
                d,
                sources=Sources(
                    repo_fetcher, lookup=lambda git, ref: looked_up.append((git, ref)) or LATEST
                ),
                dry_run=True,
                latest=True,
            )
        )
        assert looked_up == [(REPO_GIT, "main")]
        assert res[0].action == "would update"
        assert res[0].details == [
            "tool `up`: 1.0 -> 2.0",
            f"source {REPO_GIT}: {PINNED[:7]} -> {LATEST[:7]} "
            f"(latest of main; plugin.yaml pins {PINNED[:7]})",
        ]
        assert render_report(res, True, latest=True).startswith("Dry run at the latest commits:")
        assert (d / "up" / "plugin.yaml").read_text() == before
        assert not any("/update" in c for c in m.calls[-3:])

    def test_latest_without_a_dry_run_is_refused(self, real_open_webui, functions_dir):
        m = real_open_webui()
        with pytest.raises(OwppError, match="only goes with --dry-run"):
            deploy(*m.options(functions_dir(sourced()), latest=True))
        assert m.calls == []


# ---- signing in -----------------------------------------------------------------------


class TestSignIn:
    """Without an API key, the deploy signs in: with a user name and password (Open-WebUI's own
    accounts, then LDAP), with an OIDC token, or with nothing."""

    def run(self, m, directory, **creds):
        target = m.options(directory, api_key="", **creds)
        how = sign_in(target.instance)
        return how, deploy(*target)

    def test_an_api_key_is_used_as_it_is(self, open_webui):
        m = open_webui()
        instance = m.instance()
        assert sign_in(instance) == "an API key" and instance.api_key == "sk-good"
        assert not any("/auths/" in c for c in m.calls)

    def test_user_name_and_password(self, real_open_webui, demo):
        m = real_open_webui()
        email = m.owui.admin.email
        how, res = self.run(m, demo, username=email, password=PASSWORD)
        assert how == f"user {email}" and res[0].action.startswith("created")
        assert m.calls[0] == "POST /api/v1/auths/signin"

    @pytest.mark.parametrize(
        "creds, message",
        [
            ({}, "OPEN_WEBUI_API_KEY.*OPEN_WEBUI_USERNAME.*OIDC"),
            ({"username": "ada"}, "go together"),
            ({"username": "ADMIN", "password": "no"}, "with a password .*400.*with LDAP"),
            ({"username": "ADA", "password": PASSWORD}, "not an admin"),
            ({"oidc_token": "t"}, "ENABLE_OAUTH_TOKEN_EXCHANGE=true"),
        ],
        ids=["nothing", "half", "wrong password", "not an admin", "OIDC that is off"],
    )
    def test_a_refusal_says_why_and_touches_no_function(
        self, real_open_webui, demo, creds, message
    ):
        m = real_open_webui()
        emails = {"ADMIN": m.owui.admin.email, "ADA": m.owui.add_user("Ada").email}
        if creds.get("username") in emails:
            creds = {**creds, "username": emails[creds["username"]]}
        with pytest.raises(OwppError, match=message):
            self.run(m, demo, **creds)
        assert not any("/functions" in c for c in m.calls)

    def test_the_environment_names(self):
        opts = instance_from_env(
            {
                "OPEN_WEBUI_URL": "http://x/",
                "OPEN_WEBUI_API_KEY": "sk-secret-key",
                "OPEN_WEBUI_USERNAME": "u",
                "OPEN_WEBUI_PASSWORD": "secret-password",
                "OPEN_WEBUI_OIDC_TOKEN": "secret-token",
                "OPEN_WEBUI_OAUTH_PROVIDER": "google",
            }
        )
        assert (opts.base_url, opts.api_key, opts.username) == ("http://x", "sk-secret-key", "u")
        assert (opts.password, opts.oidc_token, opts.oauth_provider) == (
            "secret-password",
            "secret-token",
            "google",
        )
        assert "secret" not in repr(opts)  # no credential in a log or a traceback


def warning_for(target):
    return iframe_sandbox_warning(target.instance, plugins_for(target.choices))


class TestIframeRequirementWarning:
    @pytest.fixture
    def needs_it(self, functions_dir):
        """The plugin `demo`, which needs the setting, and `other`, which does not."""
        return functions_dir(
            {
                "demo/plugin.yaml": "function:\n  title: Demo\nrequires:\n"
                "  iframe_sandbox_allow_same_origin: true\n",
                "demo/function.py": EVENT,
                "other.py": FILTER,
            }
        )

    def test_no_requirement_never_reads_the_admin_config(self, real_open_webui, demo, needs_it):
        m = real_open_webui()
        assert warning_for(m.options(demo)) is None
        assert warning_for(m.options(needs_it, only=["other"])) is None
        assert m.calls == []

    def test_setting_on_means_no_warning(self, real_open_webui, needs_it):
        m = real_open_webui()
        m.owui.config["ui.default_interface_settings"] = {"iframeSandboxAllowSameOrigin": True}
        assert warning_for(m.options(needs_it)) is None
        assert m.calls == ["GET /api/v1/auths/admin/config"]

    def test_missing_setting_warns_but_the_deploy_still_writes(
        self, real_open_webui, needs_it, capsys
    ):
        m = real_open_webui()  # Open-WebUI's own defaults: the setting is off
        assert run_deploy(*m.options(needs_it), env={}) == 0
        out = capsys.readouterr().out
        assert "Warning:" in out and "iframe Sandbox Allow Same Origin" in out
        assert "DEFAULT_INTERFACE_SETTINGS" in out and "Deploying anyway." in out
        assert m.calls[0] == "GET /api/v1/auths/admin/config"
        assert CREATE in m.calls


class TestTheEventsNeedANewEnoughOpenWebUI:
    """A function that listens for an event Open-WebUI 0.14.0 renamed never hears it on an older
    Open-WebUI, so the deploy refuses it (against the fake, which says its own version)."""

    @pytest.fixture
    def listens(self, functions_dir):
        return functions_dir(
            {
                "demo/plugin.yaml": "function:\n  title: Demo\ninclude: [events]\n",
                "demo/function.py": "from owpp.lib import PluginEvents, on\n\n\n"
                'class Event(PluginEvents):\n    @on("function.enabling")\n'
                "    async def h(self):\n        pass\n",
            }
        )

    @pytest.mark.parametrize("dry_run", [False, True])
    def test_an_older_open_webui_is_refused_and_nothing_is_written(
        self, open_webui, listens, capsys, dry_run
    ):
        m = open_webui(version="0.13.5")
        assert run_deploy(*m.options(listens, dry_run=dry_run), env={}) == 1
        err = capsys.readouterr().err
        assert "Open-WebUI 0.13.5 never sends the events" in err
        assert "`demo` (function.enabling)" in err and "owpp 0.9" in err
        assert CREATE not in m.calls

    # None: an Open-WebUI that does not say its version.
    @pytest.mark.parametrize("version", ["0.14.0", "0.14.1", "0.15.0", "1.0.0", None])
    def test_the_release_that_sends_the_new_names_and_newer_ones_deploy(
        self, open_webui, listens, version
    ):
        m = open_webui(version=version)
        assert run_deploy(*m.options(listens), env={}) == 0
        assert CREATE in m.calls

    def test_a_function_that_listens_for_no_renamed_event_deploys_to_an_older_one(
        self, open_webui, demo
    ):
        m = open_webui(version="0.13.5")
        assert run_deploy(*m.options(demo), env={}) == 0
        assert CREATE in m.calls and "GET /api/version" not in m.calls


class TestWhoOwnsSources:
    """Whoever makes a Sources closes it: a deploy is given one and leaves it open."""

    def test_the_choices_need_one(self):
        with pytest.raises(TypeError, match="sources"):
            Choices()

    def test_a_deploy_does_not_close_it(self, open_webui, demo):
        target = open_webui().options(demo)
        assert run_deploy(*target, env={}) == 0
        assert not target.choices.sources.closed


class TestEditedToolWarning:
    """A tool that a function installed, and that someone changed in Open-WebUI since (by hand,
    or the assistant with `manage_tool`): the function replaces the change at its next sync, so
    the deploy says so first."""

    def test_only_a_tool_changed_in_open_webui_is_named_and_the_deploy_still_writes(
        self, real_open_webui, functions_dir, capsys
    ):
        """The report warns that the next sync replaces the change, and that the tool's history
        keeps it. The deploy still writes."""
        m = real_open_webui()
        from open_webui.models.tools import Tools

        opts = m.options(
            functions_dir(
                {
                    "demo/plugin.yaml": "function:\n  title: Demo\ntool:\n  id: demo_tool\n"
                    "  file: tool.py\n",
                    "demo/function.py": EVENT,
                    "demo/tool.py": "class Tools:\n    async def hello(self) -> str:\n"
                    "        return 'hi'\n",
                }
            )
        )

        def warning():
            return edited_tools_warning(opts.instance, plugins_for(opts.choices))

        assert warning() is None, "the tool is not there yet"
        assert run_deploy(*opts, env={}) == 0
        tool = m.owui.run(Tools.get_tool_by_id("demo_tool"))
        assert tool is not None, "the sync installed it"
        assert warning() is None, "nobody changed it"

        # Change the code and keep the meta, as `manage_tool` does.
        changed = {"content": tool.content.replace("'hi'", "'hello'")}
        m.owui.run(Tools.update_tool_by_id("demo_tool", changed))
        assert warning().startswith(
            "Warning: tool `demo_tool` (plugin `demo`) was changed in Open-WebUI"
        )
        assert "history" in warning()
        capsys.readouterr()
        assert run_deploy(*opts, env={}) == 0
        assert "tool `demo_tool` (plugin `demo`) was changed" in capsys.readouterr().out

    def test_a_plugin_without_tools_reads_no_tool(self, real_open_webui, demo):
        m = real_open_webui()
        opts = m.options(demo)
        assert edited_tools_warning(opts.instance, plugins_for(opts.choices)) is None
        assert not any("/tools/" in c for c in m.calls)
