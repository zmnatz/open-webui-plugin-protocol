"""Open-WebUI's HTTP API, as owpp speaks it: signing in and signing up, waiting for the instance
to be healthy, the functions endpoints, the `meta` the deploy stores with each function (and
`owpp import --instance` reads back), and the rewrite Open-WebUI makes to code before it stores it.
The deploy, `owpp import` and `owpp live`'s stack all talk to an instance through an `OpenWebUI`;
the live tests' `Api` is a thin layer over the same one.

Every request goes through a `Fetch`: urllib (`urllib_fetch`) in production, an in-memory
Open-WebUI in owpp's tests. Only the standard library is needed (docs/adr/0003).
"""

from __future__ import annotations

import ast
import json
import ssl
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any, NamedTuple
from urllib.parse import quote

from .errors import OwppError
from .meta import FunctionMeta

FUNCTIONS = "/api/v1/functions"
AUTHS = "/api/v1/auths"

# Stored in each deployed function's meta (meta.managed_by); the only thing pruning acts
# on, so a deploy never touches a function it did not create. Override it per deployment
# (--managed-by / OWPP_MANAGED_BY), and never change it for an instance that already has
# functions deployed: they would look hand-made and stop being pruned.
MANAGED_BY = "open-webui-plugin-protocol"


# ---- the transport ------------------------------------------------------------------


class HttpResponse(NamedTuple):
    status: int
    text: str

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300


# (method, url, headers, body) -> the response, whatever its status. Raises OSError when the
# instance cannot be reached.
Fetch = Callable[[str, str, "dict[str, str] | None", "bytes | None"], HttpResponse]


def urllib_fetch(
    method: str,
    url: str,
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
    context: ssl.SSLContext | None = None,
    timeout: float = 60,
) -> HttpResponse:
    request = urllib.request.Request(url, data=body, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout, context=context) as response:  # noqa: S310 (admin-chosen URL)
            return HttpResponse(response.status, response.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        return HttpResponse(e.code, e.read().decode("utf-8", "replace"))


def _parsed(text: str) -> Any:
    """A response's JSON, its text when it is not JSON, None when it is empty."""
    if not text:
        return None
    try:
        return json.loads(text)
    except ValueError:
        return text


def field_of(obj: Any, key: str) -> Any:
    """`obj[key]` when Open-WebUI answered with an object, else None."""
    return obj.get(key) if isinstance(obj, dict) else None


# ---- what Open-WebUI stores -------------------------------------------------------------


FUNCTION_HOOKS = ("pipe", "pipes", "inlet", "request", "outlet", "stream", "action", "event")


def upgrade_source(content: Any) -> str:
    """Open-WebUI rewrites the import prefixes in the code before it stores it, and writes plain
    `def` tool methods and function hooks as `async def` (utils/plugin.py upgrade_source, in
    Open-WebUI 0.14.0 and newer; the older name of the same function is replace_imports), so
    the stored copy of a file that uses them never equals the file. The deploy compares
    against the rewritten text, and the in-memory fake of the tests stores it."""
    content = str(content or "")
    replacements = {
        "from utils": "from open_webui.utils",
        "from apps": "from open_webui.apps",
        "from main": "from open_webui.main",
        "from config": "from open_webui.config",
    }
    for old, new in replacements.items():
        content = content.replace(old, new)
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return content
    lines = content.split("\n")
    methods = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name in (
            "Tools",
            "Pipe",
            "Filter",
            "Action",
            "Event",
        ):
            # A method the plugin calls as self.name() would hand it a coroutine, so it stays.
            called = {
                n.attr
                for n in ast.walk(node)
                if isinstance(n, ast.Attribute)
                and isinstance(n.value, ast.Name)
                and n.value.id == "self"
            }
            methods += [
                n
                for n in node.body
                if isinstance(n, ast.FunctionDef)
                and not n.decorator_list
                and n.name not in called
                and (
                    n.name in FUNCTION_HOOKS if node.name != "Tools" else not n.name.startswith("_")
                )
                and lines[n.lineno - 1][n.col_offset :].startswith("def ")
            ]
    for node in methods:
        line = lines[node.lineno - 1]
        lines[node.lineno - 1] = f"{line[: node.col_offset]}async {line[node.col_offset :]}"
    # A generator with `yield from` or a returned value cannot be async, so it keeps plain def.
    try:
        compile("\n".join(lines), "<plugin>", "exec")
    except SyntaxError:
        return content
    return "\n".join(lines)


# The older name of upgrade_source (Open-WebUI renamed it); kept so code that imports it by
# that name keeps working.
replace_imports = upgrade_source


# ---- the API -------------------------------------------------------------------------------


class SignInRefused(OwppError):
    """Open-WebUI did not sign in (or sign up) with what it was given; says why, as
    `HTTP <status>: <detail>`."""


def _tls_hint(error: ssl.SSLError) -> str:
    if isinstance(error, ssl.SSLCertVerificationError):
        return (
            f"{error.verify_message or error}: give the CA that signed its certificate with "
            "OPEN_WEBUI_CA_CERT (or --ca-cert)"
        )
    text = str(error)
    if "CERTIFICATE_REQUIRED" in text or "HANDSHAKE_FAILURE" in text:
        return (
            f"{text}: it may want a client certificate, OPEN_WEBUI_CLIENT_CERT (or --client-cert)"
        )
    return text


@dataclass
class OpenWebUI:
    """One Open-WebUI, reached through `fetch`, as the account `token` belongs to (none: only
    signing in and the health check work)."""

    base_url: str
    fetch: Fetch = field(default=urllib_fetch, repr=False)
    token: str = field(default="", repr=False)

    def as_account(self, token: str) -> OpenWebUI:
        return replace(self, token=token)

    # ---- requests

    def _send(self, method: str, path: str, body: Any = None) -> HttpResponse:
        headers = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        return self.fetch(method, f"{self.base_url}{path}", headers, data)

    def request(self, method: str, path: str, body: Any = None) -> tuple[int, Any]:
        """(status, parsed body), on an error too: Open-WebUI says what went wrong in `detail`."""
        res = self._send(method, path, body)
        return res.status, _parsed(res.text)

    def call(self, method: str, path: str, body: Any = None) -> Any:
        """The parsed body; raises OwppError when the status is not a success."""
        res = self._send(method, path, body)
        if not res.ok:
            raise OwppError(f"{method} {path} -> HTTP {res.status}: {res.text[:300]}")
        return _parsed(res.text)

    # ---- version

    def version(self) -> str | None:
        """The instance's version (`/api/version`), or None when it does not say."""
        status, body = self.request("GET", "/api/version")
        version = field_of(body, "version") if 200 <= status < 300 else None
        return version if isinstance(version, str) else None

    # ---- health

    def healthy(self) -> bool:
        """Whether /health answers. Raises OwppError on a TLS failure, which waiting will not fix."""
        try:
            return self.fetch("GET", f"{self.base_url}/health", None, None).ok
        except OSError as e:
            reason = getattr(e, "reason", e)
            if isinstance(reason, ssl.SSLError):
                raise OwppError(f"{self.base_url}: TLS failed ({_tls_hint(reason)})") from e
            return False  # not up yet

    def wait_for_health(
        self,
        attempts: int = 6,
        delay: float = 30.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """Tries /health `attempts` times, `delay` seconds apart. Open-WebUI may still be
        starting: a deploy's stack redeploys on the same push, and `owpp live` has just started
        its container."""
        for i in range(attempts):
            if self.healthy():
                return
            if i < attempts - 1:
                sleep(delay)
        raise OwppError(f"{self.base_url}/health did not answer in time")

    # ---- signing in and signing up

    def _session(self, path: str, body: dict) -> dict:
        res = self.as_account("")._send("POST", f"{AUTHS}{path}", body)
        data = _parsed(res.text)
        if res.ok and isinstance(data, dict) and data.get("token"):
            return data
        detail = field_of(data, "detail")
        raise SignInRefused(f"HTTP {res.status}{f': {detail}' if detail else ''}")

    def sign_in(self, email: str, password: str) -> dict:
        """Open-WebUI's own accounts (both empty: an open sign-in, which it answers when sign-in
        is off or a proxy adds the trusted email header). The session: token, role, email…"""
        return self._session("/signin", {"email": email, "password": password})

    def sign_in_ldap(self, user: str, password: str) -> dict:
        return self._session("/ldap", {"user": user, "password": password})

    def exchange_oidc(self, provider: str, token: str) -> dict:
        """An OIDC token for a session; the instance must set ENABLE_OAUTH_TOKEN_EXCHANGE=true."""
        return self._session(f"/oauth/{provider}/token/exchange", {"token": token})

    def sign_up(self, name: str, email: str, password: str) -> dict:
        """A new account; on a fresh instance the first is its admin."""
        return self._session("/signup", {"name": name, "email": email, "password": password})

    def add_user(self, name: str, email: str, password: str, role: str = "user") -> Any:
        """An account added by the admin this is signed in as."""
        return self.call(
            "POST",
            f"{AUTHS}/add",
            {"name": name, "email": email, "password": password, "role": role},
        )

    def admin_config(self) -> Any:
        return self.call("GET", f"{AUTHS}/admin/config")

    # ---- functions

    def functions(self) -> list[dict]:
        """Every function, without its `content` (function() has it)."""
        return self.call("GET", f"{FUNCTIONS}/list")

    def function(self, function_id: str) -> Any:
        """One function, with its code. One that is not there is a 401, as unauthorised is."""
        return self.call("GET", f"{FUNCTIONS}/id/{function_id}")

    def tool(self, tool_id: str) -> dict | None:
        """One workspace tool, with its code and meta, or None when it is not there."""
        status, body = self.request("GET", f"/api/v1/tools/id/{tool_id}")
        return body if 200 <= status < 300 and isinstance(body, dict) else None

    def model(self, model_id: str) -> tuple[bool, dict]:
        """(Whether the workspace model is there, its fields.) Only a 404 says that it is not:
        any other failure counts as there, with no fields."""
        status, body = self.request("GET", f"/api/v1/models/model?id={quote(model_id, safe='')}")
        found = 200 <= status < 300 and isinstance(body, dict)
        return status != 404, body if found else {}

    def create_function(self, function_id: str, name: str, content: str, meta: FunctionMeta) -> Any:
        return self.call("POST", f"{FUNCTIONS}/create", _form(function_id, name, content, meta))

    def update_function(self, function_id: str, name: str, content: str, meta: FunctionMeta) -> Any:
        return self.call(
            "POST", f"{FUNCTIONS}/id/{function_id}/update", _form(function_id, name, content, meta)
        )

    def toggle(self, function_id: str) -> Any:
        """Switches the function on, or off."""
        return self.call("POST", f"{FUNCTIONS}/id/{function_id}/toggle")

    def toggle_global(self, function_id: str) -> Any:
        """Makes the function global, or not."""
        return self.call("POST", f"{FUNCTIONS}/id/{function_id}/toggle/global")

    def delete_function(self, function_id: str) -> bool:
        """Whether Open-WebUI confirmed the delete."""
        return self.call("DELETE", f"{FUNCTIONS}/id/{function_id}/delete") is True

    def valves(self, function_id: str) -> dict:
        values = self.call("GET", f"{FUNCTIONS}/id/{function_id}/valves")
        return values or {}

    def update_valves(self, function_id: str, values: dict) -> Any:
        return self.call("POST", f"{FUNCTIONS}/id/{function_id}/valves/update", values)


def _form(function_id: str, name: str, content: str, meta: FunctionMeta) -> dict:
    return {"id": function_id, "name": name, "content": content, "meta": meta.stored()}
