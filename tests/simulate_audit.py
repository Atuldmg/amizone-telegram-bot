#!/usr/bin/env python3
"""Simulate an end-to-end two-phase Amizone audit using mock fixtures.

Demonstrates:
Phase 1: Baseline initialization across all tabs (no false change alerts).
Phase 2: Change detection with low attendance warning, admit card/date sheet release,
         and pending fee alerts.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Add project root to sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from analyzer import ContentAnalyzer
from db import Database
from notifier import Notifier

FIXTURES = BASE_DIR / "tests" / "fixtures"


def load_fixture(name: str) -> str:
    with open(FIXTURES / name, "r", encoding="utf-8") as f:
        return f.read()


def run_simulation():
    demo_db_path = BASE_DIR / "test_demo.db"
    if demo_db_path.exists():
        demo_db_path.unlink()

    db = Database(db_path=demo_db_path)
    analyzer = ContentAnalyzer(
        attendance_threshold=78.0,
        urgent_keywords=["exam", "admit card", "date sheet", "result", "due", "pending"],
    )
    notifier = Notifier(dry_run=True, no_notes=True)

    print("=" * 65)
    print("▶ PHASE 1: INITIAL SCAN (ESTABLISHING BASELINE SNAPSHOTS)")
    print("=" * 65)

    phase1_tabs = [
        {"tab_name": "Home / Dashboard", "url": "https://s.amizone.net/Home", "html": load_fixture("dashboard_v1.html")},
        {"tab_name": "Courses & Attendance", "url": "https://s.amizone.net/Courses", "html": load_fixture("courses_low_attendance.html")},
        {"tab_name": "Examination", "url": "https://s.amizone.net/Exam", "html": load_fixture("examination_v1.html")},
        {"tab_name": "Fee Details", "url": "https://s.amizone.net/Fees", "html": load_fixture("fees_v1.html")},
    ]

    phase1_results = []
    for tab in phase1_tabs:
        prev = db.get_tab(tab["tab_name"])
        res = analyzer.analyze_tab(tab["tab_name"], tab["url"], tab["html"], prev)
        phase1_results.append(res)
        db.upsert_tab(tab["tab_name"], tab["url"], res.content_hash, res.clean_text)

    notifier.dispatch(phase1_results)

    print("\n" + "=" * 65)
    print("▶ PHASE 2: SUBSEQUENT SCAN (DETECTING CHANGES & TRIAGE ALERTS)")
    print("=" * 65)

    phase2_tabs = [
        {"tab_name": "Home / Dashboard", "url": "https://s.amizone.net/Home", "html": load_fixture("dashboard_v2.html")},
        {"tab_name": "Courses & Attendance", "url": "https://s.amizone.net/Courses", "html": load_fixture("courses_low_attendance.html")},
        {"tab_name": "Examination", "url": "https://s.amizone.net/Exam", "html": load_fixture("examination_v2.html")},
        {"tab_name": "Fee Details", "url": "https://s.amizone.net/Fees", "html": load_fixture("fees_v2.html")},
    ]

    phase2_results = []
    for tab in phase2_tabs:
        prev = db.get_tab(tab["tab_name"])
        res = analyzer.analyze_tab(tab["tab_name"], tab["url"], tab["html"], prev)
        phase2_results.append(res)

    notifier.dispatch(phase2_results)

    # Clean up demo database
    if demo_db_path.exists():
        demo_db_path.unlink()


if __name__ == "__main__":
    run_simulation()
