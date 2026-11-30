"""Tests for the 2026-11-30 review fixes: trash routing, tag rule, MB cache expiry, history warnings, version."""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

import music_pipeline as mp
import toolkit_core as core


class _Var:
    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value


def test_act_routes_remove_to_recycle_bin_when_trash_enabled(tmp_path, monkeypatch):
    target = tmp_path / "dupe.flac"
    target.write_bytes(b"x")
    sent = []
    monkeypatch.setattr(mp, "DRY_RUN", False)
    monkeypatch.setattr(mp, "TRASH_DELETES", True)
    monkeypatch.setattr(mp, "_send2trash", lambda p: sent.append(p))

    mp.act(f"delete {target}", os.remove, target)

    assert sent == [str(target)]
    assert target.exists(), "with --trash the file must go to the Recycle Bin, not be unlinked"


def test_act_unlinks_when_trash_disabled(tmp_path, monkeypatch):
    target = tmp_path / "dupe.flac"
    target.write_bytes(b"x")
    sent = []
    monkeypatch.setattr(mp, "DRY_RUN", False)
    monkeypatch.setattr(mp, "TRASH_DELETES", False)
    monkeypatch.setattr(mp, "_send2trash", lambda p: sent.append(p))

    mp.act(f"delete {target}", os.remove, target)

    assert sent == []
    assert not target.exists()


def _part(file, res, dur=0):
    return {"file": file, "res": res, "duration_ms": dur}


_TAG_OPTS = {"resolution": False, "format": False, "suffix": False, "tags": ["lossy"]}


def test_tag_rule_acts_when_every_resolution_is_known():
    parts = [_part("Album [lossy].m4a", "1080p"), _part("Album.flac", "2160p")]
    delete, reasons, _ = core.plan_group(parts, _TAG_OPTS)
    assert delete == {0}
    assert "tag 'lossy'" in reasons[0]


def test_tag_rule_is_skipped_when_a_resolution_is_unknown():
    # an untagged copy of unknown quality must not win over a tagged copy that could be better
    parts = [_part("Album [lossy].m4a", ""), _part("Album.flac", "1080p")]
    delete, reasons, _ = core.plan_group(parts, _TAG_OPTS)
    assert delete == set()
    assert reasons == {}


def test_mb_cache_drops_expired_and_untimestamped_entries(tmp_path, monkeypatch):
    cache = tmp_path / "mb_cache_v3.json"
    now = time.time()
    cache.write_text(json.dumps({
        "fresh": {"v": 1},
        "stale": {"v": 2},
        "no_ts": {"v": 3},
        "__ts__": {"fresh": now, "stale": now - (mp.MB_CACHE_TTL_DAYS + 5) * 86400},
    }), encoding="utf-8")
    monkeypatch.setattr(mp, "CACHE_FILE", cache)
    monkeypatch.setattr(mp, "MANUAL_MATCHES_FILE", tmp_path / "manual.json")

    mp.load_cache()

    assert set(mp._mb_cache) == {"fresh"}


def test_clear_mb_cache_forgets_everything_and_deletes_file(tmp_path, monkeypatch):
    cache = tmp_path / "mb_cache_v3.json"
    cache.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(mp, "CACHE_FILE", cache)
    mp._mb_cache["s:x"] = {"v": 1}
    mp._mb_cache_ts["s:x"] = time.time()

    mp.clear_mb_cache()

    assert mp._mb_cache == {} and mp._mb_cache_ts == {}
    assert not cache.exists()


def test_history_write_warns_on_stderr_when_log_cannot_be_written(tmp_path, capsys):
    blocker = tmp_path / "not_a_folder"
    blocker.write_text("file in the way", encoding="utf-8")
    h = core.History(_Var(str(blocker / "logs")), _Var(True))
    h.folder, h.enabled = blocker / "logs", True

    h.write("Pipeline", "move", "a -> b")

    err = capsys.readouterr().err
    assert "history log not written" in err


def test_version_is_read_from_pyproject():
    text = (Path(mp.__file__).with_name("pyproject.toml")).read_text(encoding="utf-8")
    declared = re.search(r'^version\s*=\s*"([^"]+)"', text, re.M).group(1)
    assert mp.APP_VERSION == declared
    assert mp.MB_APP_VERSION == declared
