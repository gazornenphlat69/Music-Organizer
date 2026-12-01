"""End-to-end conversion: a real FLAC in, a verified M4A out, original removed only after the check."""

from __future__ import annotations

import shutil
import subprocess

import pytest

import music_pipeline as mp

pytestmark = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")),
                                reason="needs ffmpeg and ffprobe on PATH")


class _Slots:
    def acquire(self):
        return 0

    def release(self, slot):
        pass

    def update(self, slot, desc, cur, total):
        pass


class _Overall:
    def __init__(self):
        self.done = 0

    def update(self, n):
        self.done += n

    def set_postfix_str(self, *a, **kw):
        pass


def _make_flac(path, seconds=3):
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
         "-metadata", "title=Track One", "-metadata", "artist=Band", "-metadata", "album=Album",
         "-c:a", "flac", str(path)],
        check=True,
    )
    return path


@pytest.fixture
def live(monkeypatch):
    monkeypatch.setattr(mp, "DRY_RUN", False)
    monkeypatch.setattr(mp, "AAC_BITRATE", "96k")
    return monkeypatch


def test_flac_converts_to_m4a_and_original_is_removed(tmp_path, live):
    src = _make_flac(tmp_path / "01 Track One.flac")

    ok, err = mp.convert_file(src, _Slots(), _Overall())

    dst = src.with_suffix(".m4a")
    assert ok, err
    assert dst.exists()
    assert not src.exists(), "the original is deleted only after the output verifies"
    assert not src.with_name(src.stem + ".partial.m4a").exists()
    assert abs(mp.probe_duration(dst) - 3.0) < mp.DURATION_TOLERANCE_S


def test_tags_survive_conversion(tmp_path, live):
    import mutagen
    src = _make_flac(tmp_path / "01 Track One.flac")

    mp.convert_file(src, _Slots(), _Overall())

    tags = mutagen.File(src.with_suffix(".m4a"), easy=True)
    assert tags["title"] == ["Track One"]
    assert tags["album"] == ["Album"]


def test_existing_m4a_is_never_overwritten(tmp_path, live):
    src = _make_flac(tmp_path / "01 Track One.flac")
    dst = src.with_suffix(".m4a")
    dst.write_bytes(b"precious")

    ok, err = mp.convert_file(src, _Slots(), _Overall())

    assert not ok
    assert "already exists" in err
    assert dst.read_bytes() == b"precious"
    assert src.exists(), "the FLAC is left alone when its output name is taken"


def test_failed_conversion_keeps_original_and_leaves_no_partial(tmp_path, live):
    src = tmp_path / "broken.flac"
    src.write_bytes(b"not really audio")

    ok, err = mp.convert_file(src, _Slots(), _Overall())

    assert not ok
    assert src.exists()
    assert not src.with_name("broken.partial.m4a").exists()
