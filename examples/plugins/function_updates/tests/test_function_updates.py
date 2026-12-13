"""Function Updates on the test harness, with a stand-in git host on localhost.
Run with `owpp test function_updates`."""

import json
import logging
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from owpp.testing import plugin_source

ID = "function_updates"
PAGE = "/function-updates"
HEAD = "a" * 40
PINNED = "b" * 40


def code(version: str | None, body: str = "pass") -> str:
    """A filter function, with `version` in its header when given."""
    header = f'"""\ntitle: Greeter\nversion: {version}\n"""\n' if version else ""
    return (
        f"{header}class Filter:\n"
        "    async def inlet(self, body: dict) -> dict:\n"
        f"        {body}\n"
        "        return body\n"
    )


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    # The stand-in host is on localhost, never proxied.
    monkeypatch.delenv("FUNCTION_UPDATES_MINUTES", raising=False)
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
def host():
    """A git host: `files` are served at /<name>, /repo.git lists HEAD as state["head"], and
    a POST lands in state["posts"] with state["post_status"] as its answer."""
    state = {
        "files": {},
        "head": HEAD,
        "requests": [],
        "posts": [],
        "post_status": 200,
        "delay": 0.0,
        "split": False,
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            state["requests"].append(self.path)
            if state["delay"]:
                time.sleep(state["delay"])
            if self.path.startswith("/repo.git/info/refs"):
                refs = f"001e# service=git-upload-pack\n0000{state['head']} HEAD\x00side-band\n"
                return self.reply(200, refs)
            name = self.path.lstrip("/")
            if name in state["files"]:
                return self.reply(200, state["files"][name])
            self.reply(404, "not found")

        def reply(self, status: int, text: str):
            try:
                self.send_response(status)
                self.end_headers()
                data = text.encode()
                if state["split"]:  # send it in two parts, as a slow network does
                    self.wfile.write(data[: len(data) // 2])
                    self.wfile.flush()
                    time.sleep(0.2)
                    data = data[len(data) // 2 :]
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):  # the client gave up first
                pass

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            state["posts"].append(
                {
                    "path": self.path,
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "body": json.loads(self.rfile.read(length) or b"{}"),
                }
            )
            self.reply(state["post_status"], "taken")

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    ).start()
    state["url"] = f"http://127.0.0.1:{server.server_address[1]}"
    yield state
    server.shutdown()
    server.server_close()


def install(owui, function_id: str, content: str) -> None:
    """An admin adds a function under Admin Settings > Functions."""
    res = owui.client(owui.admin).post(
        "/api/v1/functions/create",
        json={"id": function_id, "name": function_id, "content": content, "meta": {}},
    )
    assert res.status_code == 200, res.text


def from_git(host, name: str, installed: str | None, upstream: str | None) -> str:
    """Function code at `installed` whose git_url names a file at `upstream` on the host."""
    host["files"][name] = with_url(code(upstream, "body['upstream'] = True"), host, name)
    return with_url(code(installed), host, name)


def with_url(content: str, host, name: str) -> str:
    url = f"git_url: {host['url']}/{name}\n"
    if content.startswith('"""\n'):
        return content.replace('"""\n', '"""\n' + url, 1)
    return f'"""\n{url}"""\n{content}'


def check(owui, **valves):
    """Saving the valves runs a check."""
    owui.set_valves(ID, **valves)
    return {e["id"]: e for e in owui.config[f"{ID}.status"]["functions"]}


def page(owui):
    got = owui.client(owui.admin).get(PAGE)
    assert got.status_code == 200, got.text
    return got.text


@pytest.fixture
def ada(owui):
    return owui.add_user("Ada Lovelace")


# ---- which functions it finds -----------------------------------------------------------


def test_it_lists_only_the_functions_that_name_a_git_repository(owui, plugin, host):
    """A check lists each function whose header has git_url (or another REPO_KEYS key), with
    its installed and upstream version. A function with no repository, and Function Updates
    itself, are not listed.

    By hand: install a function whose header has `git_url:` pointing to its .py file on
    GitHub, and one without. Open /function-updates and press Check now: only the first is
    listed, with both versions.
    """
    install(owui, "greeter", from_git(host, "greeter.py", "1.0.0", "1.0.0"))
    install(owui, "plain", code("1.0.0"))
    got = check(owui)
    assert list(got) == ["greeter"]
    assert got["greeter"]["installed"] == "1.0.0" and got["greeter"]["upstream"] == "1.0.0"
    assert got["greeter"]["status"] == "up to date"


def test_repo_keys_chooses_the_header_keys(owui, plugin, host):
    """REPO_KEYS lists the header keys that name a repository; a function with only another
    key is not listed.

    By hand: set REPO_KEYS to `source_url` and save. A function with only `git_url:` leaves
    the page; one with `source_url:` is on it.
    """
    install(owui, "greeter", from_git(host, "greeter.py", "1.0.0", "1.0.0"))
    other = from_git(host, "other.py", "1.0.0", "1.0.0").replace("git_url:", "source_url:")
    install(owui, "other", other)
    assert list(check(owui, REPO_KEYS="source_url")) == ["other"]


def test_a_url_that_names_no_file_is_listed_but_not_fetched(owui, plugin, host):
    """A repository URL with no .py file in it (github.com/<owner>/<repo>) is listed as "no
    file", and nothing is fetched.

    By hand: install a function whose git_url is a repository's front page. The page lists it
    as "no file", with no Force update button.
    """
    install(owui, "repo_only", f'"""\ngit_url: https://github.com/someone/repo\n"""\n{code(None)}')
    got = check(owui)
    assert got["repo_only"]["status"] == "no file"
    assert host["requests"] == []
    assert "Force update" not in page(owui)


def test_github_pages_are_read_from_their_raw_files():
    """A github.com/<owner>/<repo>/blob/<ref>/<path> URL is read from raw.githubusercontent.com,
    and GitLab and Gitea pages from their raw paths; a repository's front page names no file.

    By hand: not visible on its own; a function whose git_url is a GitHub file page shows its
    upstream version after a check.
    """
    raw_url = plugin_source(__file__.rsplit("/tests/", 1)[0]).function.raw_url
    assert (
        raw_url("https://github.com/o/r/blob/main/functions/f.py")
        == "https://raw.githubusercontent.com/o/r/main/functions/f.py"
    )
    assert (
        raw_url("https://gitlab.com/o/r/-/blob/main/f.py")
        == "https://gitlab.com/o/r/-/raw/main/f.py"
    )
    assert (
        raw_url("https://codeberg.org/o/r/src/branch/main/f.py")
        == "https://codeberg.org/o/r/raw/branch/main/f.py"
    )
    assert raw_url("https://raw.githubusercontent.com/o/r/main/f.py").endswith("/f.py")
    for page_url in (
        "https://github.com/o/r/blob/main/README.md",
        "https://gitlab.com/o/r/-/blob/main/README.md",
        "https://codeberg.org/o/r/src/branch/main/README.md",
    ):
        assert raw_url(page_url) is None
    assert raw_url("https://github.com/o/r") is None
    assert raw_url("ssh://git@github.com/o/r.git") is None


# ---- what a check finds -----------------------------------------------------------------


def test_a_newer_upstream_version_is_an_update_and_is_left_alone_by_default(owui, plugin, host):
    """With AUTO_UPDATE off (the default), a higher upstream version is listed as "update
    available", and the installed code stays as it is.

    By hand: install a function at version 1.0.0 whose git_url file is at 1.1.0. Press Check
    now: "update available", 1.0.0 installed, 1.1.0 upstream; the function's code is unchanged.
    """
    install(owui, "greeter", from_git(host, "greeter.py", "1.0.0", "1.1.0"))
    got = check(owui)
    assert got["greeter"]["status"] == "update available"
    assert got["greeter"]["upstream"] == "1.1.0"
    assert "upstream" not in owui.functions["greeter"].content


def test_an_older_upstream_version_is_not_an_update(owui, plugin, host):
    """An upstream version lower than the installed one is not an update.

    By hand: install a function at 2.0.0 whose git_url file is at 1.0.0. It is "up to date".
    """
    install(owui, "greeter", from_git(host, "greeter.py", "2.0.0", "1.0.0"))
    assert check(owui, AUTO_UPDATE=True)["greeter"]["status"] == "up to date"
    assert "upstream" not in owui.functions["greeter"].content


def test_without_versions_different_code_is_an_update(owui, plugin, host):
    """When either file has no version, the upstream file is an update when its code differs.

    By hand: install a function without `version:` whose git_url file has different code.
    Press Check now: "update available".
    """
    install(owui, "greeter", from_git(host, "greeter.py", None, None))
    assert check(owui)["greeter"]["status"] == "update available"
    host["files"]["greeter.py"] = owui.functions["greeter"].content
    assert check(owui, REQUEST_TIMEOUT=10)["greeter"]["status"] == "up to date"


def test_a_failed_fetch_is_an_error_and_the_rest_are_still_checked(owui, plugin, host):
    """A file the host does not serve is listed as an error with the HTTP status, and the other
    functions are still checked.

    By hand: give a function a git_url that answers 404. Press Check now: that row says
    "error" and "HTTP 404"; the other rows are checked.
    """
    install(owui, "greeter", from_git(host, "greeter.py", "1.0.0", "1.1.0"))
    install(owui, "gone", with_url(code("1.0.0"), host, "gone.py"))
    got = check(owui)
    assert got["gone"]["status"] == "error" and "HTTP 404" in got["gone"]["detail"]
    assert got["greeter"]["status"] == "update available"


# ---- allow and block lists --------------------------------------------------------------


def test_allow_and_block_lists_pick_the_functions_and_block_wins(owui, plugin, host):
    """ALLOW_FUNCTIONS limits the check to the ids it matches (globs allowed), and
    BLOCK_FUNCTIONS takes ids out again; block wins. A function left out is listed as
    "skipped", is not fetched and is never updated.

    By hand: set ALLOW_FUNCTIONS to `greet*, other` and BLOCK_FUNCTIONS to `other`, and turn
    AUTO_UPDATE on. Only greeter is updated; other is "skipped, in BLOCK_FUNCTIONS".
    """
    install(owui, "greeter", from_git(host, "greeter.py", "1.0.0", "1.1.0"))
    install(owui, "other", from_git(host, "other.py", "1.0.0", "1.1.0"))
    install(owui, "third", from_git(host, "third.py", "1.0.0", "1.1.0"))
    got = check(owui, ALLOW_FUNCTIONS="greet*, other", BLOCK_FUNCTIONS="other", AUTO_UPDATE=True)
    assert got["greeter"]["status"] == "updated"
    assert (got["other"]["status"], got["other"]["detail"]) == ("skipped", "in BLOCK_FUNCTIONS")
    assert got["third"]["detail"] == "not in ALLOW_FUNCTIONS"
    assert "/other.py" not in host["requests"] and "/third.py" not in host["requests"]
    assert "upstream" not in owui.functions["other"].content


# ---- updates ----------------------------------------------------------------------------


def test_auto_update_installs_the_upstream_code_and_keeps_the_valves(owui, plugin, host):
    """With AUTO_UPDATE on, a check installs the upstream code through Open-WebUI's own update:
    the function's code, its header version and its loaded module change, and its valves stay.

    By hand: turn AUTO_UPDATE on and save. The function's code in Admin Settings > Functions is
    the upstream file, its version is the new one, and its valves are as they were.
    """
    install(owui, "greeter", from_git(host, "greeter.py", "1.0.0", "1.1.0"))
    owui.client(owui.admin).post("/api/v1/functions/id/greeter/valves/update", json={})
    got = check(owui, AUTO_UPDATE=True)
    assert got["greeter"]["status"] == "updated" and got["greeter"]["detail"] == "was 1.0.0"
    assert got["greeter"]["installed"] == "1.1.0"
    row = owui.functions["greeter"]
    assert "body['upstream'] = True" in row.content
    assert row.meta.manifest["version"] == "1.1.0"
    # The next check finds nothing new.
    assert check(owui, REQUEST_TIMEOUT=10)["greeter"]["status"] == "up to date"


def test_an_update_that_does_not_load_is_an_error_and_the_old_code_stays(owui, plugin, host):
    """Upstream code that Open-WebUI cannot load is not installed: the row says "error" and the
    function keeps its code.

    By hand: point a function's git_url at a file with a syntax error and a higher version,
    with AUTO_UPDATE on. The row says "error"; the function still works.
    """
    install(owui, "greeter", from_git(host, "greeter.py", "1.0.0", "1.1.0"))
    host["files"]["greeter.py"] += "\ndef broken(:\n"
    got = check(owui, AUTO_UPDATE=True)
    assert got["greeter"]["status"] == "error"
    assert "upstream" not in owui.functions["greeter"].content


def test_force_update_installs_the_upstream_code_even_when_up_to_date(owui, plugin, host):
    """The Force update button installs the upstream file now, whatever the versions say and
    with AUTO_UPDATE off, and the page shows the function as updated.

    By hand: on /function-updates press Force update on a row that is "up to date" and confirm.
    The page reloads with the row "updated", and the function's code is the upstream file.
    """
    install(owui, "greeter", from_git(host, "greeter.py", "1.0.0", "1.0.0"))
    check(owui)
    res = owui.client(owui.admin).post(f"{PAGE}/update/greeter")
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "updated"
    assert "body['upstream'] = True" in owui.functions["greeter"].content
    assert "updated" in page(owui)


def test_force_update_refuses_blocked_functions_and_unknown_ids(owui, plugin, host):
    """Force update refuses a function in BLOCK_FUNCTIONS (409), a function that names no file
    (409), Function Updates itself and an unknown id (404).

    By hand: a blocked or "no file" row has no Force update button.
    """
    install(owui, "greeter", from_git(host, "greeter.py", "1.0.0", "1.1.0"))
    install(owui, "repo_only", f'"""\ngit_url: https://github.com/someone/repo\n"""\n{code(None)}')
    check(owui, BLOCK_FUNCTIONS="greeter")
    client = owui.client(owui.admin)
    assert client.post(f"{PAGE}/update/greeter").status_code == 409
    assert client.post(f"{PAGE}/update/repo_only").status_code == 409
    assert client.post(f"{PAGE}/update/{ID}").status_code == 404
    assert client.post(f"{PAGE}/update/nope").status_code == 404
    assert "upstream" not in owui.functions["greeter"].content


def test_check_now_runs_a_check(owui, plugin, host):
    """The Check now button checks every function and records when.

    By hand: install a function with a git_url, open /function-updates and press Check now.
    The page reloads with the function listed and the time of the check.
    """
    install(owui, "greeter", from_git(host, "greeter.py", "1.0.0", "1.1.0"))
    res = owui.client(owui.admin).post(f"{PAGE}/check")
    assert res.status_code == 200, res.text
    assert res.json()["functions"] == 1
    assert "update available" in page(owui) and "Last check: never" not in page(owui)


# ---- functions deployed by owpp ---------------------------------------------------------


def owpp_function(
    owui,
    host,
    sha: str,
    *,
    git_url: str | None = None,
    managed_by: str = "open-webui-plugin-protocol",
    function_id: str = "bundled",
) -> None:
    from open_webui.models.functions import Functions

    install(owui, function_id, code("1.0.0"))
    repo = git_url or f"{host['url']}/repo.git"
    meta = {"managed_by": managed_by, "sources": {f"{repo} functions": sha}}
    owui.run(Functions.update_function_by_id(function_id, {"meta": meta}))


def test_an_owpp_function_with_newer_commits_says_to_run_owpp_pull(owui, plugin, host):
    """A function owpp deployed from a pinned commit is compared with the default branch of its
    repository (under the default or a custom `managed_by` marker). Newer commits are reported
    with `owpp pull` and "owpp"; when the pin matches HEAD it is "up to date". It is never
    updated in place, and it has no Force update button.

    By hand: deploy an owpp plugin with a `source:` whose repository has newer commits. The row
    says "owpp" and "run `owpp pull` and deploy".
    """
    owpp_function(owui, host, PINNED)
    owpp_function(owui, host, HEAD, managed_by="git:org/repo:plugins", function_id="custom_marker")
    got = check(owui, AUTO_UPDATE=True)
    assert got["bundled"]["status"] == "owpp"
    assert "owpp pull" in got["bundled"]["detail"]
    assert HEAD[:7] in got["bundled"]["upstream"]
    assert got["bundled"]["installed"] == PINNED[:7]
    assert got["custom_marker"]["status"] == "up to date"
    assert "Force update" not in page(owui)
    assert owui.client(owui.admin).post(f"{PAGE}/update/bundled").status_code == 409

    host["head"] = PINNED
    assert check(owui, REQUEST_TIMEOUT=10)["bundled"]["status"] == "up to date"


def test_an_owpp_function_with_a_non_http_remote_is_an_error(owui, plugin, host):
    """An owpp-deployed function whose source is not http:// or https:// cannot be queried over
    git's smart HTTP protocol and is listed as "error".

    By hand: not visible for https:// sources; an ssh:// source in `meta.sources` shows "error".
    """
    owpp_function(owui, host, PINNED, git_url="ssh://git@github.com/o/r.git")
    got = check(owui)
    assert got["bundled"]["status"] == "error"
    assert "only http:// or https://" in got["bundled"]["detail"]


def test_an_owpp_function_compares_its_pin_with_the_default_branch():
    """The refs list gives the default branch's commit, which is compared with the pin.

    By hand: not visible on its own; an owpp-deployed function at the latest commit is "up to
    date".
    """
    source = plugin_source(__file__.rsplit("/tests/", 1)[0]).function
    refs = f"001e# service=git-upload-pack\n0000{HEAD} HEAD\x00multi_ack\n003f{PINNED} refs/heads/main\n"
    assert source.SHA.search(refs.encode()).group(1).decode() == HEAD


# ---- asking the instance's owpp updater -------------------------------------------------


def saved(owui) -> dict:
    """The state the page shows, by function id."""
    return {e["id"]: e for e in owui.config[f"{ID}.status"]["functions"]}


def test_an_owpp_row_offers_pull_upstream_only_with_an_updater(owui, plugin, host):
    """An owpp-deployed function behind its pin gets a Pull upstream button when
    OWPP_UPDATE_URL is set, and none when it is empty.

    By hand: set OWPP_UPDATE_URL and press Check now. The "owpp" row gains Pull upstream.
    """
    owpp_function(owui, host, PINNED)
    check(owui)
    assert "Pull upstream" not in page(owui)
    check(owui, OWPP_UPDATE_URL=f"{host['url']}/hook")
    assert "Pull upstream" in page(owui)
    assert "are pulled through OWPP_UPDATE_URL" in page(owui)


def test_pull_upstream_posts_the_pin_to_the_updater(owui, plugin, host):
    """Pull upstream sends the function and its pinned commits to OWPP_UPDATE_URL with the
    token as a bearer, and the row then says the updater took it. The token stays off the page.

    By hand: press Pull upstream. The page reloads with "pull requested".
    """
    owpp_function(owui, host, PINNED)
    check(owui, OWPP_UPDATE_URL=f"{host['url']}/hook", OWPP_UPDATE_TOKEN="t0ken")
    res = owui.client(owui.admin).post(f"{PAGE}/update/bundled")
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "pull requested"
    post = host["posts"][0]
    assert post["path"] == "/hook"
    assert post["headers"]["authorization"] == "Bearer t0ken"
    assert post["body"] == {
        "function": "bundled",
        "repositories": {f"{host['url']}/repo.git functions": PINNED},
    }
    assert saved(owui)["bundled"]["status"] == "pull requested"
    assert "t0ken" not in page(owui)


def test_pull_upstream_needs_an_updater_and_newer_commits(owui, plugin, host):
    """Pull upstream answers 409 without OWPP_UPDATE_URL, and when every pin is already the
    latest commit. Neither calls anything.

    By hand: the button is missing in both cases.
    """
    owpp_function(owui, host, PINNED)
    check(owui)
    client = owui.client(owui.admin)
    assert client.post(f"{PAGE}/update/bundled").status_code == 409
    check(owui, OWPP_UPDATE_URL=f"{host['url']}/hook")
    host["head"] = PINNED  # the pin is the default branch's commit now
    assert client.post(f"{PAGE}/update/bundled").status_code == 409
    assert host["posts"] == []
    # The row still shows the last check's state; the next check clears the button.
    assert check(owui)["bundled"]["status"] == "up to date"
    assert "Pull upstream" not in page(owui)


def test_pull_upstream_refuses_blocked_functions(owui, plugin, host):
    """A function in BLOCK_FUNCTIONS is never pulled, even with an updater set.

    By hand: a blocked owpp row has no Pull upstream button.
    """
    owpp_function(owui, host, PINNED)
    check(owui, OWPP_UPDATE_URL=f"{host['url']}/hook", BLOCK_FUNCTIONS="bundled")
    assert owui.client(owui.admin).post(f"{PAGE}/update/bundled").status_code == 409
    assert host["posts"] == [] and "Pull upstream" not in page(owui)


def test_an_updater_that_refuses_is_a_502_and_the_row_says_error(owui, plugin, host):
    """An updater that answers anything but 2xx puts its answer on the row and the button
    answers 502.

    By hand: point OWPP_UPDATE_URL at a URL that answers 500.
    """
    owpp_function(owui, host, PINNED)
    check(owui, OWPP_UPDATE_URL=f"{host['url']}/hook")
    host["post_status"] = 500
    res = owui.client(owui.admin).post(f"{PAGE}/update/bundled")
    assert res.status_code == 502
    assert "HTTP 500" in res.json()["detail"]
    assert saved(owui)["bundled"]["status"] == "error"


def test_the_body_valve_adds_keys_to_the_updater_request(owui, plugin, host):
    """OWPP_UPDATE_BODY adds its keys, so GitHub's workflow dispatch gets {"ref": "main"}. A
    value that is not a JSON object is an error on the row.

    By hand: set OWPP_UPDATE_BODY to {"ref": "main"} for a workflow_dispatch URL.
    """
    owpp_function(owui, host, PINNED)
    check(owui, OWPP_UPDATE_URL=f"{host['url']}/hook", OWPP_UPDATE_BODY='{"ref": "main"}')
    assert owui.client(owui.admin).post(f"{PAGE}/update/bundled").status_code == 200
    assert host["posts"][0]["body"]["ref"] == "main"
    assert host["posts"][0]["body"]["function"] == "bundled"
    check(owui, OWPP_UPDATE_BODY="[]")
    assert owui.client(owui.admin).post(f"{PAGE}/update/bundled").status_code == 502


def test_a_scheduled_check_never_calls_the_updater(owui, plugin, host):
    """A check only reads, even with AUTO_UPDATE on: the updater is called by a button. A
    scheduled call would ask for a pull at every sync.

    By hand: with AUTO_UPDATE on and OWPP_UPDATE_URL set, wait for a sync: no request arrives.
    """
    owpp_function(owui, host, PINNED)
    check(owui, AUTO_UPDATE=True, OWPP_UPDATE_URL=f"{host['url']}/hook")
    assert host["posts"] == []


# ---- telling the admins -----------------------------------------------------------------


def inbox(owui, user):
    res = owui.client(user).get("/api/v1/notifications/inbox")
    assert res.status_code == 200, res.text
    body = res.json()
    return body.get("items", body) if isinstance(body, dict) else body


def test_admins_get_one_inbox_message_for_each_new_version(owui, plugin, host, ada):
    """With notifications on, each admin gets one inbox message for an update, and a second
    check of the same version sends no other. Users who are not admins get none.

    By hand: turn notifications on, leave AUTO_UPDATE off, and press Check now twice. Each
    admin's inbox has one message naming the function and both versions.
    """
    owui.config["notifications.enable"] = True
    install(owui, "greeter", from_git(host, "greeter.py", "1.0.0", "1.1.0"))
    check(owui)
    check(owui, REQUEST_TIMEOUT=10)
    messages = [str(m) for m in inbox(owui, owui.admin)]
    assert len(messages) == 1 and "greeter" in messages[0] and "1.1.0" in messages[0]
    assert inbox(owui, ada) == []


def test_notify_admins_off_sends_no_message(owui, plugin, host):
    """With NOTIFY_ADMINS off, a check sends no inbox message.

    By hand: turn NOTIFY_ADMINS off and press Check now. The inbox stays empty.
    """
    owui.config["notifications.enable"] = True
    install(owui, "greeter", from_git(host, "greeter.py", "1.0.0", "1.1.0"))
    check(owui, NOTIFY_ADMINS=False)
    assert inbox(owui, owui.admin) == []


# ---- the page ---------------------------------------------------------------------------


def test_only_admins_reach_the_page_and_its_buttons(owui, plugin, ada):
    """Signed out, the page answers 401; a user who is not an admin gets 403, on the page and
    on both buttons; an admin gets the page.

    By hand: open /function-updates in a private window (the sign-in page), then as a user who
    is not an admin (403), then as an admin (the page).
    """
    owui.startup()
    assert owui.client().get(PAGE).status_code == 401
    assert owui.client(ada).get(PAGE).status_code == 403
    assert owui.client(ada).post(f"{PAGE}/check").status_code == 403
    assert owui.client(ada).post(f"{PAGE}/update/x").status_code == 403
    assert "Function Updates" in page(owui)


def test_a_new_path_moves_the_page(owui, plugin):
    """PAGE_PATH moves the page and its buttons, and the old path goes back to Open-WebUI.

    By hand: set PAGE_PATH to /admin/updates and save. The page is there, and /function-updates
    shows Open-WebUI.
    """
    owui.set_valves(ID, PAGE_PATH="/admin/updates")
    assert "Function Updates" in owui.client(owui.admin).get("/admin/updates").text
    assert "<title>Open WebUI</title>" in owui.client(owui.admin).get(PAGE).text


def test_the_page_escapes_what_functions_name(owui, plugin, host):
    """Names and URLs from function headers are escaped on the page.

    By hand: not repeatable without a hostile function; a function named <b>x</b> shows the
    tags as text.
    """
    content = from_git(host, "greeter.py", "1.0.0", "1.0.0")
    install(owui, "greeter", content)
    from open_webui.models.functions import Functions

    owui.run(Functions.update_function_by_id("greeter", {"name": "<script>bad()</script>"}))
    check(owui)
    assert "<script>bad()" not in page(owui) and "&lt;script&gt;bad()" in page(owui)


def test_the_check_logs_a_summary(owui, plugin, host, caplog):
    """Each check logs how many functions it checked, by status.

    By hand: press Check now; Open-WebUI's log has `Function Updates: checked N function(s)`.
    """
    install(owui, "greeter", from_git(host, "greeter.py", "1.0.0", "1.1.0"))
    with caplog.at_level(logging.INFO):
        check(owui)
    assert "Function Updates: checked 1 function(s)" in caplog.text


def test_a_timed_out_fetch_is_an_error(owui, plugin, host):
    """REQUEST_TIMEOUT limits each fetch; a repository that answers slower than the timeout is
    listed as an error.

    By hand: set REQUEST_TIMEOUT to 1 against a stalled host; the row says "error".
    """
    install(owui, "greeter", from_git(host, "greeter.py", "1.0.0", "1.1.0"))
    host["delay"] = 1.5
    got = check(owui, REQUEST_TIMEOUT=1)
    assert got["greeter"]["status"] == "error"


def test_force_update_returns_502_and_records_the_error_when_fetch_fails(owui, plugin, host):
    """When Force update cannot fetch the upstream file, it answers 502 and updates the row on
    the page to "error".

    By hand: press Force update on a function whose git_url answers 404. The page shows an error
    message and marks that row "error".
    """
    install(owui, "gone", with_url(code("1.0.0"), host, "gone.py"))
    res = owui.client(owui.admin).post(f"{PAGE}/update/gone")
    assert res.status_code == 502
    assert "HTTP 404" in res.json()["detail"]
    assert owui.config[f"{ID}.status"]["functions"][0]["status"] == "error"


def test_a_slash_only_page_path_falls_back_to_default(owui, plugin):
    """Setting PAGE_PATH to "/" keeps the page at /function-updates instead of failing to mount.

    By hand: set PAGE_PATH to / and save. /function-updates still loads the page.
    """
    owui.set_valves(ID, PAGE_PATH="/")
    assert "Function Updates" in page(owui)


def test_the_interval_default_comes_from_the_container(owui, plugin_dir, monkeypatch):
    """FUNCTION_UPDATES_MINUTES in Open-WebUI's environment sets the default interval.

    By hand: set FUNCTION_UPDATES_MINUTES=15 and restart. On a function whose valves were never
    saved, SYNC_INTERVAL_MINUTES shows 15.
    """
    monkeypatch.setenv("FUNCTION_UPDATES_MINUTES", "15")
    assert owui.load(plugin_dir).valves.SYNC_INTERVAL_MINUTES == 15


def test_every_replica_syncs_when_config_is_not_persistent(plugin, monkeypatch):
    """With ENABLE_PERSISTENT_CONFIG=false the check state stays in each process's memory, so
    every replica runs the scheduled sync. Otherwise one replica does.

    By hand: run two replicas with ENABLE_PERSISTENT_CONFIG=false; each replica updates its own
    /function-updates state after one sync interval.
    """
    from open_webui.models.config import Config

    assert plugin.instance.every_replica() is False
    monkeypatch.setattr(Config, "PERSISTENT_ENABLED", False)
    assert plugin.instance.every_replica() is True


def test_a_file_that_arrives_in_parts_is_installed_whole(owui, plugin, host):
    """A download that arrives in more than one part is read to the end before it is compared
    or installed.

    By hand: point git_url at a large file on a slow host and press Force update. The
    function's code in Admin Settings > Functions is the whole file.
    """
    install(owui, "greeter", from_git(host, "greeter.py", "1.0.0", "1.1.0"))
    host["split"] = True
    check(owui, AUTO_UPDATE=True)
    saved = owui.client(owui.admin).get("/api/v1/functions/id/greeter").json()["content"]
    assert saved.strip() == host["files"]["greeter.py"].strip()


def test_an_owpp_function_without_pins_is_never_overwritten(owui, plugin, host):
    """A function owpp deployed with no pinned source is a bundle too: its header's git_url
    is not fetched, and neither AUTO_UPDATE nor Force update installs over it.

    By hand: deploy a plugin whose header has `git_url:` with owpp, from a local folder. The
    page lists it as "skipped", with no Force update button.
    """
    content = from_git(host, "greeter.py", "1.0.0", "1.1.0")
    res = owui.client(owui.admin).post(
        "/api/v1/functions/create",
        json={
            "id": "greeter",
            "name": "greeter",
            "content": content,
            "meta": {"managed_by": "open-webui-plugin-protocol"},
        },
    )
    assert res.status_code == 200, res.text
    got = check(owui, AUTO_UPDATE=True)
    assert got["greeter"]["status"] == "skipped"
    assert host["requests"] == []
    assert "Force update" not in page(owui)
    assert owui.client(owui.admin).post(f"{PAGE}/update/greeter").status_code == 409


def test_rows_are_sorted_by_name_after_a_check_and_after_a_button(owui, plugin, host):
    """The page lists functions by name, without regard to case, and then by id. A row's button
    does not move it.

    By hand: install functions named "beta", "Alpha" and "gamma". The page lists Alpha, beta,
    gamma, before and after you press Force update on one of them.
    """
    for function_id, name in (("a_id", "gamma"), ("b_id", "beta"), ("c_id", "Alpha")):
        res = owui.client(owui.admin).post(
            "/api/v1/functions/create",
            json={
                "id": function_id,
                "name": name,
                "content": from_git(host, f"{function_id}.py", "1.0.0", "1.0.0"),
                "meta": {},
            },
        )
        assert res.status_code == 200, res.text

    def order() -> list[str]:
        return re.findall(r"<strong>(.*?)</strong>", page(owui))

    check(owui)
    assert order() == ["Alpha", "beta", "gamma"]
    assert owui.client(owui.admin).post(f"{PAGE}/update/b_id").status_code == 200
    assert order() == ["Alpha", "beta", "gamma"]
