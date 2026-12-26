"""tools/sync_open_webui.py asks again when upstream is busy, so CI does not fail on a passing 503."""

from __future__ import annotations

import importlib.util
import io
import urllib.error
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("sync_open_webui", ROOT / "tools/sync_open_webui.py")
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)


@pytest.fixture
def upstream(monkeypatch):
    """Upstream gives these answers in turn, the last one for ever: a status, or the file."""
    waits = []
    answers = []

    def urlopen(url, timeout):
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        if isinstance(answer, int):
            raise urllib.error.HTTPError(url, answer, "no", {}, None)
        return io.BytesIO(answer)

    monkeypatch.setattr(sync.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(sync.time, "sleep", waits.append)
    return answers, waits


def test_a_busy_upstream_is_asked_again(upstream):
    answers, waits = upstream
    answers += [503, 429, b"the lock"]
    assert sync.fetch("https://x/lock") == b"the lock"
    assert waits == list(sync.RETRY_WAITS[:2])


@pytest.mark.parametrize(("status", "tries"), [(404, 0), (503, len(sync.RETRY_WAITS))])
def test_a_missing_file_fails_at_once_and_a_busy_upstream_in_the_end(upstream, status, tries):
    answers, waits = upstream
    answers += [status]
    with pytest.raises(urllib.error.HTTPError):
        sync.fetch("https://x/lock")
    assert len(waits) == tries
