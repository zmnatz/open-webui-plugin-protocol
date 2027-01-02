"""Who may reach a plugin's routes: declared in plugin.yaml, enforced by the routes library.

Real FastAPI does the dependency resolution; only Open-WebUI's session check and its function
table are stubbed. Every route needs a signed-in user unless a mount says `public` in so many words."""

from __future__ import annotations

import json
import re
import sys
import time
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from conftest import EVENT, FN, write_plugin
from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from owpp.bundle import bundle_function
from owpp.errors import OwppError

USER = {"Authorization": "Bearer user-token"}
ADMIN = {"Authorization": "Bearer admin-token"}
PENDING = {"Authorization": "Bearer pending-token"}
ROLES = {"user-token": "user", "admin-token": "admin", "pending-token": "pending"}

PAGE = {"Accept": "text/html,application/xhtml+xml"}  # a browser opening the address
TRUSTED = {"X-Trusted-Email": "user@example.com"}  # what a trusted-header proxy adds
TRUSTED_ADMIN = {"X-Trusted-Email": "admin@example.com"}

ROUTES = f"{FN}include: [routes]\n"


class Site:
    """A stand-in Open-WebUI: an app, a session check, and the function table."""

    def __init__(self, stand_ins, folder):
        site = self
        self.folder = folder
        self.loaded = 0
        self.app = FastAPI()
        self.active = True
        self.lookups = 0
        self.signins = 0
        self.signin_broken = False
        self.chats: dict = {}  # chat id -> {user id: {"read", "write"}}
        self.chat_checks: list = []

        async def get_current_user(request, response, background_tasks, auth_token):
            site.lookups += 1
            role = ROLES.get(getattr(auth_token, "credentials", None))
            if role is None:
                raise HTTPException(status_code=401, detail="Not authenticated")
            return SimpleNamespace(id=f"{role}-1", role=role)

        class Chats:
            @staticmethod
            async def has_chat_access(chat_id, user, permission="read"):
                site.chat_checks.append((chat_id, user.id, permission))
                return permission in site.chats.get(chat_id, {}).get(user.id, set())

        class Functions:
            @staticmethod
            async def get_function_by_id(function_id):
                return SimpleNamespace(is_active=site.active)

            @staticmethod
            async def get_function_valves_by_id(function_id):
                return {}

        @self.app.post("/api/v1/auths/signin")
        async def signin(request: Request):
            """Open-WebUI's sign-in with empty credentials, which works when a proxy sends a trusted header."""
            site.signins += 1
            if site.signin_broken:
                raise HTTPException(status_code=500, detail="broken")
            who = request.headers.get("x-trusted-email", "").split("@")[0]
            if who not in ("user", "admin", "pending"):
                raise HTTPException(status_code=400, detail="Invalid trusted header")
            reply = JSONResponse({"token": f"{who}-token", "token_type": "Bearer"})
            reply.set_cookie("token", f"{who}-token", httponly=True)
            return reply

        stand_ins(
            {
                "open_webui.main": {"app": self.app},
                "open_webui.utils.auth": {"get_current_user": get_current_user},
                "open_webui.models.functions": {"Functions": Functions},
                "open_webui.models.chats": {"Chats": Chats},
                "open_webui.env": {"WEBUI_SECRET_KEY": "test-secret"},
            }
        )

    def load(self, manifest=ROUTES, code=EVENT, files=None, plugin_id="demo"):
        """Load a plugin as Open-WebUI does, in a new module each time. Returns its names."""
        self.loaded += 1
        folder = self.folder / str(self.loaded) / plugin_id
        write_plugin(folder, {"plugin.yaml": manifest, "function.py": code, **(files or {})})
        ns: dict = {"__name__": f"function_{plugin_id}_" + "0" * 32}
        exec(compile(bundle_function(folder), f"{plugin_id}.py", "exec"), ns)
        return ns

    def mounted(self, code, **kwargs):
        """Load a plugin and mount its `router` at /demo."""
        ns = self.load(code=code)
        ns["plugin_mount"](self.app, ns["router"], "/demo", **kwargs)
        return ns

    def page(self, **kwargs):
        """Load a plugin and mount /demo/page, which says who asks."""
        ns = self.load()
        router = APIRouter()

        @router.get("/demo/page")
        async def page(request: Request):
            user = await ns["plugin_user"](request)
            return {"who": user.role if user else None}

        ns["plugin_mount"](self.app, router, "/demo", **kwargs)
        return ns

    def get(self, path, *headers):
        # Redirects are not followed: a redirect to the login page is what is being looked at.
        merged = {name: value for given in headers for name, value in given.items()}
        return TestClient(self.app, follow_redirects=False).get(path, headers=merged)

    def status(self, path, *headers):
        return self.get(path, *headers).status_code


@pytest.fixture
def site(stand_ins, tmp_path):
    return Site(stand_ins, tmp_path)


def mount_at(ns, site, path, name="", access=None):
    """Mount one route whose handler belongs to the plugin's own module, as a real plugin's does."""
    router = APIRouter()
    router.add_api_route(path, eval(f"lambda: {{'at': {path!r}}}", ns), methods=["GET"])
    ns["plugin_mount"](site.app, router, path, name=name, access=access)


class TestEveryRouteNeedsASignedInUser:
    def test_the_default_is_any_signed_in_user(self, site):
        site.page()
        assert site.get("/demo/page", USER).json() == {"who": "user"}
        assert site.get("/demo/page", ADMIN).json() == {"who": "admin"}
        for nobody in ({}, PENDING, {"Authorization": "Bearer no"}, {"Authorization": "Basic a"}):
            assert site.status("/demo/page", nobody) == 401, nobody

    @pytest.mark.parametrize(
        "access",
        ["none", "anyone", "Public", "PUBLIC", " public", "true", True, False, "", 0, type(None)],
    )
    def test_only_the_exact_word_public_opens_a_mount(self, site, access):
        ns = site.load()
        with pytest.raises(ValueError, match="exactly that word"):
            mount_at(ns, site, "/demo/page", access=access)
        with pytest.raises(ValueError, match="exactly that word"):
            ns["plugin_guard"](access)

    def test_disabled_answers_404_before_asking_who_you_are(self, site):
        site.page()
        site.active = False
        assert site.status("/demo/page") == site.status("/demo/page", ADMIN) == 404


MARKED = """from fastapi import APIRouter

class Event:
    pass

router = APIRouter()


@router.get("/demo/open")
async def open_page():
    return {"ok": True}


@router.get("/demo/user")
async def user_page(user: PluginUser):
    return {"role": user.role}


@router.get("/demo/admin")
async def admin_page(user: PluginAdmin):
    return {"role": user.role}
"""


class TestMarkingARoute:
    """`user: PluginAdmin` on a handler makes that route admin-only; the handler gets the user."""

    def test_one_admin_route_in_a_plugin_that_is_otherwise_open_to_users(self, site):
        site.mounted(MARKED)
        assert site.status("/demo/open", USER) == 200
        assert site.get("/demo/user", USER).json() == {"role": "user"}
        assert site.get("/demo/user", ADMIN).json() == {"role": "admin"}
        assert site.status("/demo/admin") == 401
        assert site.status("/demo/admin", USER) == 403
        site.lookups = 0
        assert site.get("/demo/admin", ADMIN).json() == {"role": "admin"}
        assert site.lookups == 1, "the mount's guard and the marker share one lookup"

        site.active = False
        for path in ("/demo/user", "/demo/admin"):
            assert site.status(path, ADMIN) == 404, "a marked route needs the function enabled"

    def test_a_marker_cannot_loosen_what_the_mount_requires(self, site):
        site.mounted(MARKED, access="admin")
        assert site.status("/demo/user", USER) == 403  # PluginUser inside an admin mount
        assert site.status("/demo/open", USER) == 403
        assert site.status("/demo/user", ADMIN) == 200

    def test_there_is_no_marker_for_a_public_route(self, site):
        levels = ("User", "Admin", "Public", "Anyone", "Anonymous")
        marks = {f"Plugin{level}" for level in levels} & set(site.load())
        assert marks == {"PluginUser", "PluginAdmin"}


CHATS = """from typing import Annotated

from fastapi import APIRouter, Depends

class Event:
    pass

router = APIRouter()


@router.get("/demo/write/{chat_id}")
async def write_page(chat_id: WritableChat):
    return {"chat": chat_id}


@router.get("/demo/read/{chat_id}")
async def read_page(chat_id: ReadableChat):
    return {"chat": chat_id}


@router.get("/demo/other/{cid}")
async def other_name(cid: Annotated[str, Depends(plugin_chat_guard("read", "cid"))]):
    return {"chat": cid}


@router.get("/demo/nochat")
async def no_chat_here(chat: WritableChat):
    return {}
"""


class TestChatAccessMarker:
    """`chat_id: WritableChat` runs only for a signed-in user who can write to that chat."""

    @pytest.fixture(autouse=True)
    def mounted(self, site):
        site.mounted(CHATS)
        site.chats = {"c1": {"user-1": {"read", "write"}, "admin-1": {"read"}}}

    def test_write_needs_write_and_read_needs_read(self, site):
        assert site.get("/demo/write/c1", USER).json() == {"chat": "c1"}
        assert site.get("/demo/read/c1", ADMIN).json() == {"chat": "c1"}
        # A 404 does not reveal that the chat is there: the admin may only read it.
        assert site.status("/demo/write/c1", ADMIN) == 404
        assert site.status("/demo/write/c2", USER) == 404  # a chat that does not exist
        assert {("c1", "admin-1", "write"), ("c1", "admin-1", "read")} <= set(site.chat_checks)

    def test_a_signed_in_user_is_still_required(self, site):
        assert site.status("/demo/write/c1") == site.status("/demo/write/c1", PENDING) == 401
        assert site.chat_checks == []  # no chat was looked up for nobody

    @pytest.mark.parametrize(
        "chat_id", ["temporary:sid:0b9f3f2e-1c5d-4f5e-9a39-2a8f1c7d3e10", "local:abc"]
    )
    def test_a_temporary_chat_has_no_record_so_any_signed_in_user_passes(self, site, chat_id):
        assert site.get(f"/demo/write/{chat_id}", USER).json() == {"chat": chat_id}
        assert site.chat_checks == []
        assert site.status(f"/demo/write/{chat_id}") == 401

    def test_a_disabled_function_serves_nothing(self, site):
        site.active = False
        assert site.status("/demo/write/c1", USER) == 404

    def test_the_path_parameter_may_have_another_name(self, site):
        assert site.get("/demo/other/c1", USER).json() == {"chat": "c1"}
        assert site.status("/demo/other/c2", USER) == 404

    def test_a_route_without_the_path_parameter_fails_loudly(self, site):
        client = TestClient(site.app, raise_server_exceptions=False)
        assert client.get("/demo/nochat", headers=USER).status_code == 500

    @pytest.mark.parametrize("permission", ["admin", "delete", "", None])
    def test_only_read_and_write_are_permissions(self, site, permission):
        with pytest.raises(ValueError, match="'read' or 'write'"):
            site.load()["plugin_chat_guard"](permission)


class TestSomeoneWithNoSessionIsNotJustTurnedAway:
    """Opening a page without having visited the app's home page first: sign them in if the system
    does that by itself (trusted headers, auth off), else send them to the login page and back."""

    def test_a_trusted_header_signs_them_in_and_the_browser_gets_the_session(self, site):
        site.page()
        reply = site.get("/demo/page", PAGE, TRUSTED)
        assert reply.status_code == 200 and reply.json() == {"who": "user"}
        assert "token=user-token" in reply.headers["set-cookie"]
        assert site.signins == 1

    def test_on_an_admin_page_a_non_admin_is_refused_not_redirected(self, site):
        site.page(access="admin")
        assert site.get("/demo/page", PAGE, TRUSTED_ADMIN).json() == {"who": "admin"}
        assert site.status("/demo/page", PAGE, TRUSTED) == 403

    def test_without_one_the_browser_is_sent_to_the_login_page_and_back(self, site):
        """To where they were going, with its query."""
        site.page()
        reply = site.get("/demo/page", PAGE)
        assert reply.status_code == 302
        assert reply.headers["location"] == "/auth?redirect=%2Fdemo%2Fpage"
        reply = site.get("/demo/page?chat=a%20b&x=1", PAGE)
        query = parse_qs(urlsplit(reply.headers["location"]).query)
        assert query["redirect"] == ["/demo/page?chat=a%20b&x=1"]

    @pytest.mark.parametrize(
        "path, expected",
        [("//evil.example.com/x", "%2Fevil.example.com%2Fx"), ("///a", "%2Fa"), ("/ok", "%2Fok")],
    )
    def test_the_address_sent_to_the_login_page_can_never_point_off_site(
        self, site, path, expected
    ):
        request = SimpleNamespace(url=SimpleNamespace(path=path, query=""))
        assert site.load()["_login_url"](request) == f"/auth?redirect={expected}"

    def test_if_the_automatic_sign_in_fails_it_is_the_login_page_not_an_error(self, site):
        site.page()
        # A pending account does not loop.
        assert site.status("/demo/page", PAGE, {"X-Trusted-Email": "pending@example.com"}) == 302
        assert site.signins == 1
        site.signin_broken = True
        assert site.status("/demo/page", PAGE, TRUSTED) == 302

    def test_an_existing_session_is_used_and_no_sign_in_is_attempted(self, site):
        site.page()
        assert site.status("/demo/page", PAGE, USER) == 200
        assert site.signins == 0

    def test_an_api_call_gets_a_401_and_no_session_is_minted_for_it(self, site):
        site.page()
        reply = site.get("/demo/page", {"Accept": "application/json"}, TRUSTED)
        assert reply.status_code == 401 and "location" not in reply.headers
        assert site.signins == 0 and "set-cookie" not in reply.headers

    def test_a_page_in_an_iframe_is_signed_in_if_it_can_be_but_never_redirected(self, site):
        """A login page inside a sandboxed panel would be useless."""
        site.page()
        frame = {**PAGE, "Sec-Fetch-Dest": "iframe"}
        assert site.status("/demo/page", frame, TRUSTED) == 200
        reply = site.get("/demo/page", frame)
        assert reply.status_code == 401 and "location" not in reply.headers

    def test_a_disabled_function_is_a_404_before_anything_is_tried(self, site):
        site.page()
        site.active = False
        assert site.status("/demo/page", PAGE, TRUSTED) == 404
        assert site.signins == 0

    def test_a_marked_route_works_after_an_automatic_sign_in(self, site):
        site.mounted(MARKED)
        assert site.get("/demo/admin", PAGE, TRUSTED_ADMIN).json() == {"role": "admin"}
        assert site.status("/demo/admin", PAGE, TRUSTED) == 403
        assert site.signins == 2

    def test_a_chat_marked_route_works_after_an_automatic_sign_in(self, site):
        site.mounted(CHATS)
        site.chats = {"c1": {"user-1": {"read", "write"}}}
        assert site.get("/demo/write/c1", PAGE, TRUSTED).json() == {"chat": "c1"}
        assert site.status("/demo/write/c1", PAGE) == 302

    def test_the_static_files_do_the_same(self, site):
        site.load(FN, files={"static/index.html": "<p>hi</p>\n"})
        assert site.get("/demo/", PAGE, TRUSTED).text == "<p>hi</p>\n"
        assert site.status("/demo/", PAGE) == 302


def test_two_mounts_can_differ(site):
    """plugin_mount(access=...): user (the default), admin or, on purpose, public. The plugin's
    code has no check."""
    ns = site.page(access="admin")
    mount_at(ns, site, "/demo/open", name="open", access="user")
    assert site.status("/demo/open", USER) == 200
    assert site.status("/demo/open") == 401  # still not public
    assert site.status("/demo/page") == 401
    assert site.status("/demo/page", USER) == 403
    assert site.status("/demo/page", ADMIN) == 200


class TestStaticFiles:
    FILES = {"static/app.js": "console.log(1)\n", "static/index.html": "<p>hi</p>\n"}

    @pytest.mark.parametrize("static", ["", "static: {}\n"])
    def test_they_need_a_signed_in_user_by_default(self, site, static):
        site.load(FN + static, files=self.FILES)
        assert site.status("/demo/app.js") == site.status("/demo/") == 401
        response = site.get("/demo/app.js", USER)
        assert response.status_code == 200 and response.text == "console.log(1)\n"
        assert site.get("/demo/", USER).text == "<p>hi</p>\n"
        site.active = False
        assert site.status("/demo/app.js", ADMIN) == 404

    def test_public_serves_people_who_are_not_signed_in(self, site):
        site.load(f"{FN}static: {{access: public}}\n", files=self.FILES)
        for who in ({}, USER, ADMIN):
            assert site.get("/demo/app.js", who).text == "console.log(1)\n"
        assert site.get("/demo/", PAGE).text == "<p>hi</p>\n"  # no redirect, no sign-in attempt
        assert site.signins == 0 and site.lookups == 0
        site.active = False
        assert site.status("/demo/app.js") == 404, "still switched off with the function"


class TestAPublicMount:
    """access="public": the one level that needs no one. Deliberate, in so many words, and per mount."""

    def test_it_asks_nobody_and_is_a_property_of_the_mount_not_of_the_plugin(self, site):
        ns = site.load()
        mount_at(ns, site, "/hook", name="hook", access="public")
        mount_at(ns, site, "/inbox", name="inbox")
        for who in ({}, USER, ADMIN):
            assert site.get("/hook", who).json() == {"at": "/hook"}
        reply = site.get("/hook", PAGE, TRUSTED)
        assert reply.status_code == 200 and "set-cookie" not in reply.headers
        assert site.lookups == 0 and site.signins == 0

        assert site.status("/inbox") == 401  # the neighbouring mount is as guarded as ever
        assert site.status("/inbox", USER) == 200
        site.active = False
        assert site.status("/hook") == 404, "a disabled function serves nothing, even publicly"

    def test_a_marker_on_a_route_of_a_public_mount_still_asks_for_more(self, site):
        site.mounted(MARKED, access="public")
        assert site.get("/demo/open").json() == {"ok": True}  # unmarked: open to everyone
        assert site.status("/demo/user") == 401  # PluginUser: signed in
        assert site.get("/demo/user", USER).json() == {"role": "user"}
        assert site.status("/demo/admin", USER) == 403  # PluginAdmin: an admin
        assert site.get("/demo/admin", ADMIN).json() == {"role": "admin"}

    def test_a_handler_can_still_see_who_is_there_if_anyone_is(self, site):
        site.page(access="public")
        assert site.get("/demo/page").json() == {"who": None}
        assert site.get("/demo/page", ADMIN).json() == {"who": "admin"}


class TestARouteThatCannotCarryASession:
    """A sandboxed iframe sends no cookies. It may replace the sign-in check with its own guard,
    which has to verify a credential minted from a login; the function still has to be enabled."""

    def test_the_token_stands_in_for_the_session(self, site):
        async def token_guard(chat_id: str, t: str = ""):
            if t != f"minted-for-{chat_id}":
                raise HTTPException(status_code=404)

        api = APIRouter()
        api.add_api_route("/demo/api/{chat_id}", lambda chat_id: {"chat": chat_id}, methods=["GET"])
        site.load()["plugin_mount"](site.app, api, "/demo", name="api", guard=token_guard)
        assert site.get("/demo/api/c1?t=minted-for-c1").json() == {"chat": "c1"}
        assert site.status("/demo/api/c1?t=minted-for-c2") == 404
        assert site.status("/demo/api/c1") == 404
        site.active = False
        assert site.status("/demo/api/c1?t=minted-for-c1") == 404

    def test_access_and_guard_are_exclusive(self, site):
        mount = site.load()["plugin_mount"]
        with pytest.raises(ValueError, match="access or guard"):
            mount(site.app, APIRouter(), "/demo", access="user", guard=lambda: None)


class TestTheStaticSectionOfTheManifest:
    FILES = {"function.py": EVENT, "static/a.txt": "a"}

    @pytest.mark.parametrize(
        "section, message",
        [
            (f"static: {{access: {access}}}", "exactly one of those words")
            for access in ("none", "anyone", "false", "true", "0", "Public", "PUBLIC")
        ]
        + [
            ("static: [admin]", "must be a mapping"),
            ("static: {open: true}", "unknown key open"),
            # Each old key set a level. Ignoring one would leave an author believing a plugin is
            # admin-only while it is open to every signed-in user.
            (
                "routes: {access: admin}",
                r"`routes:` is gone.*user: PluginAdmin.*static: \{access: admin\}",
            ),
            ("public: {access: admin}", r"`public:` is now `static:`.*templates/"),
        ],
    )
    def test_refuses(self, bundled, section, message):
        with pytest.raises(OwppError, match=message):
            bundled(f"{FN}{section}\n", self.FILES)

    @pytest.mark.parametrize(
        "section, access",
        [("", "user")]
        + [(f"static: {{access: {level}}}\n", level) for level in ("admin", "user", "public")],
    )
    def test_the_level_is_embedded(self, bundled, section, access):
        code = bundled(FN + section, self.FILES).content
        data = re.search(r'_STATIC = _json\.loads\((".*")\)\n', code).group(1)
        assert json.loads(json.loads(data))["access"] == access


class TestNothingMountsStraightOntoTheApp:
    """Routes added to the app directly would skip the sign-in check, so the bundler refuses them."""

    ADDS = "skips the sign-in check"
    # Editing app.routes adds or removes routes as surely as include_router does (Theme Designer
    # Pro's original inserts its routes there), and removing can take away Open-WebUI's own.
    EDITS = r"app's route list.*skip the sign-in check"

    @pytest.mark.parametrize(
        "line, message",
        [
            ("app.include_router(router)", ADDS),
            ("__app__.include_router(router)", ADDS),
            ("request.app.add_api_route('/x', handler)", ADDS),
            ("__request__.app.mount('/x', sub)", ADDS),
            ("app.router.add_api_route('/x', handler)", ADDS),
            ("application.add_route('/x', handler)", ADDS),
            ("app.routes.insert(0, route)", EDITS),
            ("__app__.routes.append(route)", EDITS),
            ("app.router.routes.extend([route])", EDITS),
            ("request.app.routes.remove(route)", EDITS),
            ("__request__.app.router.routes.pop()", EDITS),
            ("application.routes.clear()", EDITS),
            ("app.routes[:] = [r for r in app.routes if r is not route]", EDITS),
            ("app.routes[0] = route", EDITS),
            ("app.router.routes = []", EDITS),
            ("app.routes += [route]", EDITS),
            ("del app.routes[0]", EDITS),
        ],
    )
    def test_refused(self, bundled, line, message):
        names = "app, request, __app__, __request__, router, route, handler, sub, application"
        code = f"class Event:\n    def event(self, {names}):\n        {line}\n"
        with pytest.raises(OwppError, match=message):
            bundled(FN, {"function.py": code})

    def test_reading_the_route_list_and_the_sanctioned_ways_are_fine(self, bundled):
        code = (
            "# not app.include_router(router): a comment is not a call\n"
            "from owpp.lib import plugin_mount\n\n\n"
            "class Event:\n"
            "    def event(self, app, routes, router, handler):\n"
            "        n = len(app.routes)\n"
            "        paths = [r.path for r in app.router.routes]\n"
            "        for r in app.routes:\n"
            "            pass\n"
            "        routes.append(1)  # a list of its own\n"
            "        router.add_api_route('/x', handler)\n"
            "        router.include_router(router)\n"
            "        plugin_mount(app, router, '/x')\n"
            "        return n, paths\n"
        )
        assert bundled(ROUTES, {"function.py": code}).type == "event"


class TestAMountsNameIsItsIdentity:
    @pytest.mark.parametrize("name", ["page", ""])
    def test_mounting_a_name_again_at_another_path_drops_the_old_one(self, site, name):
        """A configurable path that changed. The mount without a name is one mount too."""
        ns = site.load()
        mount_at(ns, site, "/old", name=name)
        assert site.status("/old", USER) == 200
        mount_at(ns, site, "/new", name=name)
        assert site.status("/old", USER) == 404
        assert site.get("/new", USER).json() == {"at": "/new"}

    def test_mounts_with_different_names_never_replace_each_other(self, site):
        ns = site.load()
        mount_at(ns, site, "/page", name="page")
        mount_at(ns, site, "/api", name="api")
        mount_at(ns, site, "/page", name="page")  # again: replaced, not doubled
        assert site.status("/page", USER) == site.status("/api", USER) == 200
        mounts = [getattr(r, "plugin_mount_name", None) for r in site.app.router.routes]
        assert mounts.count("page") == 1 and mounts.count("api") == 1

    def test_a_reload_replaces_the_functions_own_mount_and_never_anothers(self, site):
        """Open-WebUI loads a function again under the same id, in a new module."""
        mount_at(site.load(plugin_id="other"), site, "/theirs")
        mount_at(site.load(), site, "/mine-1")
        mount_at(site.load(), site, "/mine-2")
        assert site.status("/theirs", USER) == site.status("/mine-2", USER) == 200
        assert site.status("/mine-1", USER) == 404


class TestTokens:
    """plugin_token: what a route that cannot carry a session checks with `guard=`."""

    @pytest.fixture
    def tokens(self, site):
        def load(plugin_id="demo"):
            ns = site.load(plugin_id=plugin_id)
            return ns["plugin_token"], ns["plugin_check_token"]

        return load

    def test_a_token_is_good_for_its_subject_only(self, tokens):
        mint, check = tokens()
        token = mint("chat-1")
        assert check(token, "chat-1") is True
        assert check(token, "chat-2") is False

    def test_it_expires(self, tokens, monkeypatch):
        mint, check = tokens()
        now = time.time()
        token = mint("c", hours=2)
        monkeypatch.setattr(time, "time", lambda: now + 3600)
        assert check(token, "c") is True
        monkeypatch.setattr(time, "time", lambda: now + 2 * 3600 + 5)
        assert check(token, "c") is False

    def test_it_cannot_be_forged_or_stretched(self, tokens):
        mint, check = tokens()
        prefix, expiry, mac = mint("c").split(".")
        later = f"{prefix}.{int(expiry) + 9999}.{mac}"  # with the same signature
        assert check(later, "c") is False
        assert check(f"{prefix}.{expiry}.{mac[:-2]}AA", "c") is False
        for junk in ("", "x", "s.1", "s.x.y", "s.1.2.3", None, 5, "a.b.c"):
            assert check(junk, "c") is False

    def test_a_reload_still_accepts_them_and_another_function_does_not(self, tokens):
        mint, check = tokens()
        token = mint("c")
        _, check_after_reload = tokens()
        _, check_in_another = tokens("another")
        assert check(token, "c") is check_after_reload(token, "c") is True
        assert check_in_another(token, "c") is False

    def test_it_depends_on_the_servers_secret(self, tokens):
        mint, check = tokens()
        token = mint("c")
        sys.modules["open_webui.env"].WEBUI_SECRET_KEY = "a different secret"
        assert check(token, "c") is False

    @pytest.mark.parametrize("hours", [0, -1])
    def test_a_token_must_last_some_time(self, tokens, hours):
        mint, _ = tokens()
        with pytest.raises(ValueError):
            mint("c", hours=hours)
