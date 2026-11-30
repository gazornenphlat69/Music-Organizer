"""Plex section loading is paged, and stops when cancelled."""

from __future__ import annotations

import threading

import toolkit_core as core


class _FakeSection:
    TYPE = "movie"

    def __init__(self, total):
        self.total = total
        self.calls = []

    def search(self, libtype=None, container_start=None, container_size=None, **kw):
        self.calls.append((libtype, container_start, container_size))
        end = min(self.total, container_start + container_size)
        return list(range(container_start, end))


def test_loads_every_item_in_fixed_size_pages():
    sec = _FakeSection(total=core.PLEX_PAGE_SIZE * 2 + 5)
    items = core._plex_load_section(sec, threading.Event())
    assert items == list(range(sec.total))
    assert [c[1] for c in sec.calls] == [0, core.PLEX_PAGE_SIZE, core.PLEX_PAGE_SIZE * 2]
    assert all(c[2] == core.PLEX_PAGE_SIZE for c in sec.calls)
    assert all(c[0] == "movie" for c in sec.calls)


def test_exact_page_multiple_makes_one_extra_empty_request():
    sec = _FakeSection(total=core.PLEX_PAGE_SIZE)
    items = core._plex_load_section(sec, threading.Event())
    assert len(items) == core.PLEX_PAGE_SIZE
    assert len(sec.calls) == 2  # the second, empty page is what ends the loop


def test_cancel_stops_before_next_page():
    cancel = threading.Event()
    sec = _FakeSection(total=core.PLEX_PAGE_SIZE * 5)
    orig = sec.search

    def search_then_cancel(**kw):
        out = orig(**kw)
        cancel.set()
        return out

    sec.search = search_then_cancel
    items = core._plex_load_section(sec, cancel)
    assert len(items) == core.PLEX_PAGE_SIZE
    assert len(sec.calls) == 1


def test_episode_sections_use_episode_libtype():
    sec = _FakeSection(total=3)
    sec.TYPE = "show"
    core._plex_load_section(sec, threading.Event())
    assert sec.calls[0][0] == "episode"
