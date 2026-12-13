"""meta.origin: where `owpp deploy` says a plugin folder can be read again."""

import subprocess

import pytest

from owpp.lib import plugin_folder_digest
from owpp.meta import FunctionMeta
from owpp.origin import plugin_origin, web_url


@pytest.mark.parametrize(
    "remote, url",
    [
        ("git@github.com:o/r.git", "https://github.com/o/r"),
        ("ssh://git@git.example:2222/o/r.git", "https://git.example/o/r"),
        ("https://user:s3cret@github.com/o/r.git", "https://github.com/o/r"),
        ("http://localhost:3000/o/r", "http://localhost:3000/o/r"),
        ("/srv/repos/r.git", ""),
        ("C:/repos/r", ""),
    ],
)
def test_web_url_names_the_repository_without_credentials(remote, url):
    assert web_url(remote) == url


def git(folder, *args):
    subprocess.run(
        ["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@t", *args],
        check=True,
        capture_output=True,
    )


@pytest.fixture
def folder(tmp_path):
    """A plugin folder committed to a repository with an origin remote."""
    folder = tmp_path / "plugins" / "demo"
    folder.mkdir(parents=True)
    (folder / "plugin.yaml").write_text("protocol: '0.10'\n")
    (tmp_path / ".gitignore").write_text("*.local\n")
    git(tmp_path, "init", "-q")
    git(tmp_path, "remote", "add", "origin", "git@github.com:o/r.git")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "x")
    return folder


def test_the_origin_is_the_folder_as_git_holds_it(folder):
    origin = plugin_origin(folder)
    assert origin == {
        "git": "https://github.com/o/r",
        "path": "plugins/demo",
        "digest": plugin_folder_digest(folder),
    }
    (folder / "secret.local").write_text("ignored by git, so not part of the digest")
    assert plugin_origin(folder) == origin


def test_uncommitted_changes_give_no_origin(folder):
    (folder / "plugin.yaml").write_text("changed\n")
    assert plugin_origin(folder) is None


def test_a_folder_outside_git_gives_no_origin(tmp_path):
    assert plugin_origin(tmp_path) is None


def test_the_digest_follows_names_and_content_and_skips_tests(tmp_path):
    (tmp_path / "function.py").write_text("a")
    first = plugin_folder_digest(tmp_path)
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_x.py").write_text("x")
    assert plugin_folder_digest(tmp_path) == first
    (tmp_path / "function.py").rename(tmp_path / "other.py")
    assert plugin_folder_digest(tmp_path) != first


def test_meta_keeps_the_origin():
    origin = {"git": "https://github.com/o/r", "path": "p", "digest": "d"}
    assert FunctionMeta.from_stored({"origin": origin}).stored()["origin"] == origin
    assert "origin" not in FunctionMeta.from_stored({}).stored()
