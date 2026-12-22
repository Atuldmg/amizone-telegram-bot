"""Regression tests for AmizoneCrawler._extract_timetable DOM mutation and fallback handling."""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from crawler import AmizoneCrawler  # noqa: E402


class _FakeButton:
    def __init__(self, on_click, visible: bool = True):
        self._on_click = on_click
        self._visible = visible
        self.clicks = 0

    def is_visible(self) -> bool:
        return self._visible

    def click(self) -> None:
        self.clicks += 1
        self._on_click()


class _FakeWidget:
    def __init__(self, pages: list[str], advance_on_next: bool = True):
        self.pages = pages
        self.idx = 0
        self.advance_on_next = advance_on_next
        self.next_btn = _FakeButton(self._next)
        self.prev_btn = _FakeButton(self._prev)

    def _next(self) -> None:
        if self.advance_on_next and self.idx < len(self.pages) - 1:
            self.idx += 1

    def _prev(self) -> None:
        if self.idx > 0:
            self.idx -= 1

    def inner_text(self) -> str:
        return self.pages[self.idx]

    def query_selector(self, selector: str):
        if "next" in selector or "angle-right" in selector:
            return self.next_btn
        if "prev" in selector or "angle-left" in selector:
            return self.prev_btn
        return None


class _FakePage:
    def __init__(self, widget: _FakeWidget | None, fallback_body: str = ""):
        self._widget = widget
        self._fallback_body = fallback_body

    def query_selector(self, _selector: str):
        return self._widget

    def inner_text(self, _selector: str) -> str:
        if self._widget is not None:
            return f"My Classes\n{self._widget.inner_text()}\nMy Attendance"
        return self._fallback_body

    def wait_for_timeout(self, _ms: int) -> None:
        pass


def test_empty_today_does_not_copy_tomorrow_classes_from_fallback():
    """Sunday empty widget + Monday classes must keep today empty and restore DOM to today."""
    sunday_empty = "My Classes\nDecember 20, 2026\nSunday\n"
    monday_classes = (
        "My Classes\nDecember 21, 2026\nMonday\n"
        "09:15 - 10:10\t\tFAKE101 - Fake Networks\n"
        "Dr Jane Doe (990001)\n"
        "B1 - 302\n"
    )
    widget = _FakeWidget([sunday_empty, monday_classes])
    page = _FakePage(widget)
    crawler = AmizoneCrawler.__new__(AmizoneCrawler)

    sched = crawler._extract_timetable(page)

    assert sched["today"]["classes"] == []
    assert any("FAKE101" in line for line in sched["tomorrow"]["classes"])
    assert widget.next_btn.clicks == 1
    assert widget.prev_btn.clicks == 1
    assert widget.idx == 0


def test_normal_two_day_schedule_reads_both_and_restores_today():
    """When both today and tomorrow have classes, each day gets its own list and DOM resets."""
    day1 = "My Classes\nDecember 21, 2026\nMonday\n09:15 - 10:10\t\tFAKE101 - Fake One\nB1 - 101\n"
    day2 = "My Classes\nDecember 22, 2026\nTuesday\n11:15 - 12:10\t\tFAKE202 - Fake Two\nC2 - 202\n"
    widget = _FakeWidget([day1, day2])
    page = _FakePage(widget)
    crawler = AmizoneCrawler.__new__(AmizoneCrawler)

    sched = crawler._extract_timetable(page)

    assert any("FAKE101" in line for line in sched["today"]["classes"])
    assert not any("FAKE202" in line for line in sched["today"]["classes"])
    assert any("FAKE202" in line for line in sched["tomorrow"]["classes"])
    assert widget.idx == 0


def test_fallback_runs_only_when_widget_selector_missing():
    """If the My Classes widget selector misses, body regex fallback populates today only."""
    body = "My Classes\nDecember 21, 2026\nMonday\n10:15 - 11:10\t\tFAKE303 - Fallback Class\nMy Attendance\n"
    page = _FakePage(widget=None, fallback_body=body)
    crawler = AmizoneCrawler.__new__(AmizoneCrawler)

    sched = crawler._extract_timetable(page)

    assert any("FAKE303" in line for line in sched["today"]["classes"])
    assert sched["tomorrow"]["classes"] == []


def test_stuck_next_button_does_not_duplicate_today_into_tomorrow():
    """If clicking next does not advance the date heading, tomorrow remains empty."""
    day1 = "My Classes\nDecember 21, 2026\nMonday\n09:15 - 10:10\t\tFAKE101 - Fake One\nB1 - 101\n"
    widget = _FakeWidget([day1, day1], advance_on_next=False)
    page = _FakePage(widget)
    crawler = AmizoneCrawler.__new__(AmizoneCrawler)

    sched = crawler._extract_timetable(page)

    assert any("FAKE101" in line for line in sched["today"]["classes"])
    assert sched["tomorrow"]["classes"] == []
