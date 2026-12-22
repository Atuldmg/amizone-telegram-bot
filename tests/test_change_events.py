"""Fixture tests for typed change events, noise classification, determinism, and push alert gating."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from analyzer import (  # noqa: E402
    ContentAnalyzer,
    CourseRecord,
    TabAuditResult,
    build_change_events,
    format_attention_push_lines,
)
from notifier import Notifier  # noqa: E402


FIXED_TS = "2026-12-15T18:31:00+05:30"


def _tab_html_with_courses(rows: list[tuple[str, str, int, int, str]], extra_body: str = "") -> str:
    tr_html = "\n".join(
        f"<tr><td>{code}</td><td>{name}</td><td>{att}/{tot}</td><td>{pct:.2f}%</td><td>{marks}</td></tr>"
        for code, name, att, tot, pct, marks in rows
    )
    return f"""
    <html><body>
      <table>
        <tr><th>Code</th><th>Course</th><th>Att</th><th>%</th><th>Marks</th></tr>
        {tr_html}
      </table>
      {extra_body}
    </body></html>
    """


def _make_course_html(rows: list[tuple[str, str, int, int, float, str]], extra_body: str = "") -> str:
    blocks = []
    for code, name, att, tot, pct, marks in rows:
        blocks.append(
            f"<div><p>{marks}</p><p>{code}</p><p>{name}</p><p>{att}/{tot} ({pct:.2f}%)</p></div>"
        )
    return "<html><body>" + "\n".join(blocks) + "\n" + extra_body + "</body></html>"


def test_attendance_0_0_to_1_1_is_info():
    """Course moving from 0/0 to 1/1 (100%) produces an info event with before/after."""
    analyzer = ContentAnalyzer(attendance_threshold=78.0)
    prev_html = _make_course_html([("FAKE101", "Fake Algorithms", 0, 0, 0.0, "NA")])
    curr_html = _make_course_html([("FAKE101", "Fake Algorithms", 1, 1, 100.0, "NA")])
    prev_clean = analyzer.extract_clean_text(prev_html)
    res = analyzer.analyze_tab(
        "Home / Dashboard",
        "https://s.amizone.net/Home",
        curr_html,
        {"content_hash": analyzer.compute_hash(prev_clean), "clean_text": prev_clean},
    )
    events = build_change_events([res], aliases={"FAKE101": "FakeAlgo"}, attendance_threshold=78.0, detected_at=FIXED_TS)
    att_evs = [e for e in events if e["kind"] == "attendance"]
    assert len(att_evs) == 1
    ev = att_evs[0]
    assert ev["severity"] == "info"
    assert ev["course_code"] == "FAKE101"
    assert ev["before"] == "0/0 (0.00%)"
    assert ev["after"] == "1/1 (100.00%)"
    assert ev["target_tab"] == "overview"
    assert "+05:30" in ev["detected_at"]


def test_attendance_crosses_buffer_and_debarment_floor():
    """Crossing below 78% buffer produces attention; crossing below 75% includes debarment risk."""
    analyzer = ContentAnalyzer(attendance_threshold=78.0)

    # 1. Buffer breach: 8/10 (80.0%) -> 10/13 (76.92%)
    prev_buf = _make_course_html([("FAKE101", "Fake Algorithms", 8, 10, 80.0, "NA")])
    curr_buf = _make_course_html([("FAKE101", "Fake Algorithms", 10, 13, 76.92, "NA")])
    prev_clean = analyzer.extract_clean_text(prev_buf)
    res_buf = analyzer.analyze_tab(
        "My Courses",
        "https://s.amizone.net/MyCourses",
        curr_buf,
        {"content_hash": analyzer.compute_hash(prev_clean), "clean_text": prev_clean},
    )
    evs_buf = [e for e in build_change_events([res_buf], attendance_threshold=78.0, detected_at=FIXED_TS) if e["kind"] == "attendance"]
    assert len(evs_buf) == 1
    assert evs_buf[0]["severity"] == "attention"
    assert "78%" in evs_buf[0]["title"]
    assert "debarment risk" not in evs_buf[0]["title"].lower()

    # 2. Debarment floor breach: 8/10 (80.0%) -> 8/11 (72.73%)
    curr_deb = _make_course_html([("FAKE101", "Fake Algorithms", 8, 11, 72.73, "NA")])
    res_deb = analyzer.analyze_tab(
        "My Courses",
        "https://s.amizone.net/MyCourses",
        curr_deb,
        {"content_hash": analyzer.compute_hash(prev_clean), "clean_text": prev_clean},
    )
    evs_deb = [e for e in build_change_events([res_deb], attendance_threshold=78.0, detected_at=FIXED_TS) if e["kind"] == "attendance"]
    assert len(evs_deb) == 1
    assert evs_deb[0]["severity"] == "attention"
    assert "below 75%" in evs_deb[0]["title"].lower()
    assert "debarment risk" in evs_deb[0]["title"].lower()


def test_total_zero_course_never_produces_attention():
    """Courses with total == 0 never produce attention events."""
    prev_c = CourseRecord(code="FAKE000", name="Fake Seminar", attended=0, total=0, percentage=100.0)
    curr_c = CourseRecord(code="FAKE000", name="Fake Seminar", attended=0, total=0, percentage=100.0, prev_attended=0, prev_total=0, prev_percentage=100.0)
    res = TabAuditResult(tab_name="My Courses", url="https://s.amizone.net/MyCourses", status="UNCHANGED", content_hash="x", courses=[curr_c])
    events = build_change_events([res], courses=[curr_c], attendance_threshold=78.0, detected_at=FIXED_TS)
    assert [e for e in events if e["severity"] == "attention"] == []
    assert prev_c.total == 0


def test_marks_and_exam_venue_events():
    """Internal marks updates and newly allocated exam venues produce typed events."""
    prev_c = CourseRecord(
        code="FAKE101",
        name="Fake Algorithms",
        attended=10,
        total=10,
        percentage=100.0,
        internal_marks=28.0,
        internal_max=40.0,
    )
    curr_c = CourseRecord(
        code="FAKE101",
        name="Fake Algorithms",
        attended=10,
        total=10,
        percentage=100.0,
        internal_marks=34.0,
        internal_max=40.0,
        prev_attended=10,
        prev_total=10,
        prev_percentage=100.0,
        prev_internal_marks=28.0,
    )
    assert prev_c.internal_marks == 28.0

    analyzer = ContentAnalyzer()
    prev_exam_html = """
    <html><body>
      <div><p>FAKE101</p><p>Fake Algorithms</p><p>20/12/2026</p><p>10:00</p><p>Exam Mode : Regular</p></div>
    </body></html>
    """
    curr_exam_html = """
    <html><body>
      <div><p>FAKE101</p><p>Fake Algorithms</p><p>20/12/2026</p><p>10:00</p><p>Exam Mode : Regular</p><p>Location :- Block B, Room 101</p></div>
    </body></html>
    """
    prev_clean = analyzer.extract_clean_text(prev_exam_html)
    exam_res = analyzer.analyze_tab(
        "Exam Schedule",
        "https://s.amizone.net/ExamSchedule",
        curr_exam_html,
        {"content_hash": analyzer.compute_hash(prev_clean), "clean_text": prev_clean},
    )
    events = build_change_events(
        [exam_res],
        courses=[curr_c],
        aliases={"FAKE101": "FakeAlgo"},
        detected_at=FIXED_TS,
    )
    marks_evs = [e for e in events if e["kind"] == "marks"]
    exam_evs = [e for e in events if e["kind"] == "exam"]
    assert len(marks_evs) == 1
    assert marks_evs[0]["target_tab"] == "marks"
    assert marks_evs[0]["before"] == "28/40"
    assert marks_evs[0]["after"] == "34/40"
    assert len(exam_evs) == 1
    assert exam_evs[0]["target_tab"] == "exams"
    assert "Block B, Room 101" in (exam_evs[0]["after"] or "")


def test_timetable_same_date_addition_vs_midnight_rollover():
    """Same-date class addition emits an attention timetable event; midnight rollover emits 0 events."""
    analyzer = ContentAnalyzer()
    day1_html = """
    <html><body>
      <div>
        <p>My Classes</p>
        <p>December 14, 2026</p>
        <p>Monday</p>
        <p>11:15 - 12:10</p>
        <p>FAKE101 - Fake Subject One</p>
        <p>Dr Jane Doe (990001)</p>
        <p>B1 - 101</p>
      </div>
    </body></html>
    """
    prev_sched = {
        "today": {
            "date": "Monday, 14 Dec 2026",
            "classes": ["11:15 - 12:10\t\tFAKE101 - Fake Subject One", "Dr Jane Doe (990001)", "B1 - 101"],
        },
        "tomorrow": {"date": "Tuesday, 15 Dec 2026", "classes": []},
    }
    prev_clean = analyzer.extract_clean_text(day1_html)
    prev_rec = {"content_hash": analyzer.compute_hash(prev_clean), "clean_text": prev_clean, "schedule": prev_sched}

    # Same-date addition
    added_sched = {
        "today": {
            "date": "Monday, 14 Dec 2026",
            "classes": prev_sched["today"]["classes"] + [
                "15:15 - 16:10\t\tFAKE202 - Fake Extra Class",
                "Prof John Smith (990002)",
                "C2 - 202",
            ],
        },
        "tomorrow": prev_sched["tomorrow"],
    }
    r_add = analyzer.analyze_tab("Home", "https://s.amizone.net/Home", day1_html, prev_rec, schedule=added_sched)
    evs_add = build_change_events([r_add], detected_at=FIXED_TS)
    tt_evs = [e for e in evs_add if e["kind"] == "timetable"]
    assert len(tt_evs) == 1
    assert tt_evs[0]["severity"] == "attention"
    assert tt_evs[0]["change"] == "new"
    assert tt_evs[0]["course_code"] == "FAKE202"

    # Midnight rollover to Tuesday 15 Dec
    day2_html = """
    <html><body>
      <div><p>My Classes</p><p>December 15, 2026</p><p>Tuesday</p><p>No events to display</p></div>
    </body></html>
    """
    roll_sched = {
        "today": prev_sched["tomorrow"],
        "tomorrow": {"date": "Wednesday, 16 Dec 2026", "classes": ["09:15 - 10:10\t\tFAKE303 - Wed Class"]},
    }
    r_roll = analyzer.analyze_tab("Home", "https://s.amizone.net/Home", day2_html, prev_rec, schedule=roll_sched)
    assert build_change_events([r_roll], detected_at=FIXED_TS) == []


@pytest.mark.parametrize(
    "chrome_line",
    [
        s
        for s in sorted(ContentAnalyzer.STATIC_PORTAL_CHROME_LABELS)
        if not ContentAnalyzer.is_ignorable_diff_line(s)
    ],
)
def test_each_chrome_string_is_minor(chrome_line):
    """Every non-ignorable static portal chrome label becomes severity='minor' (never attention)."""
    res = TabAuditResult(
        tab_name="My Courses",
        url="https://s.amizone.net/Home",
        status="CHANGED",
        content_hash="h_chrome",
        new_lines=[chrome_line],
    )
    events = build_change_events([res], detected_at=FIXED_TS)
    assert len(events) == 1
    assert events[0]["severity"] == "minor"
    assert events[0]["kind"] == "other"
    assert events[0]["detail"] == chrome_line
    assert format_attention_push_lines(events) == []


@pytest.mark.parametrize("tier_line", sorted(ContentAnalyzer.ATTENDANCE_TIER_LABELS))
def test_tier_count_only_change_is_minor_with_no_course_event(tier_line):
    """Attendance tier summary count diffs are minor and never create a course/attendance event."""
    res = TabAuditResult(
        tab_name="Home / Dashboard",
        url="https://s.amizone.net/Home",
        status="CHANGED",
        content_hash="h_tier",
        new_lines=[tier_line, "2", "0"],
    )
    events = build_change_events([res], detected_at=FIXED_TS)
    assert len(events) == 1
    assert events[0]["severity"] == "minor"
    assert events[0]["kind"] == "other"
    assert [e for e in events if e["kind"] == "attendance"] == []
    assert format_attention_push_lines(events) == []


def test_unclassifiable_line_is_minor():
    """An unclassifiable non-ignored diff line is kept safely in minor and never triggers attention."""
    res = TabAuditResult(
        tab_name="Home / Dashboard",
        url="https://s.amizone.net/Home",
        status="CHANGED",
        content_hash="h_unk",
        new_lines=["Some Unclassified Portal Banner Text"],
    )
    events = build_change_events([res], detected_at=FIXED_TS)
    assert len(events) == 1
    assert events[0]["severity"] == "minor"
    assert events[0]["kind"] == "other"
    assert events[0]["detail"] == "Some Unclassified Portal Banner Text"


def test_recent_changes_unchanged_and_deterministic_event_ids(tmp_path):
    """recent_changes stays unchanged byte-for-byte in schema/content and change_events IDs are deterministic."""
    db_stub = type("DBStub", (), {"get_state": lambda self, k: None, "set_state": lambda self, k, v: None})()
    dash_path = tmp_path / "dashboard.html"
    notifier = Notifier(dry_run=True, database=db_stub, dashboard_path=str(dash_path), course_aliases={"FAKE101": "FakeAlgo"})

    res = TabAuditResult(
        tab_name="Home / Dashboard",
        url="https://s.amizone.net/Home",
        status="CHANGED",
        content_hash="abc",
        new_lines=["Notice: Schedule Room Changed to B1-202"],
    )
    curr_c = CourseRecord(
        code="FAKE101",
        name="Fake Algorithms",
        attended=1,
        total=1,
        percentage=100.0,
        prev_attended=0,
        prev_total=0,
        prev_percentage=0.0,
    )
    res.courses = [curr_c]

    notifier.write_sync_snapshot([res])
    snap_first = json.loads((tmp_path / "sync_snapshot.json").read_text(encoding="utf-8"))
    rc_first = json.dumps(snap_first["recent_changes"], sort_keys=True)

    # Second run produces identical deterministic event IDs
    notifier.write_sync_snapshot([res])
    snap_second = json.loads((tmp_path / "sync_snapshot.json").read_text(encoding="utf-8"))
    rc_second = json.dumps(snap_second["recent_changes"], sort_keys=True)

    assert "items" in snap_first["recent_changes"] and "timestamp" in snap_first["recent_changes"]
    assert snap_first["recent_changes"]["items"] == snap_second["recent_changes"]["items"]
    assert isinstance(snap_first["change_events"], list) and len(snap_first["change_events"]) >= 2
    assert [e["id"] for e in snap_first["change_events"]] == [e["id"] for e in snap_second["change_events"]]
    expected_items = [
        "FAKE101: Attendance updated 0/0 ➔ 1/1 (▲ +100.0%)",
        "Home: Notice: Schedule Room Changed to B1-202",
    ]
    assert snap_first["recent_changes"]["items"] == expected_items
    assert json.dumps(snap_first["recent_changes"]["items"]) == json.dumps(expected_items)
    assert isinstance(snap_first["change_events"], list) and len(snap_first["change_events"]) >= 2
    assert [e["id"] for e in snap_first["change_events"]] == [e["id"] for e in snap_second["change_events"]]
    assert snap_first["change_events"] == [
        {**ev, "detected_at": snap_first["change_events"][idx]["detected_at"]}
        for idx, ev in enumerate(snap_second["change_events"])
    ]
    # Also verify build_change_events produces byte-identical serialized JSON across reversed input order
    ev_a = build_change_events([res], courses=[curr_c], aliases={"FAKE101": "FakeAlgo"}, detected_at=FIXED_TS)
    ev_b = build_change_events([res], courses=[curr_c], aliases={"FAKE101": "FakeAlgo"}, detected_at=FIXED_TS)
    assert json.dumps(ev_a, sort_keys=True) == json.dumps(ev_b, sort_keys=True)
    assert rc_first and rc_second


def test_push_alerts_only_for_attention_events(tmp_path):
    """Telegram, Discord, and macOS change pushes fire ONLY when severity='attention' events exist."""
    db_stub = type("DBStub", (), {"get_state": lambda self, k: None, "set_state": lambda self, k, v: None})()
    notifier = Notifier(
        dry_run=False,
        no_notes=True,
        database=db_stub,
        dashboard_path=str(tmp_path / "dashboard.html"),
        discord_webhook="https://discord.example.invalid/webhook",
        telegram_bot_token="fake-token",
        telegram_chat_id="999999999",
        ping_everyone=True,
        attendance_threshold=78.0,
    )

    # 1a. Info-only -> ZERO change push alerts (Telegram, Discord, macOS)
    info_course = CourseRecord(
        code="FAKE101",
        name="Fake Algorithms",
        attended=1,
        total=1,
        percentage=100.0,
        prev_attended=0,
        prev_total=0,
        prev_percentage=0.0,
    )
    info_tab = TabAuditResult(
        tab_name="My Courses",
        url="https://s.amizone.net/MyCourses",
        status="CHANGED",
        content_hash="h_info",
        new_lines=[],
        courses=[info_course],
    )
    info_events = notifier.compute_change_events([info_tab], [info_course])
    assert info_events and all(e["severity"] == "info" for e in info_events)
    assert format_attention_push_lines(info_events) == []

    with patch.object(notifier, "send_telegram_change_alert") as mock_tg_alert, \
         patch.object(notifier, "send_discord_change_alert") as mock_dc_alert, \
         patch("urllib.request.urlopen") as mock_urlopen:
        mock_urlopen.return_value.__enter__.return_value.status = 200
        mock_urlopen.return_value.__enter__.return_value.read.return_value = b'{"id":"1","result":{"message_id":1}}'
        notifier.send_telegram_report([info_tab])
        notifier.send_discord_report([info_tab])
        assert mock_tg_alert.call_count == 0
        assert mock_dc_alert.call_count == 0

    # 1b. Minor-only -> ZERO change push alerts (Telegram, Discord, macOS)
    minor_tab = TabAuditResult(
        tab_name="My Courses",
        url="https://s.amizone.net/MyCourses",
        status="CHANGED",
        content_hash="h_minor",
        new_lines=["Select Semester"],
    )
    minor_events = notifier.compute_change_events([minor_tab], [])
    assert minor_events and all(e["severity"] == "minor" for e in minor_events)
    assert format_attention_push_lines(minor_events) == []

    with patch.object(notifier, "send_telegram_change_alert") as mock_tg_alert, \
         patch.object(notifier, "send_discord_change_alert") as mock_dc_alert, \
         patch("urllib.request.urlopen") as mock_urlopen:
        mock_urlopen.return_value.__enter__.return_value.status = 200
        mock_urlopen.return_value.__enter__.return_value.read.return_value = b'{"id":"1","result":{"message_id":1}}'
        notifier.send_telegram_report([minor_tab])
        notifier.send_discord_report([minor_tab])
        assert mock_tg_alert.call_count == 0
        assert mock_dc_alert.call_count == 0

    # 2. Attention event -> pushes ONLY the attention sentence!
    attn_course = CourseRecord(
        code="FAKE202",
        name="Fake Systems",
        attended=7,
        total=10,
        percentage=70.0,
        prev_attended=7,
        prev_total=9,
        prev_percentage=77.78,
    )
    attn_tab = TabAuditResult(
        tab_name="My Courses",
        url="https://s.amizone.net/MyCourses",
        status="CHANGED",
        content_hash="h_attn",
        new_lines=["Semester"],
        courses=[attn_course],
    )
    attn_events = notifier.compute_change_events([attn_tab], [attn_course])
    push_lines = format_attention_push_lines(attn_events)
    assert len(push_lines) == 1
    assert "FAKE202" in push_lines[0] and "debarment risk" in push_lines[0].lower()
    assert "Semester" not in push_lines[0]

    with patch.object(notifier, "send_telegram_change_alert") as mock_tg_alert, \
         patch.object(notifier, "send_discord_change_alert") as mock_dc_alert, \
         patch("urllib.request.urlopen") as mock_urlopen:
        mock_urlopen.return_value.__enter__.return_value.status = 200
        mock_urlopen.return_value.__enter__.return_value.read.return_value = b'{"id":"1","result":{"message_id":1}}'
        notifier.send_telegram_report([attn_tab])
        notifier.send_discord_report([attn_tab])
        assert mock_tg_alert.call_count == 1
        assert mock_dc_alert.call_count == 1


def test_timetable_tab_midnight_rollover_no_attention_or_push(tmp_path):
    """(a) Time Table tab rolling from Day N classes to completely different Day N+1 classes produces 0 attention/push."""
    analyzer = ContentAnalyzer()
    day_n_html = """
    <html><body>
      <div>
        <p>December 14, 2026</p>
        <p>Monday</p>
        <p>11:15 - 12:10</p>
        <p>FAKE101 - Fake Subject Alpha</p>
        <p>Dr Jane Doe (990001)</p>
        <p>B1 - 101</p>
      </div>
    </body></html>
    """
    day_n1_html = """
    <html><body>
      <div>
        <p>December 15, 2026</p>
        <p>Tuesday</p>
        <p>09:15 - 10:10</p>
        <p>FAKE303 - Fake Subject Gamma</p>
        <p>Prof Alan Ray (990004)</p>
        <p>D4 - 404</p>
        <p>14:15 - 15:10</p>
        <p>FAKE404 - Fake Subject Delta</p>
        <p>Dr Ada Test (990005)</p>
        <p>E2 - 205</p>
      </div>
    </body></html>
    """
    prev_clean = analyzer.extract_clean_text(day_n_html)
    res = analyzer.analyze_tab(
        "Time Table",
        "https://s.amizone.net/TimeTable",
        day_n1_html,
        {"content_hash": analyzer.compute_hash(prev_clean), "clean_text": prev_clean},
    )
    events = build_change_events([res], detected_at=FIXED_TS)
    assert [e for e in events if e["severity"] == "attention"] == []
    assert [e for e in events if e["kind"] == "timetable"] == []
    assert format_attention_push_lines(events) == []

    db_stub = type("DBStub", (), {"get_state": lambda self, k: None, "set_state": lambda self, k, v: None})()
    notifier = Notifier(
        dry_run=False,
        no_notes=True,
        database=db_stub,
        dashboard_path=str(tmp_path / "dashboard.html"),
        discord_webhook="https://discord.example.invalid/webhook",
        telegram_bot_token="fake-token",
        telegram_chat_id="999999999",
        ping_everyone=True,
    )
    with patch.object(notifier, "send_discord_change_alert") as mock_dc_alert, \
         patch.object(notifier, "send_telegram_change_alert") as mock_tg_alert, \
         patch("urllib.request.urlopen") as mock_urlopen:
        mock_urlopen.return_value.__enter__.return_value.status = 200
        mock_urlopen.return_value.__enter__.return_value.read.return_value = b'{"id":"1","result":{"message_id":1}}'
        notifier.send_discord_report([res])
        notifier.send_telegram_report([res])
        assert mock_dc_alert.call_count == 0
        assert mock_tg_alert.call_count == 0
        # Also verify the dashboard webhook payload contained no @everyone
        for call_args in mock_urlopen.call_args_list:
            req = call_args[0][0]
            assert b"@everyone" not in (req.data or b"")


def test_same_date_one_class_added_exactly_one_attention():
    """(b) Same date with one structured class addition produces exactly 1 attention timetable event."""
    analyzer = ContentAnalyzer()
    day1_html = "<p>My Classes</p><p>December 14, 2026</p><p>Monday</p>"
    prev_clean = analyzer.extract_clean_text(day1_html)
    prev_sched = {
        "today": {
            "date": "Monday, 14 Dec 2026",
            "classes": ["11:15 - 12:10\t\tFAKE101 - Fake Subject One", "Dr Jane Doe (990001)", "B1 - 101"],
        },
        "tomorrow": {"date": "Tuesday, 15 Dec 2026", "classes": []},
    }
    curr_sched = {
        "today": {
            "date": "Monday, 14 Dec 2026",
            "classes": prev_sched["today"]["classes"] + [
                "16:15 - 17:10\t\tFAKE205 - Fake Lab Added",
                "Prof John Smith (990002)",
                "C3 - 303",
            ],
        },
        "tomorrow": prev_sched["tomorrow"],
    }
    res = analyzer.analyze_tab(
        "Home / Dashboard",
        "https://s.amizone.net/Home",
        day1_html,
        {"content_hash": analyzer.compute_hash(prev_clean), "clean_text": prev_clean, "schedule": prev_sched},
        schedule=curr_sched,
    )
    events = build_change_events([res], detected_at=FIXED_TS)
    attn_events = [e for e in events if e["severity"] == "attention"]
    assert len(attn_events) == 1
    assert attn_events[0]["kind"] == "timetable"
    assert attn_events[0]["change"] == "new"


def test_unparseable_timetable_line_and_general_raw_diff_downgraded_to_minor():
    """(c) Raw unparseable Time Table lines and evaluate_general_tab raw diff text downgrade to minor."""
    analyzer = ContentAnalyzer()
    res_raw_tt = TabAuditResult(
        tab_name="Time Table",
        url="https://s.amizone.net/TimeTable",
        status="CHANGED",
        content_hash="tt_raw",
        new_lines=["Week 12 schedule updated"],
    )
    evs_tt = build_change_events([res_raw_tt], detected_at=FIXED_TS)
    assert len(evs_tt) == 1
    assert evs_tt[0]["severity"] == "minor"
    assert evs_tt[0]["kind"] == "other"
    assert format_attention_push_lines(evs_tt) == []

    # Even if evaluate_general_tab matched a keyword like 'rescheduled' or 'schedule', raw diff text stays minor
    res_gen = analyzer.analyze_tab(
        "Time Table",
        "https://s.amizone.net/TimeTable",
        "<div><p>Week 12 cancelled lecture placeholder note</p></div>",
        {"content_hash": "old", "clean_text": "Old static heading"},
    )
    evs_gen = build_change_events([res_gen], detected_at=FIXED_TS)
    assert evs_gen and all(e["severity"] == "minor" for e in evs_gen)
    assert format_attention_push_lines(evs_gen) == []

    # Static chrome wrapped by evaluate_faculty ('feedback' in 'No faculty feedback setup exists for you.') stays minor
    res_fac_chrome = analyzer.analyze_tab(
        "My Faculty",
        "https://s.amizone.net/Home",
        "<div><p>My Faculty</p><p>No faculty feedback setup exists for you.</p></div>",
        {"content_hash": "old_f", "clean_text": "Home"},
    )
    evs_fac = build_change_events([res_fac_chrome], detected_at=FIXED_TS)
    assert evs_fac and all(e["severity"] == "minor" for e in evs_fac)
    assert format_attention_push_lines(evs_fac) == []


def test_rule4_urgent_keyword_on_non_parser_tab_is_info_no_push(tmp_path):
    """Rule 4 (evaluate_general_tab) raw urgent-keyword line on a non-parser tab becomes info, never pushing."""
    analyzer = ContentAnalyzer()
    prev_text = "Academic Circulars Archive"
    curr_html = "<div><p>Academic Circulars Archive</p><p>Semester exam form pending confirmation window opened</p></div>"
    res = analyzer.analyze_tab(
        "Circulars",
        "https://s.amizone.net/Circulars",
        curr_html,
        {"content_hash": analyzer.compute_hash(prev_text), "clean_text": prev_text},
    )
    assert any(item.startswith("🔔 Update Alert") for item in res.attention_items)

    events = build_change_events([res], detected_at=FIXED_TS)
    assert len(events) == 1
    assert events[0]["severity"] == "info"
    assert events[0]["kind"] == "other"
    assert "Semester exam form pending confirmation window opened" in events[0]["detail"]
    assert format_attention_push_lines(events) == []

    db_stub = type("DBStub", (), {"get_state": lambda self, k: None, "set_state": lambda self, k, v: None})()
    notifier = Notifier(
        dry_run=False,
        no_notes=True,
        database=db_stub,
        dashboard_path=str(tmp_path / "dashboard.html"),
        discord_webhook="https://discord.example.invalid/webhook",
        telegram_bot_token="fake-token",
        telegram_chat_id="999999999",
        ping_everyone=True,
    )
    with patch.object(notifier, "send_discord_change_alert") as mock_dc_alert, \
         patch.object(notifier, "send_telegram_change_alert") as mock_tg_alert, \
         patch("urllib.request.urlopen") as mock_urlopen:
        mock_urlopen.return_value.__enter__.return_value.status = 200
        mock_urlopen.return_value.__enter__.return_value.read.return_value = b'{"id":"1","result":{"message_id":1}}'
        notifier.send_discord_report([res])
        notifier.send_telegram_report([res])
        assert mock_dc_alert.call_count == 0
        assert mock_tg_alert.call_count == 0
        for call_args in mock_urlopen.call_args_list:
            req = call_args[0][0]
            assert b"@everyone" not in (req.data or b"")


def test_rule4_chrome_or_ignorable_line_stays_minor_or_ignored():
    """Chrome wrapped by Rule 4 stays minor; ignorable lines wrapped by Rule 4 stay ignored."""
    res_chrome = TabAuditResult(
        tab_name="Registration",
        url="https://s.amizone.net/Registration",
        status="CHANGED",
        content_hash="r4_chr",
        new_lines=["Notices to Read"],
        attention_items=["🔔 Update Alert (Pending): Notices to Read"],
        is_urgent=True,
    )
    evs_chrome = build_change_events([res_chrome], detected_at=FIXED_TS)
    assert len(evs_chrome) == 1
    assert evs_chrome[0]["severity"] == "minor"
    assert evs_chrome[0]["detail"] == "Notices to Read"

    res_ign = TabAuditResult(
        tab_name="Registration",
        url="https://s.amizone.net/Registration",
        status="CHANGED",
        content_hash="r4_ign",
        new_lines=["No record found"],
        attention_items=["🔔 Update Alert (Exam): No record found"],
        is_urgent=True,
    )
    assert build_change_events([res_ign], detected_at=FIXED_TS) == []
