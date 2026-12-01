"""MusicBrainz matching ladder, replayed from recorded responses (VCR-style, no network).

Each cassette entry is a response shaped like musicbrainzngs output. A request that is not in the
cassette fails the test, so the matching logic is exercised without ever calling MusicBrainz."""

from __future__ import annotations

import pytest

import music_pipeline as mp


class Cassette:
    def __init__(self, searches=None, releases=None, recordings=None):
        self.searches = searches or {}     # (artist, album) -> {"release-list": [...]}
        self.releases = releases or {}     # mbid -> {"release": {...}}
        self.recordings = recordings or {}  # (artist, title) -> {"recording-list": [...]}
        self.requests = []

    def search_releases(self, artist=None, release=None, **kw):
        self.requests.append(("search", artist, release))
        if (artist, release) not in self.searches:
            raise AssertionError(f"unrecorded search: {artist!r} / {release!r}")
        return self.searches[(artist, release)]

    def get_release_by_id(self, mbid, **kw):
        self.requests.append(("release", mbid))
        if mbid not in self.releases:
            raise AssertionError(f"unrecorded release: {mbid}")
        return self.releases[mbid]

    def search_recordings(self, artist=None, recording=None, **kw):
        self.requests.append(("recording", artist, recording))
        return self.recordings.get((artist, recording), {"recording-list": []})


def _rel(rid, score, media):
    return {"id": rid, "ext:score": str(score), "title": "Album", "artist-credit-phrase": "Band",
            "medium-list": media}


FULL = [{"position": "1", "format": "CD", "track-count": 12},
        {"position": "2", "format": "CD", "track-count": 10}]
COUNTS_MISSING = [{"position": "1", "format": "CD"}, {"position": "2", "format": "CD"}]

GOOD_FOLDER = {1: {"tracks": set(range(1, 13))}, 2: {"tracks": set(range(1, 11))}}
SHORT_FOLDER = {1: {"tracks": set(range(1, 13))}, 2: {"tracks": set(range(1, 9))}}  # disc 2 missing 9-10


@pytest.fixture
def ladder(monkeypatch):
    """Fresh MusicBrainz state per test: empty cache, no manual matches, no track-title fallback."""
    monkeypatch.setattr(mp, "_mb_cache", {})
    monkeypatch.setattr(mp, "_mb_cache_ts", {})
    monkeypatch.setattr(mp, "_manual", {})
    monkeypatch.setattr(mp, "MB_TRACK_FALLBACK", False)

    def install(cassette):
        monkeypatch.setattr(mp.musicbrainzngs, "search_releases", cassette.search_releases)
        monkeypatch.setattr(mp.musicbrainzngs, "get_release_by_id", cassette.get_release_by_id)
        monkeypatch.setattr(mp.musicbrainzngs, "search_recordings", cassette.search_recordings)
        return cassette
    return install


def test_search_match_with_matching_counts_is_complete(ladder):
    cas = ladder(Cassette(searches={("Band", "Album"): {"release-list": [_rel("rel-1", 100, FULL)]}}))
    res = mp.find_release("Band", "Album", GOOD_FOLDER)
    assert res["result"] is True
    assert res["release"]["id"] == "rel-1"
    assert res["how"].startswith("search, counts match")
    assert [r[0] for r in cas.requests] == ["search"]  # counts were in the search result: no fetch


def test_missing_counts_in_search_are_fetched_by_id(ladder):
    cas = ladder(Cassette(
        searches={("Band", "Album"): {"release-list": [_rel("rel-2", 100, COUNTS_MISSING)]}},
        releases={"rel-2": {"release": {"id": "rel-2", "medium-list": FULL}}},
    ))
    res = mp.find_release("Band", "Album", GOOD_FOLDER)
    assert res["result"] is True
    assert ("release", "rel-2") in cas.requests


def test_high_score_release_with_missing_tracks_is_incomplete(ladder):
    ladder(Cassette(searches={("Band", "Album"): {"release-list": [_rel("rel-1", 100, FULL)]}}))
    res = mp.find_release("Band", "Album", SHORT_FOLDER)
    assert res["result"] is False
    assert "tracks missing" in res["how"]


def test_no_candidates_returns_no_confident_match(ladder):
    ladder(Cassette(searches={("Band", "Album"): {"release-list": []}}))
    res = mp.find_release("Band", "Album", GOOD_FOLDER)
    assert res["result"] is None


def test_search_failure_is_not_cached_as_not_found(ladder, monkeypatch, capsys):
    def boom(**kw):
        raise OSError("offline")
    cas = ladder(Cassette())
    monkeypatch.setattr(mp.musicbrainzngs, "search_releases", boom)

    assert mp.search_candidates("Band", "Album") == []
    assert "search failed" in capsys.readouterr().out
    assert not any(k.startswith("s:") for k in mp._mb_cache), "a network failure must not be cached"
    assert cas.requests == []


def test_manual_match_wins_without_searching(ladder):
    cas = ladder(Cassette(releases={"rel-9": {"release": {"id": "rel-9", "medium-list": FULL}}}))
    mp._manual[mp.match_key("Band", "Album")] = "rel-9"
    res = mp.find_release("Band", "Album", GOOD_FOLDER)
    assert res["result"] is True
    assert res["how"] == "your earlier match"
    assert all(r[0] == "release" for r in cas.requests)


def test_second_lookup_is_served_from_cache(ladder):
    cas = ladder(Cassette(searches={("Band", "Album"): {"release-list": [_rel("rel-1", 100, FULL)]}}))
    mp.find_release("Band", "Album", GOOD_FOLDER)
    mp.find_release("Band", "Album", GOOD_FOLDER)
    assert [r[0] for r in cas.requests] == ["search"]
