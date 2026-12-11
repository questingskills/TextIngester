import os

import pytest

from core import store as store_mod


def test_replace_retries_when_file_is_briefly_locked(tmp_path, monkeypatch):
    src, dst = tmp_path / "a.tmp", tmp_path / "a.json"
    src.write_text("new")
    real_replace = os.replace
    calls = []

    def flaky_replace(a, b):
        calls.append(1)
        if len(calls) < 3:
            raise PermissionError("[WinError 5] Access is denied")
        real_replace(a, b)

    monkeypatch.setattr(store_mod.os, "replace", flaky_replace)
    monkeypatch.setattr(store_mod.time, "sleep", lambda s: None)
    store_mod._replace_with_retry(str(src), str(dst))
    assert dst.read_text() == "new" and len(calls) == 3


def test_replace_gives_up_eventually(tmp_path, monkeypatch):
    def always_locked(a, b):
        raise PermissionError("locked")
    monkeypatch.setattr(store_mod.os, "replace", always_locked)
    monkeypatch.setattr(store_mod.time, "sleep", lambda s: None)
    with pytest.raises(PermissionError):
        store_mod._replace_with_retry("a", "b")
