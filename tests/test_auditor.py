"""Unit and integration tests for AmizoneAuditor.

Verifies:
1. First scan creates a baseline without false change alerts.
2. Second identical scan marks all tabs UNCHANGED.
3. Modified tab HTML triggers CHANGED with accurate difflib lines and attention alerts.
4. Attendance evaluation flags courses below threshold (78%).
5. Examination and Fee triage rules.
6. Database storage persistence.
7. Report formatting and notification logic.
"""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

# Add parent directory to path so modules can be imported
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analyzer import ContentAnalyzer, TabAuditResult
from db import Database
from notifier import Notifier


FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture
def fixtures() -> dict[str, str]:
    """Load mock HTML fixtures."""
    files = {
        "dash_v1": "dashboard_v1.html",
        "dash_v2": "dashboard_v2.html",
        "courses_low": "courses_low_attendance.html",
        "courses_high": "courses_high_attendance.html",
        "exam_v1": "examination_v1.html",
        "exam_v2": "examination_v2.html",
        "fees_v1": "fees_v1.html",
        "fees_v2": "fees_v2.html",
    }
    loaded = {}
    for key, filename in files.items():
        with open(FIXTURES_DIR / filename, "r", encoding="utf-8") as f:
            loaded[key] = f.read()
    return loaded


@pytest.fixture
def temp_db(tmp_path: Path) -> Database:
    """Create a temporary isolated SQLite database."""
    db_file = tmp_path / "test_amizone.db"
    return Database(db_path=db_file)


@pytest.fixture
def analyzer() -> ContentAnalyzer:
    """Default analyzer instance with 78% attendance threshold."""
    return ContentAnalyzer(
        attendance_threshold=78.0,
        urgent_keywords=[
            "exam",
            "admit card",
            "date sheet",
            "result",
            "due",
            "pending",
            "cancelled",
            "rescheduled",
        ],
    )


class TestAmizoneAuditorLifecycle:
    """Tests baseline creation, unchanged state detection, and diff extraction."""

    def test_first_scan_creates_baseline_without_false_changes(
        self, temp_db: Database, analyzer: ContentAnalyzer, fixtures: dict[str, str]
    ):
        """Requirement 1: First scan creates baseline without false change alerts."""
        tabs = [
            ("Home / Dashboard", "https://s.amizone.net/Home", fixtures["dash_v1"]),
            ("Courses", "https://s.amizone.net/Courses", fixtures["courses_high"]),
            ("Examination", "https://s.amizone.net/Exam", fixtures["exam_v1"]),
            ("Fee Details", "https://s.amizone.net/Fees", fixtures["fees_v1"]),
        ]

        for tab_name, url, html in tabs:
            # Baseline check: no record exists in DB yet
            prev = temp_db.get_tab(tab_name)
            assert prev is None

            result = analyzer.analyze_tab(
                tab_name=tab_name,
                url=url,
                html_content=html,
                previous_record=prev,
            )

            # Must be FIRST_RUN, never false CHANGED
            assert result.status == "FIRST_RUN"
            assert result.new_lines == []
            assert result.content_hash != ""

            # Save baseline snapshot into DB
            temp_db.upsert_tab(
                tab_name=tab_name,
                url=url,
                content_hash=result.content_hash,
                clean_text=result.clean_text,
            )

        # Verify all tabs stored in DB
        all_stored = temp_db.get_all_tabs()
        assert len(all_stored) == 4

    def test_second_identical_scan_marks_all_tabs_unchanged(
        self, temp_db: Database, analyzer: ContentAnalyzer, fixtures: dict[str, str]
    ):
        """Requirement 2: Second identical scan marks all tabs UNCHANGED."""
        tabs = [
            ("Home / Dashboard", "https://s.amizone.net/Home", fixtures["dash_v1"]),
            ("Courses", "https://s.amizone.net/Courses", fixtures["courses_high"]),
            ("Examination", "https://s.amizone.net/Exam", fixtures["exam_v1"]),
            ("Fee Details", "https://s.amizone.net/Fees", fixtures["fees_v1"]),
        ]

        # Populate initial baseline
        for tab_name, url, html in tabs:
            res = analyzer.analyze_tab(tab_name, url, html, None)
            temp_db.upsert_tab(tab_name, url, res.content_hash, res.clean_text)

        # Second scan with identical content
        for tab_name, url, html in tabs:
            prev = temp_db.get_tab(tab_name)
            assert prev is not None

            result = analyzer.analyze_tab(
                tab_name=tab_name,
                url=url,
                html_content=html,
                previous_record=prev,
            )

            assert result.status == "UNCHANGED"
            assert result.new_lines == []
            assert result.content_hash == prev["content_hash"]

    def test_modified_tab_triggers_changed_with_accurate_difflib_lines(
        self, temp_db: Database, analyzer: ContentAnalyzer, fixtures: dict[str, str]
    ):
        """Requirement 3: Modified tab HTML triggers CHANGED with accurate difflib lines."""
        # 1. Baseline with dashboard_v1
        tab_name = "Home / Dashboard"
        url = "https://s.amizone.net/Home"
        res_v1 = analyzer.analyze_tab(tab_name, url, fixtures["dash_v1"], None)
        temp_db.upsert_tab(tab_name, url, res_v1.content_hash, res_v1.clean_text)

        # 2. Modify to dashboard_v2
        prev = temp_db.get_tab(tab_name)
        res_v2 = analyzer.analyze_tab(tab_name, url, fixtures["dash_v2"], prev)

        assert res_v2.status == "CHANGED"
        assert len(res_v2.new_lines) >= 1
        # Check that the added announcement is correctly isolated
        added_text = " ".join(res_v2.new_lines)
        assert "Urgent Notice: Campus Hackathon registrations extended till Dec 5th." in added_text


class TestTriageRules:
    """Tests domain attention rules for Attendance, Examinations, and Fees."""

    def test_courses_low_attendance_rule(
        self, analyzer: ContentAnalyzer, fixtures: dict[str, str]
    ):
        """Verifies flagging any subject below 78% attendance."""
        res = analyzer.analyze_tab(
            tab_name="Courses & Attendance",
            url="https://s.amizone.net/Courses",
            html_content=fixtures["courses_low"],
            previous_record=None,
        )

        # In courses_low fixture: OS is 72%, Computer Networks is 75%, AI/ML is 90%
        assert res.is_urgent is True
        alerts = " ".join(res.attention_items)
        assert "Operating Systems" in alerts
        assert "72.0%" in alerts
        assert "Computer Networks" in alerts
        assert "75.0%" in alerts
        assert "Artificial Intelligence" not in alerts  # 90% should NOT be flagged

    def test_courses_high_attendance_no_alerts(
        self, analyzer: ContentAnalyzer, fixtures: dict[str, str]
    ):
        """Verifies no low attendance alert when all subjects >= 78%."""
        res = analyzer.analyze_tab(
            tab_name="Courses & Attendance",
            url="https://s.amizone.net/Courses",
            html_content=fixtures["courses_high"],
            previous_record=None,
        )

        attendance_alerts = [item for item in res.attention_items if "Low Attendance" in item]
        assert len(attendance_alerts) == 0

    def test_examination_alerts(
        self, temp_db: Database, analyzer: ContentAnalyzer, fixtures: dict[str, str]
    ):
        """Verifies detection of admit cards and date sheet announcements."""
        tab_name = "Examination"
        url = "https://s.amizone.net/Exam"

        # Baseline
        res_v1 = analyzer.analyze_tab(tab_name, url, fixtures["exam_v1"], None)
        temp_db.upsert_tab(tab_name, url, res_v1.content_hash, res_v1.clean_text)

        # Update with date sheet and admit card
        prev = temp_db.get_tab(tab_name)
        res_v2 = analyzer.analyze_tab(tab_name, url, fixtures["exam_v2"], prev)

        assert res_v2.status == "CHANGED"
        assert res_v2.is_urgent is True
        alerts = " ".join(res_v2.attention_items)
        assert "Date Sheet" in alerts
        assert "Admit Card" in alerts

    def test_fees_pending_due_alerts(
        self, temp_db: Database, analyzer: ContentAnalyzer, fixtures: dict[str, str]
    ):
        """Verifies detection of pending fees and dues."""
        tab_name = "Fee Details"
        url = "https://s.amizone.net/Fees"

        # Baseline
        res_v1 = analyzer.analyze_tab(tab_name, url, fixtures["fees_v1"], None)
        temp_db.upsert_tab(tab_name, url, res_v1.content_hash, res_v1.clean_text)

        # Update with pending dues
        prev = temp_db.get_tab(tab_name)
        res_v2 = analyzer.analyze_tab(tab_name, url, fixtures["fees_v2"], prev)

        assert res_v2.status == "CHANGED"
        assert res_v2.is_urgent is True
        alerts = " ".join(res_v2.attention_items)
        assert "Pending" in alerts or "due" in alerts.lower()

    def test_holidays_and_calendar_parsing(self, analyzer: ContentAnalyzer):
        """Verifies parsing of holiday announcements in current month."""
        from datetime import datetime
        now = datetime.now()
        month_name = now.strftime("%B")
        sample_text = f"""
        University Circular
        Notice for Guru Nanak Jayanti Gazetted Holiday
        Date: 15 {month_name} 2026
        All university classes will remain closed.
        """
        holidays = analyzer.parse_holidays(sample_text)
        assert len(holidays) >= 1
        assert "Guru Nanak Jayanti" in holidays[0].name or "Holiday" in holidays[0].name
        assert holidays[0].is_current_month is True

    def test_faculty_parsing_and_alerts(self, analyzer: ContentAnalyzer):
        """Verifies faculty mapping and cancellation alerts."""
        faculty_text = """
        [CSIT247]
        Object Oriented Programming Using Java Language
        Dr Rachna  Jain
        Post Message
        """
        parsed = analyzer.parse_faculty(faculty_text)
        assert len(parsed) == 1
        assert parsed[0]["course"] == "CSIT247"
        assert "Rachna" in parsed[0]["name"]

        # Test faculty message alert
        alerts = analyzer.evaluate_faculty(faculty_text, ["Message from Faculty: Java lecture cancelled tomorrow"], False)
        assert len(alerts) == 1
        assert "Faculty Update" in alerts[0]


class TestDatabaseWrapper:
    """Verifies SQLite storage functionality."""

    def test_database_crud(self, temp_db: Database):
        # Insert
        temp_db.upsert_tab("Tab1", "http://amizone/1", "hash1", "text 1")
        tab = temp_db.get_tab("Tab1")
        assert tab is not None
        assert tab["tab_name"] == "Tab1"
        assert tab["content_hash"] == "hash1"
        assert tab["clean_text"] == "text 1"

        # Update
        temp_db.upsert_tab("Tab1", "http://amizone/1_updated", "hash2", "text 2")
        updated = temp_db.get_tab("Tab1")
        assert updated["content_hash"] == "hash2"
        assert updated["clean_text"] == "text 2"
        assert updated["url"] == "http://amizone/1_updated"

        # Clear
        temp_db.clear_all()
        assert temp_db.get_tab("Tab1") is None
        assert len(temp_db.get_all_tabs()) == 0


class TestNotifierReports:
    """Verifies report generation and notification dispatch."""

    def test_plaintext_report_formatting(self):
        notifier = Notifier(dry_run=True, no_notes=True)
        results = [
            TabAuditResult(
                tab_name="Home",
                url="http://amizone/home",
                status="UNCHANGED",
                content_hash="h1",
            ),
            TabAuditResult(
                tab_name="Courses",
                url="http://amizone/courses",
                status="CHANGED",
                content_hash="h2",
                new_lines=["Operating Systems: 72%"],
                attention_items=["⚠️ Low Attendance: 'Operating Systems' is at 72.0%"],
                is_urgent=True,
            ),
        ]

        report = notifier.format_plaintext_report(results)
        assert "AMIZONE ACADEMIC BRIEFING" in report
        assert "TIMETABLE AT A GLANCE" in report
        assert "Today" in report
        assert "Tomorrow" in report

    def test_html_report_formatting(self):
        notifier = Notifier(dry_run=True, no_notes=True)
        results = [
            TabAuditResult(
                tab_name="Examination",
                url="http://amizone/exam",
                status="CHANGED",
                content_hash="h3",
                new_lines=["Admit Card Released"],
                attention_items=["🚨 Examination Notice: Admit Card Released"],
                is_urgent=True,
            )
        ]

        html_body = notifier.format_html_report(results)
        assert "Amizone Academic Briefing" in html_body
        assert "Class Schedule" in html_body
        assert "Portal Updates & Changes" in html_body
        assert "Admit Card Released" in html_body

    def test_dry_run_dispatch_does_not_call_system(self):
        notifier = Notifier(dry_run=True, no_notes=True)
        results = [
            TabAuditResult(
                tab_name="Dashboard",
                url="http://amizone",
                status="UNCHANGED",
                content_hash="hash",
            )
        ]
        # Should execute cleanly without error
        notifier.dispatch(results)

    def test_contextual_notification_decisions(self):
        """Verifies specific notification titles and subtitles based on change context."""
        notifier = Notifier(dry_run=True, no_notes=True)
        notifications_sent = []

        def mock_notify(title, subtitle, message):
            notifications_sent.append((title, subtitle, message))
            return True

        notifier.send_macos_notification = mock_notify

        # Case 1: Timetable changed
        results_timetable = [
            TabAuditResult(
                tab_name="Time Table",
                url="http://amizone/timetable",
                status="CHANGED",
                content_hash="tt1",
                new_lines=["Class time moved on Mon 14 Dec for CSIT247: 11:15 -> 14:00"],
            )
        ]
        notifier.dispatch(results_timetable)
        assert any("Rescheduled" in s[1] for s in notifications_sent)

        # Case 2: No changes (all quiet)
        notifications_sent.clear()
        results_unchanged = [
            TabAuditResult(
                tab_name="Home",
                url="http://amizone/home",
                status="UNCHANGED",
                content_hash="h1",
            )
        ]
        notifier.dispatch(results_unchanged)
        assert any("No Changes" in s[1] for s in notifications_sent)

    def test_discord_status_alert(self):
        notifier = Notifier(dry_run=True, no_notes=True, discord_webhook="http://fake.webhook")
        # In dry run, returns False without making network call
        assert notifier.send_discord_status_alert(is_online=False, status_code=502, status_message="SERVER_DOWN_502") is False

    def test_discord_ping_everyone_payload(self):
        import json
        from unittest.mock import patch, MagicMock
        notifier = Notifier(dry_run=False, no_notes=True, discord_webhook="https://discord.com/fake", ping_everyone=True)

        # 1. On ALL CLEAR run, @everyone is omitted to avoid notification fatigue
        results_clear = [
            TabAuditResult(
                tab_name="Home",
                url="http://amizone/home",
                status="UNCHANGED",
                content_hash="h1",
            )
        ]
        with patch("urllib.request.urlopen") as mock_urlopen:
            mock_resp = MagicMock()
            mock_resp.status = 204
            mock_urlopen.return_value.__enter__.return_value = mock_resp
            assert notifier.send_discord_report(results_clear) is True
            req = mock_urlopen.call_args[0][0]
            body = json.loads(req.data.decode("utf-8"))
            assert "content" not in body or body.get("content") is None

        # 2. On ATTENTION REQUIRED / Urgent run, Mode B change alert sends @everyone
        results_urgent = [
            TabAuditResult(
                tab_name="Home",
                url="http://amizone/home",
                status="CHANGED",
                content_hash="h2",
                is_urgent=True,
                attention_items=["Low attendance alert"],
                new_lines=["Low attendance alert"],
            )
        ]
        with patch("urllib.request.urlopen") as mock_urlopen:
            mock_resp = MagicMock()
            mock_resp.status = 204
            mock_urlopen.return_value.__enter__.return_value = mock_resp
            assert notifier.send_discord_report(results_urgent) is True
            # Verified: First call posts dashboard, second call dispatches Mode B change alert with @everyone
            assert mock_urlopen.call_count == 2
            alert_req = mock_urlopen.call_args_list[1][0][0]
            body = json.loads(alert_req.data.decode("utf-8"))
            assert "@everyone" in body.get("content", "")

    def test_telegram_report_formatting(self):
        from analyzer import CourseRecord, ExamRecord
        notifier = Notifier(
            dry_run=False,
            no_notes=True,
            telegram_bot_token="test_token",
            telegram_chat_id="123456",
            course_aliases={"CSIT247": "Java", "MATH201": "Discrete"},
        )
        results = [
            TabAuditResult(
                tab_name="Courses",
                url="http://amizone/courses",
                status="UNCHANGED",
                content_hash="c1",
                courses=[
                    CourseRecord(code="CSIT247", name="Python Programming", attended=28, total=30, percentage=93.3),
                    CourseRecord(code="MATH201", name="Discrete Mathematics", attended=18, total=25, percentage=72.0),
                ],
            ),
            TabAuditResult(
                tab_name="Exam Schedule",
                url="http://amizone/exams",
                status="UNCHANGED",
                content_hash="e1",
                exams=[
                    ExamRecord(code="CSIT247", title="Python Programming", date="01/12/2026", time="10:00 AM", mode="Offline", days_until=8, status="Upcoming"),
                ],
            ),
        ]
        text = notifier.format_telegram_report(results)
        assert "AMIZONE DASHBOARD" in text
        assert "Java" in text
        assert "Discrete" in text
        assert "72.0%" in text
        assert "ATTENTION REQUIRED" in text
        assert "UPCOMING EXAMS" in text
        assert "ATTENDANCE" in text
        assert "<blockquote expandable>" in text

    def test_telegram_send_report_mock(self):
        import json
        from unittest.mock import patch, MagicMock
        notifier = Notifier(
            dry_run=False,
            no_notes=True,
            telegram_bot_token="fake_bot_token",
            telegram_chat_id="987654321",
        )
        results = [
            TabAuditResult(
                tab_name="Home",
                url="http://amizone/home",
                status="UNCHANGED",
                content_hash="h1",
            )
        ]
        with patch("urllib.request.urlopen") as mock_urlopen:
            mock_resp = MagicMock()
            mock_resp.status = 200
            mock_urlopen.return_value.__enter__.return_value = mock_resp

            success = notifier.send_telegram_report(results)
            assert success is True

            req = mock_urlopen.call_args[0][0]
            assert "https://api.telegram.org/botfake_bot_token/sendMessage" in req.full_url
            body = json.loads(req.data.decode("utf-8"))
            assert body.get("chat_id") == "987654321"
            assert body.get("parse_mode") == "HTML"
            assert body.get("disable_web_page_preview") is True
            assert body.get("disable_notification") is True  # Silent on all clear
            assert "AMIZONE DASHBOARD" in body.get("text")

    def test_telegram_status_alerts_mock(self):
        import json
        from unittest.mock import patch, MagicMock
        notifier = Notifier(
            dry_run=False,
            no_notes=True,
            telegram_bot_token="fake_bot_token",
            telegram_chat_id="987654321",
        )
        with patch("urllib.request.urlopen") as mock_urlopen:
            mock_resp = MagicMock()
            mock_resp.status = 200
            mock_urlopen.return_value.__enter__.return_value = mock_resp

            # Down alert
            res_down = notifier.send_telegram_status_alert(
                is_online=False,
                status_code=502,
                status_message="Bad Gateway",
                latency_ms=120.0,
                next_retry_str="07:00 PM",
            )
            assert res_down is True
            req = mock_urlopen.call_args[0][0]
            body = json.loads(req.data.decode("utf-8"))
            assert "⚠️ <b>Amizone Server Down" in body.get("text")
            assert "07:00 PM" in body.get("text")

            # Online recovered alert
            res_up = notifier.send_telegram_status_alert(
                is_online=True,
                status_code=200,
                status_message="ONLINE",
                latency_ms=45.0,
            )
            assert res_up is True


class TestHealthCheck:
    """Verifies pre-flight health probe and error handling."""

    def test_portal_health_check_mock(self):
        from crawler import check_portal_health
        from unittest.mock import MagicMock

        # Mock successful response
        mock_resp = MagicMock()
        mock_resp.status = 200
        mock_resp.__enter__.return_value = mock_resp
        mock_resp.__exit__.return_value = None

        with patch("urllib.request.urlopen", return_value=mock_resp):
            is_online, code, msg, latency = check_portal_health("http://fake.amizone")
            assert is_online is True
            assert code == 200
            assert msg == "ONLINE"

        # Mock 502 server down
        import urllib.error
        http_err = urllib.error.HTTPError("http://fake.amizone", 502, "Bad Gateway", {}, None)
        with patch("urllib.request.urlopen", side_effect=http_err):
            is_online, code, msg, latency = check_portal_health("http://fake.amizone")
            assert is_online is False
            assert code == 502
            assert "SERVER_DOWN" in msg


class TestCredentialsAndCLI:
    """Verifies Keychain credential handling and CLI arguments."""

    def test_save_and_get_credentials_mock(self):
        import setup_credentials

        store = {}

        def mock_set_password(service, key, value):
            store[(service, key)] = value

        def mock_get_password(service, key):
            return store.get((service, key))

        with patch("keyring.set_password", side_effect=mock_set_password), \
             patch("keyring.get_password", side_effect=mock_get_password):

            assert setup_credentials.save_credentials("A2305221001", "SecretPass123!") is True
            user, pwd = setup_credentials.get_credentials()
            assert user == "A2305221001"
            assert pwd == "SecretPass123!"

    def test_empty_credentials_rejected(self):
        import setup_credentials
        assert setup_credentials.save_credentials("", "") is False
        assert setup_credentials.save_credentials("user", "") is False

    def test_cli_help_flag(self):
        import subprocess
        import sys
        main_py = Path(__file__).resolve().parent.parent / "main.py"
        res = subprocess.run(
            [sys.executable, str(main_py), "--help"],
            capture_output=True,
            text=True,
        )
        assert res.returncode == 0
        assert "--headed" in res.stdout
        assert "--dry-run" in res.stdout
        assert "--debug-selectors" in res.stdout

    def test_examination_results_do_not_leak_into_schedule(self):
        from analyzer import ContentAnalyzer
        # Sample text mimicking Examination Result table with CP / ECU / PublishDate
        result_tab_text = """
        Sno
        Course Code
        Course Title
        Max Total
        ACU
        Grade
        GP
        CP
        ECU
        PublishDate
        1
        AIML201
        Introduction to AI and Machine Learning
        100
        4
        A+
        10
        40
        4
        18/06/2026
        """
        analyzer = ContentAnalyzer()
        # Tab name is Examination Result -> should NOT populate exams
        audit_res = analyzer.analyze_tab(
            tab_name="Examination Result",
            url="https://s.amizone.net/Examination/Examination",
            html_content=f"<html><body>{result_tab_text}</body></html>",
            previous_record=None,
        )
        assert len(audit_res.exams) == 0

        # Even directly invoking parse_exam_schedule should ignore credit point row (40, 4)
        exams = ContentAnalyzer.parse_exam_schedule(result_tab_text)
        assert len(exams) == 0

        # But real exam schedule with course code must parse
        schedule_text = """
        Course Code
        Course Title
        Exam Date
        Exam Time
        MATH125
        Computational Mathematics
        25/11/2026
        14:00
        Exam Mode : Regular
        """
        real_exams = ContentAnalyzer.parse_exam_schedule(schedule_text)
        assert len(real_exams) == 1
        assert real_exams[0].code == "MATH125"
        assert real_exams[0].title == "Computational Mathematics"


class TestV3DashboardFeatures:
    """Tests v3 specific features: aliases, buffer calculation, and in-place message editing."""

    def test_course_alias_resolution(self):
        notifier = Notifier(course_aliases={"CSIT247": "Java", "CSIT248": "WebTech"})
        assert notifier.get_course_alias("CSIT247") == "Java"
        assert notifier.get_course_alias("csit248") == "WebTech"
        # Fallback to code if not configured
        assert notifier.get_course_alias("UNKNOWN101") == "UNKNOWN101"

    def test_safe_skips_formula(self):
        # 59/64 is 92.2% -> safe skips relative to 78% buffer
        # (59 - 0.78 * 64) / 0.78 = (59 - 49.92) / 0.78 = 9.08 / 0.78 = 11.64 -> 11 safe skips
        assert Notifier.compute_safe_skips(59, 64, short=True) == "+11"
        assert "+11 safe (≥78%)" in Notifier.compute_safe_skips(59, 64, short=False)
        # Verify 75% calculation when target_pct=75.0
        assert Notifier.compute_safe_skips(59, 64, short=True, target_pct=75.0) == "+14"

        # 18/25 is 72.0% -> deficit recovery to 78%
        # (0.78 * 25 - 18) / 0.22 = (19.5 - 18) / 0.22 = 1.5 / 0.22 = 6.81 -> 7 classes needed
        assert Notifier.compute_safe_skips(18, 25, short=True) == "!7"
        assert "need 7" in Notifier.compute_safe_skips(18, 25, short=False)
        assert Notifier.compute_safe_skips(18, 25, short=True, target_pct=75.0) == "!3"

        # 0/0 non-classroom course -> exempt
        assert Notifier.compute_safe_skips(0, 0, short=True) == "--"
        assert "Exempt" in Notifier.compute_safe_skips(0, 0, short=False)

    def test_telegram_in_place_edit(self, temp_db: Database):
        import json
        from unittest.mock import patch, MagicMock

        temp_db.set_state("telegram_dashboard_msg_id", "54321")
        notifier = Notifier(
            dry_run=False,
            no_notes=True,
            telegram_bot_token="test_token",
            telegram_chat_id="123456",
            database=temp_db,
            edit_in_place=True,
        )

        results = [
            TabAuditResult(
                tab_name="Home",
                url="http://amizone/home",
                status="UNCHANGED",
                content_hash="h1",
            )
        ]

        with patch("urllib.request.urlopen") as mock_urlopen:
            mock_resp = MagicMock()
            mock_resp.status = 200
            mock_urlopen.return_value.__enter__.return_value = mock_resp

            assert notifier.send_telegram_report(results) is True
            req = mock_urlopen.call_args[0][0]
            # Should call editMessageText with the stored message ID
            assert "editMessageText" in req.full_url
            body = json.loads(req.data.decode("utf-8"))
            assert body.get("message_id") == 54321
            assert body.get("chat_id") == "123456"

    def test_discord_in_place_edit(self, temp_db: Database):
        import json
        from unittest.mock import patch, MagicMock

        temp_db.set_state("discord_dashboard_msg_id", "998877")
        notifier = Notifier(
            dry_run=False,
            no_notes=True,
            discord_webhook="https://discord.com/api/webhooks/123/token",
            database=temp_db,
            edit_in_place=True,
        )

        results = [
            TabAuditResult(
                tab_name="Home",
                url="http://amizone/home",
                status="UNCHANGED",
                content_hash="h1",
            )
        ]

        with patch("urllib.request.urlopen") as mock_urlopen:
            mock_resp = MagicMock()
            mock_resp.status = 200
            mock_urlopen.return_value.__enter__.return_value = mock_resp

            assert notifier.send_discord_report(results) is True
            req = mock_urlopen.call_args[0][0]
            # Should call PATCH on the specific message URL
            assert "https://discord.com/api/webhooks/123/token/messages/998877" == req.full_url
            assert req.get_method() == "PATCH"


class TestUpgradedCopilotFeatures:
    """Tests the 5 advanced copilot upgrades: grade targets, seating parser, pending classes, network debounce, and bot."""

    def test_grade_target_calculation(self):
        from analyzer import CourseRecord

        # Case 1: Standard 50/50 course (Computational Math)
        c_math = CourseRecord(code="MATH125", name="Math", internal_marks=44.0, internal_max=50.0)
        targets = c_math.calculate_targets()
        assert targets["A+"] == 46.0  # 90 - 44 = 46 out of 50
        assert targets["A"] == 36.0   # 80 - 44 = 36 out of 50
        assert targets["B+"] == 26.0  # 70 - 44 = 26 out of 50

        # Case 2: Standard 40/60 course (Java)
        c_java = CourseRecord(code="CSIT247", name="Java", internal_marks=31.6, internal_max=40.0)
        t_java = c_java.calculate_targets()
        assert t_java["A+"] == 58.4   # 90 - 31.6 = 58.4 out of 60
        assert t_java["A"] == 48.4    # 80 - 31.6 = 48.4 out of 60
        assert t_java["B+"] == 38.4   # 70 - 31.6 = 38.4 out of 60

        # Case 3: Already reached threshold
        c_high = CourseRecord(code="HIGH101", name="High", internal_marks=91.0, internal_max=95.0)
        t_high = c_high.calculate_targets()
        assert t_high["A+"] == 0.0

        # Case 4: Mathematically unreachable
        c_low = CourseRecord(code="LOW101", name="Low", internal_marks=10.0, internal_max=40.0)
        t_low = c_low.calculate_targets()
        assert t_low["A+"] is None  # Needs 80 on a 60-mark paper -> impossible

    def test_seating_plan_parsing(self):
        sample_circular = """
        Office of the Controller of Examinations
        Subject: Seating Plan & Room Allocation for End Term Examinations Nov 2026
        Enrollment Number: A1049525002
        Course Code: MATH125
        Room: Room 304 Block: Block E2 Seat: Seat 12
        """
        seating_map = ContentAnalyzer.parse_seating_info(sample_circular, student_id="A1049525002")
        assert "MATH125" in seating_map
        info = seating_map["MATH125"]
        assert "Block E2" in info
        assert "Room 304" in info
        assert "Seat 12" in info

    def test_pending_classes_detection(self):
        from analyzer import CourseRecord
        notifier = Notifier(course_aliases={"CSIT247": "Java", "MATH125": "CompMath"})

        # Java class took place today, but total == prev_total (faculty hasn't uploaded)
        c_java = CourseRecord(code="CSIT247", name="Java", attended=59, total=64, prev_total=64)
        # CompMath class took place today, and total > prev_total (faculty uploaded)
        c_math = CourseRecord(code="MATH125", name="CompMath", attended=56, total=61, prev_total=60)

        schedule = {
            "today": {
                "date": "Monday, 23 Nov 2026",
                "classes": ["CSIT247 OOP Using Java (10:00 - 11:00)", "MATH125 Comp Math (11:00 - 12:00)"],
            }
        }

        pending = notifier.extract_pending_classes(schedule, [c_java, c_math])
        assert "Java" in pending
        assert "CompMath" not in pending

    def test_sleep_wake_network_debounce(self):
        from main import wait_for_network_debounce

        attempts = 0
        def mock_gethostbyname(host):
            nonlocal attempts
            attempts += 1
            if attempts < 2:
                raise OSError("Wi-Fi reconnecting...")
            return "104.18.25.10"

        with patch("socket.gethostbyname", side_effect=mock_gethostbyname), \
             patch("time.sleep", return_value=None):
            ok = wait_for_network_debounce(max_wait_seconds=6)
            assert ok is True
            assert attempts >= 2

    def test_telegram_bot_assistant_simulation(self, temp_db: Database, tmp_path: Path):
        import yaml
        from telegram_bot import AmizoneTelegramAssistant

        # Populate test courses into SQLite DB
        temp_db.upsert_course(
            course_code="CSIT247",
            course_name="OOP Using Java",
            attended=59,
            total=64,
            percentage=92.19,
            internal_marks=31.63,
            internal_max=40.0,
        )

        test_cfg = {
            "storage": {"db_path": str(temp_db.db_path)},
            "notifications": {
                "telegram": {
                    "bot_token": "fake_token",
                    "chat_id": "9180329196",
                }
            },
            "course_aliases": {"CSIT247": "Java"},
        }
        cfg_file = tmp_path / "test_cfg.yaml"
        with open(cfg_file, "w", encoding="utf-8") as f:
            yaml.dump(test_cfg, f)

        bot = AmizoneTelegramAssistant(config_path=str(cfg_file))
        assert bot.authorized_chat_id == "9180329196"

        messages_sent = []
        def mock_send(text, parse_mode="HTML", reply_to_message_id=None, reply_markup=None):
            messages_sent.append(text)
            return True

        bot.send_message = mock_send

        # Test 1: /status
        bot.handle_status(msg_id=101)
        assert len(messages_sent) == 1
        assert "Java" in messages_sent[0]
        assert "92.2%" in messages_sent[0]

        # Test 2: /predict Java 2
        messages_sent.clear()
        bot.handle_predict(["Java", "2"], msg_id=102)
        assert len(messages_sent) == 1
        assert "ATTENDANCE SIMULATION: Java" in messages_sent[0]
        assert "89.4%" in messages_sent[0]  # 59 / 66

        # Test 3: /targets
        messages_sent.clear()
        bot.handle_targets(msg_id=103)
        assert len(messages_sent) == 1
        assert "EXTERNAL EXAM TARGETS" in messages_sent[0]
        assert "Java" in messages_sent[0]

        # Test 4: /schedule with saved schedule state
        import json
        temp_db.set_state("latest_schedule", json.dumps({
            "today": {"date": "Monday, 24 Nov 2026", "classes": ["CSIT247 Object Oriented Programming (Room 302)"]},
            "tomorrow": {"date": "Tuesday, 25 Nov 2026", "classes": ["CSIT248 Advanced Web Tech (Room 204)"]}
        }))
        messages_sent.clear()
        bot.handle_schedule(msg_id=104)
        assert len(messages_sent) == 1
        assert "AMIZONE SCHEDULE" in messages_sent[0]

        # Test 5: /fees
        temp_db.upsert_tab(
            tab_name="Fee Details",
            url="https://s.amizone.net/fee",
            content_hash="fee_hash_1",
            clean_text="ARYAVIR SINGH CHAUHAN (BCA + MCA (Dual) 2025-2030)\nSelect Semester\nAcademic Fee\nAll Dues Paid",
        )
        messages_sent.clear()
        bot.handle_fees(msg_id=105)
        assert len(messages_sent) == 1
        assert "AMIZONE FEE STATUS" in messages_sent[0]
        assert "All Dues Cleared" in messages_sent[0]

        # Test 6: /exam
        from datetime import datetime, timedelta
        future_date = (datetime.now() + timedelta(days=2)).strftime("%d/%m/%Y")
        temp_db.upsert_tab(
            tab_name="Exam Schedule",
            url="https://s.amizone.net/exam",
            content_hash="exam_hash_1",
            clean_text=f"CSIT247\nOOP Using Java\n{future_date}\n14:00\nExam Mode : Regular\nLocation :- Block - I2 , Fourth Floor , Room No -405",
        )
        messages_sent.clear()
        bot.handle_exam(msg_id=106)
        assert len(messages_sent) == 1
        assert "EXAM SCHEDULE & VENUE" in messages_sent[0]
        assert "Block I2" in messages_sent[0]
        assert "Room 405" in messages_sent[0]

        # Test 7: /sync (Instant Sync Memory with Zero Mac Interference)
        messages_sent.clear()
        bot.handle_sync(msg_id=107)
        assert len(messages_sent) == 1
        assert "AMIZONE SYNC MEMORY" in messages_sent[0]
        assert "Zero Mac interference" in messages_sent[0]
        assert "Java" in messages_sent[0]

    def test_discord_change_alert_silenced_on_zero_deltas(self):
        """Verify that send_discord_change_alert returns False immediately when deltas list is empty."""
        notifier = Notifier(discord_webhook="https://discord.com/api/webhooks/mock/test")
        result = notifier.send_discord_change_alert([])
        assert result is False

    def test_snapshot_merge_on_home_only_scan(self, tmp_path):
        """Verify write_sync_snapshot preserves exams, fees, and internal marks on partial/home-only scan."""
        import json
        from analyzer import CourseRecord, TabAuditResult

        snapshot_file = tmp_path / "sync_snapshot.json"
        # Pre-seed existing snapshot
        existing_data = {
            "timestamp": "2026-11-24T12:00:00Z",
            "courses": [
                {
                    "course_code": "CSIT247",
                    "course_name": "Java",
                    "attended": 30,
                    "total": 35,
                    "percentage": 85.71,
                    "internal_marks": 31.6,
                    "internal_max": 40.0,
                }
            ],
            "exams": [
                {
                    "code": "CSIT247",
                    "title": "Java",
                    "date": "25/11/2026",
                    "time": "14:00",
                    "seating": "Room 405",
                    "status": "Scheduled",
                    "days_until": 1,
                    "mode": "Regular",
                }
            ],
            "next_exam": {"code": "CSIT247", "title": "Java", "days_until": 1},
            "fees": {"status": "No Fee Due ✅", "balance": "₹0.00"},
        }
        with open(snapshot_file, "w", encoding="utf-8") as f:
            json.dump(existing_data, f)

        notifier = Notifier(dashboard_path=str(tmp_path / "dashboard.html"))
        # Home scan updates attendance for CSIT247 to 31/36, but has no exams or internals
        fresh_course = CourseRecord(code="CSIT247", name="Java", attended=31, total=36, percentage=86.11)
        res = TabAuditResult(
            tab_name="Home / Dashboard",
            url="https://s.amizone.net/Home/_Home",
            status="CHANGED",
            content_hash="h1",
            courses=[fresh_course],
            exams=[],
        )
        notifier.write_sync_snapshot([res])

        with open(snapshot_file, "r", encoding="utf-8") as f:
            updated = json.load(f)

        # Verified fresh attendance
        assert updated["courses"][0]["attended"] == 31
        assert updated["courses"][0]["total"] == 36
        # Verified preserved internal marks
        assert updated["courses"][0]["internal_marks"] == 31.6
        assert updated["courses"][0]["internal_max"] == 40.0
        # Verified preserved exams
        assert len(updated["exams"]) == 1
        assert updated["exams"][0]["code"] == "CSIT247"
        assert updated["next_exam"]["code"] == "CSIT247"

    def test_home_summary_tier_table_does_not_trigger_course_0_alert(self, analyzer: ContentAnalyzer):
        """Verify that Amizone Home dashboard tier summary ('75% to 85%', '0') is not parsed as low attendance."""
        summary_html = """
        <div class="portlet-body">
            <table class="table">
                <tr><td>Above 85%</td><td>5</td></tr>
                <tr><td>75% to 85%</td><td>0</td></tr>
                <tr><td>Below 75%</td><td>0</td></tr>
            </table>
        </div>
        """
        alerts = analyzer.evaluate_attendance(summary_html, "Above 85% 5 75% to 85% 0 Below 75% 0")
        assert len(alerts) == 0

    def test_send_telegram_change_alert_empty_deltas_returns_false(self):
        """Verify that send_telegram_change_alert returns False immediately when deltas list is empty."""
        notifier = Notifier(telegram_bot_token="fake_token", telegram_chat_id="fake_chat")
        assert notifier.send_telegram_change_alert([]) is False

    def test_process_lock_mutual_exclusion(self, tmp_path: Path):
        """Verify that ProcessLock provides mutual exclusion against concurrent crawls."""
        from main import ProcessLock
        lock_file = tmp_path / ".test_crawl.lock"
        with ProcessLock(lock_file, max_wait=0.2) as lock1:
            assert lock1 is True
            # Attempt to acquire same lock concurrently
            with ProcessLock(lock_file, max_wait=0.1) as lock2:
                assert lock2 is False

    def test_html_to_discord_markdown_converts_tags(self):
        """Verify that HTML tags are converted to Discord markdown and never leak raw <b> into Discord."""
        raw_delta = "• <b>Home / Dashboard:</b> November 25, 2026"
        converted = Notifier.html_to_discord_markdown(raw_delta)
        assert "<b>" not in converted
        assert "</b>" not in converted
        assert converted == "• **Home / Dashboard:** November 25, 2026"

        code_delta = "• <b><code>CSIT248</code></b>: Attendance updated 59/64"
        converted_code = Notifier.html_to_discord_markdown(code_delta)
        assert converted_code == "• **`CSIT248`**: Attendance updated 59/64"

    def test_date_rollover_and_empty_placeholders_are_ignored(self):
        """Verify that midnight calendar dates, day names, and empty happening messages are filtered out."""
        noise = [
            "November 25, 2026",
            "No events to display",
            "No Happening exists for you.",
            "Tuesday",
            "Wednesday",
            "12:00 AM",
            "0",
        ]
        for line in noise:
            assert ContentAnalyzer.is_ignorable_diff_line(line) is True

        real_notices = [
            "Urgent Notice: Campus Hackathon registrations extended till Dec 5th.",
            "Admit Cards for End Term Examination have been published.",
        ]
        for line in real_notices:
            assert ContentAnalyzer.is_ignorable_diff_line(line) is False

    def test_midnight_date_rollover_does_not_trigger_changed_status(self, analyzer: ContentAnalyzer):
        """Verify that when only date and empty event text changes at midnight, tab status remains UNCHANGED."""
        old_html = "<div>Amizone Dashboard</div><p>November 24, 2026</p><p>Tuesday</p><p>No events to display</p>"
        new_html = "<div>Amizone Dashboard</div><p>November 25, 2026</p><p>Wednesday</p><p>No Happening exists for you.</p>"

        old_clean = analyzer.extract_clean_text(old_html)
        prev_record = {"content_hash": analyzer.compute_hash(old_clean), "clean_text": old_clean}

        res = analyzer.analyze_tab(
            tab_name="Home / Dashboard",
            url="https://s.amizone.net/Home",
            html_content=new_html,
            previous_record=prev_record,
        )
        assert res.status == "UNCHANGED"
        assert len(res.new_lines) == 0

    def test_scheduled_audit_defers_when_lid_closed(self, monkeypatch):
        """Verify that --scheduled runs exit cleanly without launching browser during closed-lid DarkWake."""
        import main
        called = False

        def fail_if_called(*args, **kwargs):
            nonlocal called
            called = True
            return 1

        monkeypatch.setattr(main, "is_mac_lid_closed", lambda: True)
        monkeypatch.setattr(main, "_run_audit_internal", fail_if_called)

        exit_code = main.run_audit(scheduled=True)
        assert exit_code == 0
        assert called is False

    def test_catchup_scan_detects_missed_slot_and_ignores_recent_sync(self, tmp_path: Path):
        """Verify lid-open catch-up detects missed 6 AM scan and skips when recently synced or in grace window."""
        import json
        from datetime import datetime
        from cloud_bridge import should_run_catchup_scan

        snap = tmp_path / "sync_snapshot.json"
        # Last synced at 00:15 AM local time
        snap.write_text(json.dumps({"timestamp": datetime(2026, 11, 25, 0, 15, 0).isoformat()}), encoding="utf-8")

        # Within 60s grace window at 06:00:30 -> let launchd run directly
        assert should_run_catchup_scan(snap, now=datetime(2026, 11, 25, 6, 0, 30)) is False

        # Lid opened at 09:56 AM after sleeping through 06:00 AM -> must catch up!
        assert should_run_catchup_scan(snap, now=datetime(2026, 11, 25, 9, 56, 0)) is True

        # After catch-up completed at 09:57 AM -> should NOT run again until past 12:00 PM
        snap.write_text(json.dumps({"timestamp": datetime(2026, 11, 25, 9, 57, 0).isoformat()}), encoding="utf-8")
        assert should_run_catchup_scan(snap, now=datetime(2026, 11, 25, 10, 5, 0)) is False

    def test_cloud_bot_queues_scan_even_when_mac_sleeping(self, tmp_path: Path, monkeypatch):
        """Verify /quick and /now persist pending_scan even when MacBook is asleep (offline)."""
        import asyncio
        import sys
        import types

        if "fastapi" not in sys.modules:
            fake_fastapi = types.ModuleType("fastapi")
            fake_fastapi.__path__ = []
            class _FakeApp:
                def __init__(self, *a, **k): pass
                def post(self, *a, **k): return lambda fn: fn
                def get(self, *a, **k): return lambda fn: fn
                def on_event(self, *a, **k): return lambda fn: fn
            fake_fastapi.FastAPI = _FakeApp
            fake_fastapi.Header = lambda *a, **k: None
            fake_fastapi.HTTPException = Exception
            fake_fastapi.Request = object

            fake_responses = types.ModuleType("fastapi.responses")
            fake_responses.HTMLResponse = lambda content="", **k: content
            fake_responses.JSONResponse = lambda content=None, **k: content
            fake_responses.PlainTextResponse = lambda content="", **k: content
            fake_responses.Response = lambda content=b"", **k: type("Resp", (), {"body": content, "media_type": k.get("media_type"), "headers": k.get("headers", {})})()
            monkeypatch.setitem(sys.modules, "fastapi", fake_fastapi)
            monkeypatch.setitem(sys.modules, "fastapi.responses", fake_responses)

        import cloud_bot

        monkeypatch.setattr(cloud_bot, "PENDING_STATE_PATH", tmp_path / "pending.json")
        monkeypatch.setattr(cloud_bot, "WATCHDOG_STATE_PATH", tmp_path / "watchdog.json")
        monkeypatch.setattr(cloud_bot, "SNAPSHOT_PATH", tmp_path / "snap.json")
        monkeypatch.setattr(cloud_bot, "send_telegram", lambda *a, **k: True)
        monkeypatch.setattr(cloud_bot, "handle_sync", lambda *a, **k: None)

        cloud_bot.MAC_STATE["last_heartbeat"] = 0.0
        cloud_bot.MAC_STATE["pending_scan"] = None
        assert cloud_bot.is_mac_online() is False

        cloud_bot.handle_quick(msg_id=1)
        assert cloud_bot.MAC_STATE["pending_scan"] == "quick"

        # Simulate closed-lid DarkWake heartbeat -> must NOT dispatch queued scan yet
        class DummyReq:
            async def json(self):
                return {"lid_closed": True}

        resp_darkwake = asyncio.run(cloud_bot.mac_heartbeat(DummyReq(), x_sync_secret=cloud_bot.SYNC_SECRET))
        assert resp_darkwake["command"] == "idle"
        assert cloud_bot.MAC_STATE["pending_scan"] == "quick"

        # Simulate lid open heartbeat -> dispatches queued scan immediately
        class OpenReq:
            async def json(self):
                return {"lid_closed": False}

        resp_open = asyncio.run(cloud_bot.mac_heartbeat(OpenReq(), x_sync_secret=cloud_bot.SYNC_SECRET))
        assert resp_open["command"] == "crawl_quick"
        assert cloud_bot.MAC_STATE["pending_scan"] is None

    def test_same_day_finished_exam_rolls_over_to_completed(self):
        """Verify that a 14:00 exam is marked Completed by 18:00 and promotes the next upcoming exam."""
        from datetime import datetime
        sample_text = (
            "MATH125\nComputational Mathematics\n25/11/2026\n14:00\n"
            "CSIT247\nObject Oriented Programming Using Java Language\n02/12/2026\n14:00\n"
        )
        # Before exam at 11:00 AM -> MATH125 is TODAY & is_next
        before_exams = ContentAnalyzer.parse_exam_schedule(sample_text, now=datetime(2026, 11, 25, 11, 0))
        assert before_exams[0].code == "MATH125"
        assert before_exams[0].days_until == 0
        assert before_exams[0].is_next is True

        # After exam at 18:03 PM (4h after 14:00 start) -> MATH125 is Completed & CSIT247 is next
        after_exams = ContentAnalyzer.parse_exam_schedule(sample_text, now=datetime(2026, 11, 25, 18, 3))
        math_rec = next(e for e in after_exams if e.code == "MATH125")
        java_rec = next(e for e in after_exams if e.code == "CSIT247")
        assert math_rec.status == "✅ Completed"
        assert math_rec.days_until < 0
        assert math_rec.is_next is False
        assert java_rec.is_next is True

    def test_android_widget_api_builds_rings_period_and_trigger(self, tmp_path: Path, monkeypatch):
        """Verify /api/widget JSON payload, period priority, clear empty hero, and /api/widget/trigger auth."""
        import asyncio
        import json
        import sys
        import types
        from datetime import datetime

        if "fastapi" not in sys.modules:
            fake_fastapi = types.ModuleType("fastapi")
            fake_fastapi.__path__ = []
            class _FakeApp:
                def __init__(self, *a, **k): pass
                def post(self, *a, **k): return lambda fn: fn
                def get(self, *a, **k): return lambda fn: fn
                def on_event(self, *a, **k): return lambda fn: fn
            fake_fastapi.FastAPI = _FakeApp
            fake_fastapi.Header = lambda *a, **k: None
            fake_fastapi.HTTPException = Exception
            fake_fastapi.Request = object

            fake_responses = types.ModuleType("fastapi.responses")
            fake_responses.HTMLResponse = lambda content="", **k: content
            fake_responses.JSONResponse = lambda content=None, **k: content
            fake_responses.PlainTextResponse = lambda content="", **k: content
            fake_responses.Response = lambda content=b"", **k: type("Resp", (), {"body": content, "media_type": k.get("media_type"), "headers": k.get("headers", {})})()
            monkeypatch.setitem(sys.modules, "fastapi", fake_fastapi)
            monkeypatch.setitem(sys.modules, "fastapi.responses", fake_responses)

        import cloud_bot

        snap = tmp_path / "snap.json"
        snap.write_text(json.dumps({
            "timestamp": "2026-11-26T04:00:00+00:00",
            "courses": [
                {"course_code": "CSIT247", "course_name": "Java", "attended": 56, "total": 60, "percentage": 93.33, "internal_marks": 31.5, "internal_max": 40.0},
                {"course_code": "ECON327", "course_name": "HealthEc", "attended": 0, "total": 0, "percentage": 0.0, "internal_marks": None, "internal_max": None},
            ],
            "schedule": {
                "today": {"date": "Thursday, 26 Nov 2026", "classes": ["10:15 AM - 11:10 AM | CSIT247 (Room 302)"]},
                "tomorrow": {"date": "Friday, 27 Nov 2026", "classes": []},
            },
            "exams": [],
            "fees": {"status": "No Fee Due ✅"},
            "course_aliases": {"CSIT247": "Java", "ECON327": "HealthEc"},
        }), encoding="utf-8")

        monkeypatch.setattr(cloud_bot, "SNAPSHOT_PATH", snap)
        monkeypatch.setattr(cloud_bot, "PENDING_STATE_PATH", tmp_path / "pending.json")

        # During class-day morning (09:50 AM) with no exams -> hero mode should be "period"
        payload = cloud_bot.build_widget_payload(now_ist=datetime(2026, 11, 26, 9, 50), secret_token="amizone_secret_2026")
        assert payload["ok"] is True
        assert payload["status"] == "ALL CLEAR"
        assert payload["hero"]["mode"] == "period"
        assert payload["next_period"]["room"] == "Room 302"
        assert len(payload["courses"]) == 1
        assert len(payload["exempt_courses"]) == 1
        assert payload["courses"][0]["safe_skips_label"] == "+11 safe"

        # After evening (18:00) -> all classes done & no exams -> hero mode "clear"
        clear_payload = cloud_bot.build_widget_payload(now_ist=datetime(2026, 11, 26, 18, 0), secret_token="amizone_secret_2026")
        assert clear_payload["hero"]["mode"] == "clear"

        # Trigger endpoint accepts valid secret and rejects invalid secret
        res = asyncio.run(cloud_bot.trigger_scan_from_widget(mode="quick", secret=cloud_bot.SYNC_SECRET))
        assert res["ok"] is True
        assert res["queued"] == "quick"
        assert cloud_bot.MAC_STATE["pending_scan"] == "quick"

        failed = False
        try:
            asyncio.run(cloud_bot.trigger_scan_from_widget(mode="quick", secret="wrong_secret"))
        except Exception:
            failed = True
        assert failed is True

    def test_parse_holidays_calendar_tab_formats(self):
        """Verify Calendar tab extracts current-month holidays across ISO/DD-MM-YYYY formats while filtering UI noise."""
        from datetime import datetime
        sample_cal = (
            "Home\nCalendar\nMy Calender\n"
            "Calendar Holiday: Guru Nanak Jayanti (2026-11-27)\n"
            "Calendar Event: Coding Club Meetup (2026-11-28)\n"
            "Calendar Holiday: Christmas Break (25/12/2026)\n"
            "Weekends/Holidays\n"
        )
        holidays = ContentAnalyzer.parse_holidays(
            sample_cal,
            is_calendar_tab=True,
            now=datetime(2026, 11, 25, 10, 0),
        )
        names = [h.name for h in holidays]
        assert any("Guru Nanak Jayanti" in n for n in names)
        assert not any("My Calender" in n for n in names)
        assert not any("Weekends/Holidays" in n for n in names)
        nov_hols = [h for h in holidays if h.is_current_month]
        assert len(nov_hols) == 1
        assert nov_hols[0].date_str == "27/11/2026"

    def test_widget_dynamic_thresholds_and_month_holidays(self, tmp_path: Path, monkeypatch):
        """Verify /api/widget reads thresholds & aliases dynamically and filters current-month holidays."""
        import json
        import sys
        import types
        from datetime import datetime

        if "fastapi" not in sys.modules:
            fake_fastapi = types.ModuleType("fastapi")
            fake_fastapi.__path__ = []
            class _FakeApp:
                def __init__(self, *a, **k): pass
                def post(self, *a, **k): return lambda fn: fn
                def get(self, *a, **k): return lambda fn: fn
                def on_event(self, *a, **k): return lambda fn: fn
            fake_fastapi.FastAPI = _FakeApp
            fake_fastapi.Header = lambda *a, **k: None
            fake_fastapi.HTTPException = Exception
            fake_fastapi.Request = object
            fake_responses = types.ModuleType("fastapi.responses")
            fake_responses.HTMLResponse = lambda content="", **k: content
            fake_responses.JSONResponse = lambda content=None, **k: content
            fake_responses.PlainTextResponse = lambda content="", **k: content
            fake_responses.Response = lambda content=b"", **k: type("Resp", (), {"body": content, "media_type": k.get("media_type"), "headers": k.get("headers", {})})()
            monkeypatch.setitem(sys.modules, "fastapi", fake_fastapi)
            monkeypatch.setitem(sys.modules, "fastapi.responses", fake_responses)

        import cloud_bot

        snap = tmp_path / "snap.json"
        snap.write_text(json.dumps({
            "timestamp": "2026-11-26T04:00:00+00:00",
            "thresholds": {"attendance": 80.0, "green": 90.0},
            "courses": [
                {"course_code": "CSIT247", "course_name": "Java", "attended": 42, "total": 50, "percentage": 84.0},
                {"course_code": "MATH125", "course_name": "CompMath", "attended": 46, "total": 50, "percentage": 92.0},
                {"course_code": "CSIT248", "course_name": "WebTech", "attended": 39, "total": 50, "percentage": 78.0},
            ],
            "holidays": [
                {"name": "Foundation Day Holiday", "date": "29/11/2026", "is_current_month": True},
                {"name": "Christmas Break", "date": "25/12/2026", "is_current_month": False},
            ],
            "schedule": {"today": {"date": "Thursday, 26 Nov 2026", "classes": []}, "tomorrow": {"date": "Friday, 27 Nov 2026", "classes": []}},
            "exams": [],
            "course_aliases": {"CSIT247": "JavaLab", "MATH125": "MathCore", "CSIT248": "Web"},
        }), encoding="utf-8")

        monkeypatch.setattr(cloud_bot, "SNAPSHOT_PATH", snap)
        payload = cloud_bot.build_widget_payload(now_ist=datetime(2026, 11, 26, 10, 0), secret_token="amizone_secret_2026")
        assert payload["thresholds"] == {"attendance": 80.0, "green": 90.0}
        assert payload["status"] == "ALERT"  # WebTech at 78% is < 80%
        by_code = {c["code"]: c for c in payload["courses"]}
        assert by_code["CSIT248"]["alias"] == "Web"
        assert by_code["CSIT248"]["color_hex"] == "#EF4444"  # < 80%
        assert by_code["CSIT247"]["color_hex"] == "#FBBF24"  # 84% is between 80 and 90 (yellow)
        assert by_code["MATH125"]["color_hex"] == "#32C738"  # >= 90%
        assert payload["holidays"]["month"] == "November 2026"
        assert len(payload["holidays"]["items"]) == 1
        assert payload["holidays"]["items"][0]["name"] == "Foundation Day Holiday"

    def test_cloud_bot_health_ping_watchdog_and_nudges(self, tmp_path: Path, monkeypatch):
        """Verify external ping tracking, >24h stale bridge alert, 90m exam nudge, and <threshold drop alert."""
        import asyncio
        import json
        import sys
        import types
        from datetime import datetime

        if "fastapi" not in sys.modules:
            fake_fastapi = types.ModuleType("fastapi")
            fake_fastapi.__path__ = []
            class _FakeApp:
                def __init__(self, *a, **k): pass
                def post(self, *a, **k): return lambda fn: fn
                def get(self, *a, **k): return lambda fn: fn
                def on_event(self, *a, **k): return lambda fn: fn
            fake_fastapi.FastAPI = _FakeApp
            fake_fastapi.Header = lambda *a, **k: None
            fake_fastapi.HTTPException = Exception
            fake_fastapi.Request = object
            fake_responses = types.ModuleType("fastapi.responses")
            fake_responses.HTMLResponse = lambda content="", **k: content
            fake_responses.JSONResponse = lambda content=None, **k: content
            fake_responses.PlainTextResponse = lambda content="", **k: content
            fake_responses.Response = lambda content=b"", **k: type("Resp", (), {"body": content, "media_type": k.get("media_type"), "headers": k.get("headers", {})})()
            monkeypatch.setitem(sys.modules, "fastapi", fake_fastapi)
            monkeypatch.setitem(sys.modules, "fastapi.responses", fake_responses)

        import cloud_bot

        snap = tmp_path / "snap.json"
        snap.write_text(json.dumps({
            "timestamp": "2026-11-26T04:00:00+00:00",
            "thresholds": {"attendance": 78.0, "green": 85.0},
            "courses": [
                {"course_code": "CSIT247", "course_name": "Java", "attended": 40, "total": 50, "percentage": 80.0},
            ],
            "exams": [
                {"code": "CSIT247", "title": "Java", "date": "26/11/2026", "time": "14:00", "days_until": 0, "seating": "Room No - 405"},
            ],
            "course_aliases": {"CSIT247": "Java"},
        }), encoding="utf-8")

        monkeypatch.setattr(cloud_bot, "SNAPSHOT_PATH", snap)
        monkeypatch.setattr(cloud_bot, "WATCHDOG_STATE_PATH", tmp_path / "watchdog.json")
        monkeypatch.setattr(cloud_bot, "TELEGRAM_BOT_TOKEN", "fake_token")
        sent_msgs = []
        monkeypatch.setattr(cloud_bot, "send_telegram", lambda txt, **k: sent_msgs.append(txt) or True)

        # Reset health & watchdog state
        cloud_bot.HEALTH_STATE.update({"last_external_ping": 0.0, "last_ping_ua": "", "external_ping_count": 0})
        cloud_bot.WATCHDOG_STATE.update({"last_mac_seen": 1000.0, "last_saved_at": 0.0, "bridge_stale_alert_sent": False, "sent_exam_nudges": []})
        cloud_bot.MAC_STATE["last_heartbeat"] = 1000.0

        class ExtReq:
            headers = {"user-agent": "cron-job.org/1.0"}
        class BridgeReq:
            headers = {"user-agent": "AmizoneMacBridge/1.0"}

        cloud_bot.health(BridgeReq())
        assert cloud_bot.HEALTH_STATE["external_ping_count"] == 0
        h_resp = cloud_bot.health(ExtReq())
        assert h_resp["external_ping_count"] == 1
        assert h_resp["last_ping_source"] == "cron-job.org/1.0"

        # 1. Watchdog fires stale alert (>24h) + 90m exam nudge (at 13:00 for 14:00 exam), deduplicated on second call
        res1 = cloud_bot.check_watchdog_and_nudges(now_ist=datetime(2026, 11, 26, 13, 0), now_ts=1000.0 + 90000.0)
        assert res1["stale_alert"] is True
        assert res1["exam_nudges"] == ["CSIT247|26/11/2026"]
        assert len(sent_msgs) == 2

        res2 = cloud_bot.check_watchdog_and_nudges(now_ist=datetime(2026, 11, 26, 13, 15), now_ts=1000.0 + 91000.0)
        assert res2["stale_alert"] is False
        assert res2["exam_nudges"] == []

        # 2. Course crossing below 78% via /sync-snapshot triggers attendance drop alert
        class SyncReq:
            async def json(self):
                return {
                    "timestamp": "2026-11-26T08:00:00+00:00",
                    "thresholds": {"attendance": 78.0, "green": 85.0},
                    "courses": [
                        {"course_code": "CSIT247", "course_name": "Java", "attended": 40, "total": 52, "percentage": 76.92},
                    ],
                    "course_aliases": {"CSIT247": "Java"},
                }

        asyncio.run(cloud_bot.update_snapshot(SyncReq(), x_sync_secret=cloud_bot.SYNC_SECRET))
        assert any("ATTENDANCE DROP ALERT" in m and "Java" in m for m in sent_msgs)

    def test_cloud_bridge_startup_sync_pushes_newer_snapshot_and_config_meta(self, tmp_path: Path, monkeypatch):
        """Verify cloud_bridge startup sync updates aliases/thresholds from config and pushes when local snapshot is newer."""
        import io
        import json
        import urllib.request
        import cloud_bridge

        snap = tmp_path / "sync_snapshot.json"
        snap.write_text(json.dumps({
            "timestamp": "2026-11-25T20:00:00+00:00",
            "courses": [],
            "course_aliases": {"CSIT247": "Old"},
        }), encoding="utf-8")

        pushed_payloads = []

        class FakeResp:
            def __init__(self, body, status=200):
                self._body = body.encode("utf-8")
                self.status = status
            def read(self):
                return self._body
            def __enter__(self): return self
            def __exit__(self, *a): return False

        def fake_urlopen(req, timeout=10, context=None):
            if req.get_method() == "GET":
                return FakeResp(json.dumps({"cached_snapshot_time": "2026-11-25T18:00:00+00:00"}))
            pushed_payloads.append(json.loads(req.data.decode("utf-8")))
            return FakeResp(json.dumps({"ok": True}))

        monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
        cfg = {
            "rules": {"attendance_threshold": 80.0, "green_threshold": 88.0},
            "course_aliases": {"CSIT247": "JavaNew"},
        }
        pushed = cloud_bridge.sync_local_snapshot_to_cloud(
            snap,
            "https://example.com/sync-snapshot",
            "https://example.com/health",
            "secret",
            config=cfg,
        )
        assert pushed is True
        assert len(pushed_payloads) == 1
        assert pushed_payloads[0]["thresholds"] == {"attendance": 80.0, "green": 88.0}
        assert pushed_payloads[0]["course_aliases"] == {"CSIT247": "JavaNew"}

    def test_widget_marks_summary_fees_tab_and_change_alerts(self, tmp_path: Path, monkeypatch):
        """Verify 5-tab widget payload (Marks summary, Fees tab & alerts, Overview without marks, and live diff alerts)."""
        import asyncio
        import json
        import sys
        import types
        from datetime import datetime, timezone

        if "fastapi" not in sys.modules:
            fake_fastapi = types.ModuleType("fastapi")
            fake_fastapi.__path__ = []
            class _FakeApp:
                def __init__(self, *a, **k): pass
                def post(self, *a, **k): return lambda fn: fn
                def get(self, *a, **k): return lambda fn: fn
                def on_event(self, *a, **k): return lambda fn: fn
            fake_fastapi.FastAPI = _FakeApp
            fake_fastapi.Header = lambda *a, **k: None
            fake_fastapi.HTTPException = Exception
            fake_fastapi.Request = object
            fake_responses = types.ModuleType("fastapi.responses")
            fake_responses.HTMLResponse = lambda content="", **k: content
            fake_responses.JSONResponse = lambda content=None, **k: content
            fake_responses.PlainTextResponse = lambda content="", **k: content
            fake_responses.Response = lambda content=b"", **k: type("Resp", (), {"body": content, "media_type": k.get("media_type"), "headers": k.get("headers", {})})()
            monkeypatch.setitem(sys.modules, "fastapi", fake_fastapi)
            monkeypatch.setitem(sys.modules, "fastapi.responses", fake_responses)

        import cloud_bot

        now_iso = datetime.now(timezone.utc).isoformat()
        snap = tmp_path / "snap.json"
        snap.write_text(json.dumps({
            "timestamp": now_iso,
            "courses": [
                {"course_code": "CSIT247", "course_name": "Java", "attended": 56, "total": 60, "percentage": 93.33, "internal_marks": 31.5, "internal_max": 40.0},
                {"course_code": "MATH125", "course_name": "CompMath", "attended": 55, "total": 60, "percentage": 91.67, "internal_marks": 29.0, "internal_max": 30.0},
            ],
            "fees": {"status": "No Fee Due ✅", "balance": "₹0.00", "registration": "Active", "has_alert": False, "alerts": []},
            "course_aliases": {"CSIT247": "Java", "MATH125": "CompMath"},
        }), encoding="utf-8")

        monkeypatch.setattr(cloud_bot, "SNAPSHOT_PATH", snap)
        monkeypatch.setattr(cloud_bot, "TELEGRAM_BOT_TOKEN", "")
        cloud_bot.snapshot_cache = {}

        # Push updated snapshot with changed attendance, new internal mark, and fee alert
        class SyncReq:
            async def json(self):
                return {
                    "timestamp": now_iso,
                    "courses": [
                        {"course_code": "CSIT247", "course_name": "Java", "attended": 57, "total": 61, "percentage": 93.44, "internal_marks": 34.0, "internal_max": 40.0},
                        {"course_code": "MATH125", "course_name": "CompMath", "attended": 55, "total": 60, "percentage": 91.67, "internal_marks": 29.0, "internal_max": 30.0},
                    ],
                    "fees": {"status": "⚠️ Fee Due / Alert", "balance": "₹45,000 Pending", "registration": "Pending"},
                    "course_aliases": {"CSIT247": "Java", "MATH125": "CompMath"},
                }

        asyncio.run(cloud_bot.update_snapshot(SyncReq(), x_sync_secret=cloud_bot.SYNC_SECRET))
        payload = cloud_bot.build_widget_payload(now_ist=datetime(2026, 11, 26, 10, 0), secret_token="amizone_secret_2026")

        assert payload["status"] == "ALERT"
        assert payload["fees"]["has_alert"] is True
        assert payload["recent_changes"]["has_changes"] is True
        joined_changes = " | ".join(payload["recent_changes"]["items"])
        assert "Java: Attendance 56/60 → 57/61" in joined_changes
        assert "Java: Internal 31.5 → 34.0" in joined_changes
        assert "Fees updated:" in joined_changes
        assert payload["marks_summary"]["total_str"] == "63/70"
        assert payload["marks_summary"]["items"][0]["code"] == "MATH125"  # 96.7% sorted first
        assert "A+:" in payload["marks_summary"]["items"][0]["targets_str"]

        # Verify PWA HTML has 5 tabs and no Overview internal-marks column
        for tab_label in ("Overview", "Timetable", "Marks", "Exams", "Fees"):
            assert tab_label in cloud_bot._ANDROID_PWA_HTML
        assert "int-col" not in cloud_bot._ANDROID_PWA_HTML

    def test_notifier_snapshot_exports_fee_alerts_and_recent_changes(self, tmp_path: Path):
        """Verify Notifier.write_sync_snapshot exports fee alerts and recent_changes cleanly."""
        import json
        dash = tmp_path / "dashboard.html"
        notifier = Notifier(dry_run=True, no_notes=True, dashboard_path=str(dash), course_aliases={"CSIT247": "Java"})
        fee_res = TabAuditResult(
            tab_name="Fee Details",
            url="https://s.amizone.net/Fees",
            status="CHANGED",
            content_hash="abc",
            new_lines=["Semester 4 Fee Due: ₹85,000 payable by 10 Dec"],
            attention_items=["💳 Fee Alert: Semester 4 Fee Due: ₹85,000 payable by 10 Dec"],
            is_urgent=True,
        )
        notifier.write_sync_snapshot([fee_res])
        snap = json.loads((tmp_path / "sync_snapshot.json").read_text(encoding="utf-8"))
        assert snap["status"] == "ATTENTION REQUIRED"
        assert snap["fees"]["has_alert"] is True
        assert any("85,000" in a for a in snap["fees"]["alerts"])
        assert any("85,000" in c for c in snap["recent_changes"]["items"])

    def test_android_widget_manifest_and_png_icons(self, monkeypatch):
        """Verify custom Android PNG icon assets, icon endpoint, and PWA manifest icon declarations."""
        import asyncio
        import sys
        import types

        if "fastapi" not in sys.modules:
            fake_fastapi = types.ModuleType("fastapi")
            fake_fastapi.__path__ = []
            class _FakeApp:
                def __init__(self, *a, **k): pass
                def post(self, *a, **k): return lambda fn: fn
                def get(self, *a, **k): return lambda fn: fn
                def on_event(self, *a, **k): return lambda fn: fn
            fake_fastapi.FastAPI = _FakeApp
            fake_fastapi.Header = lambda *a, **k: None
            fake_fastapi.HTTPException = Exception
            fake_fastapi.Request = object
            fake_responses = types.ModuleType("fastapi.responses")
            fake_responses.HTMLResponse = lambda content="", **k: content
            fake_responses.JSONResponse = lambda content=None, **k: content
            fake_responses.PlainTextResponse = lambda content="", **k: content
            fake_responses.Response = lambda content=b"", **k: type("Resp", (), {"body": content, "media_type": k.get("media_type"), "headers": k.get("headers", {})})()
            monkeypatch.setitem(sys.modules, "fastapi", fake_fastapi)
            monkeypatch.setitem(sys.modules, "fastapi.responses", fake_responses)

        import cloud_bot
        monkeypatch.setattr(cloud_bot, "JSONResponse", lambda content=None, **k: content)
        monkeypatch.setattr(cloud_bot, "Response", lambda content=b"", **k: type("Resp", (), {"body": content, "media_type": k.get("media_type"), "headers": k.get("headers", {})})())

        asset_dir = Path(cloud_bot.__file__).resolve().parent / "android_widget"
        for fname in ("icon-192.png", "icon-512.png", "icon-maskable-512.png", "apple-touch-icon.png"):
            p = asset_dir / fname
            assert p.exists()
            assert p.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"

        manifest = asyncio.run(cloud_bot.get_widget_manifest(secret="amizone_secret_2026"))
        icons = manifest.get("icons") if isinstance(manifest, dict) else None
        if icons is None:
            import json
            icons = json.loads(manifest.body.decode("utf-8"))["icons"]
        assert any(i["sizes"] == "192x192" and i["type"] == "image/png" for i in icons)
        assert any(i["sizes"] == "512x512" and i["purpose"] == "maskable" for i in icons)

        icon_resp = asyncio.run(cloud_bot.get_widget_icon("icon-192.png"))
        raw_bytes = icon_resp.body if hasattr(icon_resp, "body") else icon_resp
        assert raw_bytes[:8] == b"\x89PNG\r\n\x1a\n"
        assert "/widget/icon-192.png" in cloud_bot._ANDROID_PWA_HTML

    def test_cloud_bot_telegram_and_discord_interactive_upgrades(self, tmp_path: Path, monkeypatch):
        """Verify /predict, HTML-safe escaping, interactive Discord buttons & Telegram callbacks."""
        import asyncio
        import json
        import sys
        import types
        from unittest.mock import MagicMock, patch

        if "fastapi" not in sys.modules:
            fake_fastapi = types.ModuleType("fastapi")
            fake_fastapi.__path__ = []
            class _FakeApp:
                def __init__(self, *a, **k): pass
                def post(self, *a, **k): return lambda fn: fn
                def get(self, *a, **k): return lambda fn: fn
                def on_event(self, *a, **k): return lambda fn: fn
            fake_fastapi.FastAPI = _FakeApp
            fake_fastapi.Header = lambda *a, **k: None
            fake_fastapi.HTTPException = Exception
            fake_fastapi.Request = object
            fake_responses = types.ModuleType("fastapi.responses")
            fake_responses.HTMLResponse = lambda content="", **k: content
            fake_responses.JSONResponse = lambda content=None, **k: content
            fake_responses.PlainTextResponse = lambda content="", **k: content
            fake_responses.Response = lambda content=b"", **k: type("Resp", (), {"body": content, "media_type": k.get("media_type"), "headers": k.get("headers", {})})()
            monkeypatch.setitem(sys.modules, "fastapi", fake_fastapi)
            monkeypatch.setitem(sys.modules, "fastapi.responses", fake_responses)

        import cloud_bot

        snap_file = tmp_path / "snap.json"
        snap_file.write_text(
            json.dumps({
                "timestamp": "2026-11-26T06:00:00+00:00",
                "thresholds": {"attendance": 78.0, "green": 85.0},
                "course_aliases": {"CSIT247": "Java & OOP"},
                "courses": [
                    {
                        "course_code": "CSIT247",
                        "course_name": "Java Programming",
                        "attended": 59,
                        "total": 64,
                        "percentage": 92.19,
                        "internal_marks": None,
                        "internal_max": None,
                    }
                ],
                "schedule": {"today": {"classes": ["Java & OOP <Room 302>"]}, "tomorrow": {"classes": []}},
                "exams": [],
                "fees": {"status": "No Fee Due ✅", "balance": "₹0.00", "alerts": ["Test <Fee> Note"]},
            }),
            encoding="utf-8",
        )
        monkeypatch.setattr(cloud_bot, "SNAPSHOT_PATH", snap_file)
        monkeypatch.setattr(cloud_bot, "snapshot_cache", {})

        sent_calls = []
        edited_calls = []
        monkeypatch.setattr(
            cloud_bot,
            "send_telegram",
            lambda text, reply_to_message_id=None, reply_markup=None: sent_calls.append(
                {"text": text, "reply_to": reply_to_message_id, "markup": reply_markup}
            ) or True,
        )
        monkeypatch.setattr(
            cloud_bot,
            "edit_telegram",
            lambda message_id, text, reply_markup=None: edited_calls.append(
                {"message_id": message_id, "text": text, "markup": reply_markup}
            ) or True,
        )
        monkeypatch.setattr(cloud_bot, "answer_callback", lambda *a, **k: None)

        # 1. Telegram /predict command via webhook + bare text + unknown command fallback
        class _TgReq:
            def __init__(self, body):
                self._body = body
            async def json(self):
                return self._body

        chat_id = cloud_bot.TELEGRAM_CHAT_ID or "12345"
        asyncio.run(cloud_bot.telegram_webhook(_TgReq({"message": {"chat": {"id": chat_id}, "message_id": 11, "text": "/predict Java 2"}})))
        assert len(sent_calls) == 1
        assert "89.4%" in sent_calls[0]["text"]
        assert "Java &amp; OOP" in sent_calls[0]["text"]
        assert any(btn["callback_data"] == "pred:CSIT247:3" for row in sent_calls[0]["markup"]["inline_keyboard"] for btn in row)

        # Inline pred callback edits message in-place
        asyncio.run(cloud_bot.telegram_webhook(_TgReq({
            "callback_query": {"id": "cb1", "data": "pred:CSIT247:3", "from": {"id": chat_id}, "message": {"message_id": 12}}
        })))
        assert len(edited_calls) == 1
        assert edited_calls[0]["message_id"] == 12
        assert "88.1%" in edited_calls[0]["text"]

        # Unknown /cmd gives helpful reply with Help button
        sent_calls.clear()
        asyncio.run(cloud_bot.telegram_webhook(_TgReq({"message": {"chat": {"id": chat_id}, "message_id": 13, "text": "/nonexistent"}})))
        assert len(sent_calls) == 1
        assert "Unknown command" in sent_calls[0]["text"]
        assert sent_calls[0]["markup"]["inline_keyboard"][0][0]["callback_data"] == "cmd_help"

        # Empty internal_marks in /status must not emit empty <code></code>; /schedule escapes < > &
        sent_calls.clear()
        cloud_bot.handle_status(msg_id=14)
        assert "<code></code>" not in sent_calls[0]["text"]
        sent_calls.clear()
        cloud_bot.handle_schedule(msg_id=15)
        assert "Java &amp; OOP" in sent_calls[0]["text"]
        assert "Room 302" in sent_calls[0]["text"]

        # 2. Discord /predict slash command & MESSAGE_COMPONENT button updates (type 3 -> type 7)
        monkeypatch.setattr(cloud_bot, "verify_discord_signature", lambda *a, **k: True)

        class _DcReq:
            def __init__(self, body):
                self._raw = json.dumps(body).encode("utf-8")
                self.headers = {"X-Signature-Ed25519": "sig", "X-Signature-Timestamp": "123"}
            async def body(self):
                return self._raw

        dc_resp = asyncio.run(cloud_bot.discord_interactions(_DcReq({
            "type": 2,
            "data": {"name": "predict", "options": [{"name": "course", "value": "Java"}, {"name": "skips", "value": 2}]},
        })))
        assert dc_resp["type"] == 4
        assert "89.4%" in dc_resp["data"]["embeds"][0]["description"]
        assert len(dc_resp["data"]["components"]) == 2

        # Discord button click (dc_pred:CSIT247:3) updates embed in-place (type 7)
        dc_btn_resp = asyncio.run(cloud_bot.discord_interactions(_DcReq({
            "type": 3,
            "data": {"custom_id": "dc_pred:CSIT247:3"},
        })))
        assert dc_btn_resp["type"] == 7
        assert "88.1%" in dc_btn_resp["data"]["embeds"][0]["description"]

        # Discord nav button (dc_fees) switches view in-place and shows fee notes
        dc_fees_resp = asyncio.run(cloud_bot.discord_interactions(_DcReq({
            "type": 3,
            "data": {"custom_id": "dc_fees"},
        })))
        assert dc_fees_resp["type"] == 7
        assert any("Test <Fee> Note" in f["value"] for f in dc_fees_resp["data"]["embeds"][0]["fields"])

        # 3. Notifier change alert & dashboard include interactive inline buttons
        notifier = Notifier(dry_run=False, no_notes=True, telegram_bot_token="fake_tok", telegram_chat_id="987654321")
        with patch("urllib.request.urlopen") as mock_urlopen:
            mock_resp = MagicMock()
            mock_resp.status = 200
            mock_urlopen.return_value.__enter__.return_value = mock_resp
            assert notifier.send_telegram_change_alert(["• Java updated"]) is True
            body = json.loads(mock_urlopen.call_args[0][0].data.decode("utf-8"))
            assert body.get("reply_markup", {}).get("inline_keyboard")


def test_extract_courses_merges_internal_marks_from_my_courses():
    """Ensure My Courses internal marks are preserved when Home tab already populated attendance."""
    from analyzer import CourseRecord, TabAuditResult
    from notifier import Notifier

    notifier = Notifier(dry_run=True, no_notes=True)

    home_res = TabAuditResult(
        tab_name="Home / Dashboard",
        url="https://s.amizone.net/Home",
        status="UNCHANGED",
        content_hash="h1",
        courses=[
            CourseRecord(code="JPAN122", name="Elementary Japanese -II", attended=7, total=7, percentage=100.0, internal_marks=None, internal_max=None),
        ],
    )
    courses_res = TabAuditResult(
        tab_name="My Courses",
        url="https://s.amizone.net/Courses",
        status="CHANGED",
        content_hash="h2",
        courses=[
            CourseRecord(code="JPAN122", name="Elementary Japanese -II", attended=7, total=7, percentage=100.0, internal_marks=37.4, internal_max=40.0),
        ],
    )

    merged = notifier.extract_courses([home_res, courses_res])
    assert len(merged) == 1
    assert merged[0].internal_marks == 37.4
    assert merged[0].internal_max == 40.0


def test_apw_ignores_class_changes_and_alerts_on_subject_attention():
    """APW should ignore class/faculty/slot changes and alert when chosen subjects need attention."""
    from analyzer import ContentAnalyzer

    analyzer = ContentAnalyzer()
    base_html = """<html><body>
    <p>Semester Credit Summary</p>
    <p>Major – Requirement -[ 8.00 /8]</p>
    <p>You have selected the courses successfully.</p>
    <p>CSIT365 - Analysis of Algorithms and Data Structures</p>
    <p>Group - AIIT-CSIT365-A</p>
    <p>[ Capacity - 55 ],</p>
    <p>Faculty : Dr Garima Bohra</p>
    <p>[Lecture] TUE [ 15:15-16:10 ] I1, Third Floor, 303</p>
    </body></html>"""
    base_res = analyzer.analyze_tab("APW", "https://s.amizone.net/Electives/APWforDubai", base_html, None)

    # 1. Only class/group/capacity/faculty/slot changed -> UNCHANGED, no alerts
    class_changed_html = base_html.replace("Capacity - 55", "Capacity - 60").replace("Dr Garima Bohra", "Dr Rachna Jain").replace("TUE [ 15:15-16:10 ]", "WED [ 10:15-11:10 ]")
    res_classes = analyzer.analyze_tab(
        "APW",
        "https://s.amizone.net/Electives/APWforDubai",
        class_changed_html,
        {"content_hash": base_res.content_hash, "clean_text": base_res.clean_text},
    )
    assert res_classes.status == "UNCHANGED"
    assert res_classes.attention_items == []

    # 2. Selection confirmation lost / pending action -> CHANGED + attention alert
    attention_html = base_html.replace(
        "You have selected the courses successfully.",
        "Pending: Please re-select your elective courses before deadline.",
    )
    res_attention = analyzer.analyze_tab(
        "APW",
        "https://s.amizone.net/Electives/APWforDubai",
        attention_html,
        {"content_hash": base_res.content_hash, "clean_text": base_res.clean_text},
    )
    assert res_attention.status == "CHANGED"
    assert any("APW Attention" in a for a in res_attention.attention_items)


def test_extract_schedule_home_fallback_and_clean_home_deltas():
    """Schedule falls back to Home My Classes text, and Home deltas skip timetable sub-line noise."""
    from analyzer import TabAuditResult
    from notifier import Notifier

    notifier = Notifier(dry_run=True, no_notes=True)
    home_text = (
        "My Classes\nDecember 14, 2026\nMonday\n11:15 - 12:10\n"
        "BS212 - Cognitive Abilities, Leadership, and Decision Making\n"
        "Dr Elixir Sagar (312611)\nGroup/Sec -  ACBS-BS212-BH\nI1 - 302\nMy Attendance"
    )
    r_dash = TabAuditResult(
        tab_name="Home / Dashboard",
        url="https://s.amizone.net/Home",
        status="CHANGED",
        content_hash="h1",
        clean_text=home_text,
        new_lines=[
            "BS212 - Cognitive Abilities, Leadership, and Decision Making",
            "Dr Elixir Sagar (312611)",
            "Group/Sec - ACBS-BS212-BH",
            "I1 - 302",
        ],
        schedule={},
    )
    r_home = TabAuditResult(
        tab_name="Home",
        url="https://s.amizone.net/Home/_Home",
        status="CHANGED",
        content_hash="h1",
        clean_text=home_text,
        new_lines=["Group/Sec - ACBS-BS212-BH", "I1 - 302"],
    )

    sched = notifier.extract_schedule([r_dash, r_home])
    assert any("BS212" in c for c in sched["today"]["classes"])
    assert any("11:15 - 12:10" in c for c in sched["today"]["classes"])

    deltas = notifier.extract_deltas([r_dash, r_home], [])
    assert len(deltas) == 1
    assert "Home:" in deltas[0] and "BS212" in deltas[0]


def test_group_schedule_items_edge_cases_and_widget_keys(tmp_path: Path, monkeypatch):
    """Verify group_schedule_items on 1/2 classes, missing fields, extra lines, exam overlay & /api/widget keys."""
    import json
    import sys
    import types
    from datetime import datetime
    from analyzer import group_schedule_items

    one_class_flat = [
        "11:15 - 12:10\t\tFAKE101 - Intro to Fake Systems",
        "Dr Jane Doe (990001)",
        "Group/Sec - GRP-FAKE101-A",
        "B1 - 101",
    ]
    g1 = group_schedule_items(one_class_flat, aliases={"FAKE101": "FakeSys"})
    assert len(g1) == 1
    assert g1[0]["start"] == "11:15"
    assert g1[0]["end"] == "12:10"
    assert g1[0]["course_code"] == "FAKE101"
    assert g1[0]["title"] == "Intro to Fake Systems"
    assert g1[0]["alias"] == "FakeSys"
    assert g1[0]["faculty_name"] == "Dr Jane Doe"
    assert g1[0]["faculty_id"] == "990001"
    assert g1[0]["group"] == "GRP-FAKE101-A"
    assert g1[0]["room"] == "B1 - 101"
    assert len(g1[0]["raw_lines"]) == 4

    # Two consecutive classes + missing room + missing faculty ID + unclassifiable extra line
    two_classes_flat = [
        "09:15 - 10:10\t\tFAKE201 - Fake Algorithms",
        "Prof John Roe",
        "Group/Sec - GRP-FAKE201-B",
        "Bring lab notebook",
        "14:15 - 15:10\t\tFAKE301 - Fake Networks",
        "Dr Ada Test (990002)",
        "Group/Sec - GRP-FAKE301-C",
        "C2 - 205",
    ]
    g2 = group_schedule_items(two_classes_flat)
    assert len(g2) == 2
    assert g2[0]["room"] is None
    assert g2[0]["faculty_name"] == "Prof John Roe"
    assert g2[0]["faculty_id"] is None
    assert g2[0]["extra"] == ["Bring lab notebook"]
    assert g2[1]["room"] == "C2 - 205"
    assert g2[1]["faculty_id"] == "990002"

    # Check existing /api/widget keys unchanged & grouped lists additive + same-day exam overlay
    if "fastapi" not in sys.modules:
        fake_fastapi = types.ModuleType("fastapi")
        fake_fastapi.__path__ = []
        class _FakeApp:
            def __init__(self, *a, **k): pass
            def post(self, *a, **k): return lambda fn: fn
            def get(self, *a, **k): return lambda fn: fn
            def on_event(self, *a, **k): return lambda fn: fn
        fake_fastapi.FastAPI = _FakeApp
        fake_fastapi.Header = lambda *a, **k: None
        fake_fastapi.HTTPException = Exception
        fake_fastapi.Request = object
        fake_responses = types.ModuleType("fastapi.responses")
        fake_responses.HTMLResponse = lambda content="", **k: content
        fake_responses.JSONResponse = lambda content=None, **k: content
        fake_responses.PlainTextResponse = lambda content="", **k: content
        fake_responses.Response = lambda content=b"", **k: content
        monkeypatch.setitem(sys.modules, "fastapi", fake_fastapi)
        monkeypatch.setitem(sys.modules, "fastapi.responses", fake_responses)

    import cloud_bot

    snap_file = tmp_path / "widget_snap.json"
    snap_file.write_text(
        json.dumps({
            "timestamp": "2026-12-14T00:05:00+00:00",
            "thresholds": {"attendance": 78.0, "green": 85.0},
            "course_aliases": {"FAKE101": "FakeSys"},
            "courses": [],
            "schedule": {
                "today": {"date": "Monday, 14 Dec 2026", "classes": one_class_flat},
                "tomorrow": {"date": "Tuesday, 15 Dec 2026", "classes": two_classes_flat},
            },
            "exams": [{
                "code": "FAKE900", "title": "Fake Seminar Exam", "date": "14/12/2026",
                "time": "16:00", "seating": "Room 404", "status": "🔥 TODAY", "days_until": 0, "mode": "Regular",
            }],
            "fees": {"status": "No Fee Due ✅", "balance": "₹0.00", "alerts": []},
        }),
        encoding="utf-8",
    )
    monkeypatch.setattr(cloud_bot, "SNAPSHOT_PATH", snap_file)
    monkeypatch.setattr(cloud_bot, "snapshot_cache", {})

    payload = cloud_bot.build_widget_payload(now_ist=datetime(2026, 12, 14, 9, 0))
    expected_top_keys = {
        "ok", "status", "is_all_clear", "freshness", "timestamp", "mac_online", "mac_status",
        "min_pct", "min_pct_str", "lowest_course", "ok_count", "active_count", "total_safe_skips",
        "thresholds", "course_aliases", "hero", "next_exam", "next_period", "courses",
        "exempt_courses", "marks_summary", "recent_changes", "exams", "schedule",
        "holidays", "fees", "actions",
    }
    assert expected_top_keys.issubset(set(payload.keys()))
    sched = payload["schedule"]
    assert {"today_date", "today_classes", "tomorrow_date", "tomorrow_classes"}.issubset(set(sched.keys()))
    assert len(sched["today_grouped"]) == 1
    assert len(sched["tomorrow_grouped"]) == 2
    assert len(sched["today_classes"]) == 1
    assert len(sched["tomorrow_classes"]) == 2
    assert payload["exams"][0]["days_until"] == 0


def test_home_midnight_rollover_no_alert_vs_same_date_schedule_changes():
    """Midnight rollover (tomorrow->today + newly visible next day) emits 0 deltas; same-date edits alert."""
    from analyzer import ContentAnalyzer

    analyzer = ContentAnalyzer()
    day1_html = """<html><body>
    <p>Notices To Read</p><p>All clear notice</p>
    <p>My Classes</p>
    <p>December 13, 2026</p><p>Sunday</p><p>No events to display</p>
    <p>My Attendance</p>
    </body></html>"""
    prev_sched = {
        "today": {"date": "Sunday, 13 Dec 2026", "classes": []},
        "tomorrow": {
            "date": "Monday, 14 Dec 2026",
            "classes": [
                "11:15 - 12:10\t\tFAKE101 - Fake Subject One",
                "Dr Jane Doe (990001)",
                "Group/Sec - GRP-1",
                "B1 - 101",
            ],
        },
    }
    prev_res = analyzer.analyze_tab("Home", "https://s.amizone.net/Home", day1_html, None, schedule=prev_sched)
    prev_rec = {"content_hash": prev_res.content_hash, "clean_text": prev_res.clean_text, "schedule": prev_sched}

    # 1. Exact midnight rollover: Mon 14 Dec shifts to today, Tue 15 Dec newly visible -> ZERO deltas
    day2_html = """<html><body>
    <p>Notices To Read</p><p>All clear notice</p>
    <p>My Classes</p>
    <p>December 14, 2026</p><p>Monday</p>
    <p>11:15 - 12:10\t\tFAKE101 - Fake Subject One</p>
    <p>Dr Jane Doe (990001)</p><p>Group/Sec - GRP-1</p><p>B1 - 101</p>
    <p>My Attendance</p>
    </body></html>"""
    rollover_sched = {
        "today": prev_sched["tomorrow"],
        "tomorrow": {
            "date": "Tuesday, 15 Dec 2026",
            "classes": [
                "14:15 - 15:10\t\tFAKE202 - Fake Subject Two",
                "Prof John Roe (990002)",
                "Group/Sec - GRP-2",
                "C2 - 202",
            ],
        },
    }
    r_roll = analyzer.analyze_tab("Home", "https://s.amizone.net/Home", day2_html, prev_rec, schedule=rollover_sched)
    assert r_roll.status == "UNCHANGED"
    assert r_roll.new_lines == []

    # 2. Class added on same tomorrow date (Monday, 14 Dec 2026) -> ALERT
    added_sched = {
        "today": prev_sched["today"],
        "tomorrow": {
            "date": "Monday, 14 Dec 2026",
            "classes": prev_sched["tomorrow"]["classes"] + [
                "15:15 - 16:10\t\tFAKE303 - Extra Class",
                "Dr Ada Test (990003)",
                "Group/Sec - GRP-3",
                "D1 - 303",
            ],
        },
    }
    r_add = analyzer.analyze_tab("Home", "https://s.amizone.net/Home", day1_html, prev_rec, schedule=added_sched)
    assert r_add.status == "CHANGED"
    assert any("Class added" in ln and "FAKE303" in ln for ln in r_add.new_lines)

    # 3. Class cancelled/removed on same Monday date -> ALERT
    cancel_sched = {"today": prev_sched["today"], "tomorrow": {"date": "Monday, 14 Dec 2026", "classes": []}}
    r_cancel = analyzer.analyze_tab("Home", "https://s.amizone.net/Home", day1_html, prev_rec, schedule=cancel_sched)
    assert r_cancel.status == "CHANGED"
    assert any("Class removed" in ln and "FAKE101" in ln for ln in r_cancel.new_lines)

    # 4. Room changed on same Monday date -> ALERT
    room_sched = {
        "today": prev_sched["today"],
        "tomorrow": {
            "date": "Monday, 14 Dec 2026",
            "classes": [
                "11:15 - 12:10\t\tFAKE101 - Fake Subject One",
                "Dr Jane Doe (990001)",
                "Group/Sec - GRP-1",
                "B9 - 909",
            ],
        },
    }
    r_room = analyzer.analyze_tab("Home", "https://s.amizone.net/Home", day1_html, prev_rec, schedule=room_sched)
    assert r_room.status == "CHANGED"
    assert any("room changed" in ln.lower() and "B9 - 909" in ln for ln in r_room.new_lines)


def test_home_schedule_upgrade_safety_fixtures():
    """Verify old-format previous_record, None baseline, and missing/empty My Classes widget."""
    analyzer = ContentAnalyzer()

    home_with_classes_html = """
    <html><body>
      <div><p>Notice Board</p><p>Semester orientation next week</p></div>
      <div>
        <p>My Classes</p>
        <p>December 14, 2026</p>
        <p>Monday</p>
        <p>11:15 - 12:10</p>
        <p>FAKE101 - Fake Subject One</p>
        <p>Dr Jane Doe (990001)</p>
        <p>Group/Sec - GRP-1</p>
        <p>B1 - 101</p>
      </div>
    </body></html>
    """
    new_sched = {
        "today": {
            "date": "Monday, 14 Dec 2026",
            "classes": [
                "11:15 - 12:10\t\tFAKE101 - Fake Subject One",
                "Dr Jane Doe (990001)",
                "Group/Sec - GRP-1",
                "B1 - 101",
            ],
        },
        "tomorrow": {"date": "Tuesday, 15 Dec 2026", "classes": []},
    }

    # 1. Old-format previous_record (raw clean_text only, no 'schedule' key) + new crawl with schedule
    old_clean_text = analyzer.extract_clean_text(home_with_classes_html)
    old_format_prev = {
        "content_hash": analyzer.compute_hash(old_clean_text),
        "clean_text": old_clean_text,
    }
    r_upgrade = analyzer.analyze_tab(
        "Home / Dashboard",
        "https://s.amizone.net/Home",
        home_with_classes_html,
        old_format_prev,
        schedule=new_sched,
    )
    assert r_upgrade.status == "UNCHANGED"
    assert r_upgrade.new_lines == []

    # 2. No previous record at all -> baseline FIRST_RUN, 0 alerts
    r_first = analyzer.analyze_tab(
        "Home / Dashboard",
        "https://s.amizone.net/Home",
        home_with_classes_html,
        None,
        schedule=new_sched,
    )
    assert r_first.status == "FIRST_RUN"
    assert r_first.new_lines == []
    assert r_first.attention_items == []

    # 3. Previous record with schedule followed by crawl where My Classes widget is missing or empty
    prev_with_sched = {
        "content_hash": analyzer.compute_hash(old_clean_text),
        "clean_text": old_clean_text,
        "schedule": new_sched,
    }
    home_missing_widget_html = """
    <html><body>
      <div><p>Notice Board</p><p>Semester orientation next week</p></div>
    </body></html>
    """
    empty_sched = {
        "today": {"date": "Monday, 14 Dec 2026", "classes": []},
        "tomorrow": {"date": "Tuesday, 15 Dec 2026", "classes": []},
    }
    r_missing_none = analyzer.analyze_tab(
        "Home / Dashboard",
        "https://s.amizone.net/Home",
        home_missing_widget_html,
        prev_with_sched,
        schedule=None,
    )
    assert r_missing_none.status == "UNCHANGED"
    assert r_missing_none.new_lines == []
    assert r_missing_none.attention_items == []

    r_missing_empty = analyzer.analyze_tab(
        "Home / Dashboard",
        "https://s.amizone.net/Home",
        home_missing_widget_html,
        prev_with_sched,
        schedule=empty_sched,
    )
    assert r_missing_empty.status == "UNCHANGED"
    assert r_missing_empty.new_lines == []
    assert r_missing_empty.attention_items == []


def test_cloud_schedule_clock_all_phases_and_rollover():
    """Verify Cloud PWA schedule clock across before/start/mid/end/tomorrow/none in Asia/Kolkata."""
    from datetime import datetime
    import cloud_bot

    aliases = {"FAKE101": "FakeAlgo", "FAKE102": "FakeSys", "FAKE201": "FakeNet"}
    sched = {
        "today": {
            "date": "Monday, 14 Dec 2026",
            "classes": [
                "11:15 - 12:10\t\tFAKE101 - Fake Algorithms",
                "Dr Jane Doe (990001)",
                "Group/Sec - GRP-A",
                "B1 - 101",
                "12:10 - 13:05\t\tFAKE102 - Fake Systems",
                "Prof John Smith (990002)",
                "Group/Sec - GRP-A",
                "B1 - 102",
            ],
        },
        "tomorrow": {
            "date": "Tuesday, 15 Dec 2026",
            "classes": [
                "09:15 - 10:10\t\tFAKE201 - Fake Networks",
                "Dr Ada Test (990003)",
                "Group/Sec - GRP-B",
                "C2 - 204",
            ],
        },
    }
    snap_ts = "2026-12-14T08:00:00+05:30"

    # 1. Before first class -> NEXT today
    st_before = cloud_bot.compute_schedule_clock_state(sched, aliases, datetime(2026, 12, 14, 9, 0, 0), snap_ts)
    assert st_before["state"] == "upcoming"
    assert st_before["alias"] == "FakeAlgo"
    assert st_before["day_offset"] == 0
    assert st_before["when_label"] == "Today, 11:15"

    # 2. Exact start second -> NOW, progress 0.0
    st_start = cloud_bot.compute_schedule_clock_state(sched, aliases, datetime(2026, 12, 14, 11, 15, 0), snap_ts)
    assert st_start["state"] == "in_progress"
    assert st_start["alias"] == "FakeAlgo"
    assert st_start["progress"] == 0.0

    # 3. Mid class -> NOW, progress ~ 0.5
    st_mid = cloud_bot.compute_schedule_clock_state(sched, aliases, datetime(2026, 12, 14, 11, 42, 30), snap_ts)
    assert st_mid["state"] == "in_progress"
    assert 0.49 <= st_mid["progress"] <= 0.51

    # 4. Exact end second -> advances immediately to FAKE102
    st_end = cloud_bot.compute_schedule_clock_state(sched, aliases, datetime(2026, 12, 14, 12, 10, 0), snap_ts)
    assert st_end["state"] == "in_progress"
    assert st_end["alias"] == "FakeSys"
    assert st_end["progress"] == 0.0

    # 5. After last class today -> rolls over to Tomorrow, 09:15
    st_tom = cloud_bot.compute_schedule_clock_state(sched, aliases, datetime(2026, 12, 14, 17, 0, 0), snap_ts)
    assert st_tom["state"] == "upcoming"
    assert st_tom["alias"] == "FakeNet"
    assert st_tom["day_offset"] == 1
    assert st_tom["when_label"] == "Tomorrow, 09:15"

    # 6. No remaining classes in today/tomorrow -> none
    empty_sched = {
        "today": {"date": "Monday, 14 Dec 2026", "classes": []},
        "tomorrow": {"date": "Tuesday, 15 Dec 2026", "classes": []},
    }
    st_none = cloud_bot.compute_schedule_clock_state(empty_sched, aliases, datetime(2026, 12, 14, 17, 0, 0), snap_ts)
    assert st_none["state"] == "none"
    assert "No more classes in the last sync" in st_none["reason"]


def test_cloud_api_widget_backward_compat_kwgt_keys(monkeypatch):
    """Verify /api/widget preserves every existing KWGT key while adding schedule_clock & IST metadata."""
    from datetime import datetime
    import cloud_bot

    fake_snap = {
        "timestamp": "2026-12-14T08:00:00+05:30",
        "status": "ALL_CLEAR",
        "thresholds": {"attendance": 78.0, "green": 85.0},
        "course_aliases": {"FAKE101": "FakeAlgo"},
        "courses": [
            {
                "course_code": "FAKE101",
                "course_name": "Fake Algorithms",
                "attended": 28,
                "total": 32,
                "percentage": 87.5,
                "internal_marks": 36.0,
                "internal_max": 40.0,
            }
        ],
        "schedule": {
            "today": {
                "date": "Monday, 14 Dec 2026",
                "classes": [
                    "11:15 - 12:10\t\tFAKE101 - Fake Algorithms",
                    "Dr Jane Doe (990001)",
                    "Group/Sec - GRP-A",
                    "B1 - 101",
                ],
            },
            "tomorrow": {"date": "Tuesday, 15 Dec 2026", "classes": []},
        },
        "holidays": [],
        "exams": [],
        "next_exam": None,
        "fees": {"status": "No Fee Due ✅", "balance": "₹0.00", "registration": "Active", "has_alert": False, "alerts": []},
        "recent_changes": None,
    }
    monkeypatch.setattr(cloud_bot, "load_snapshot", lambda: fake_snap)
    payload = cloud_bot.build_widget_payload(now_ist=datetime(2026, 12, 14, 11, 30, 0))

    required_top_keys = {
        "ok", "status", "is_all_clear", "freshness", "timestamp", "mac_online", "mac_status",
        "min_pct", "min_pct_str", "lowest_course", "ok_count", "active_count", "total_safe_skips",
        "thresholds", "course_aliases", "hero", "next_exam", "next_period", "courses",
        "exempt_courses", "marks_summary", "recent_changes", "exams", "schedule", "holidays",
        "fees", "actions",
    }
    assert required_top_keys.issubset(payload.keys())
    required_sched_keys = {
        "today_date", "today_classes", "today_grouped",
        "tomorrow_date", "tomorrow_classes", "tomorrow_grouped",
    }
    assert required_sched_keys.issubset(payload["schedule"].keys())

    # Additive fields for PWA
    assert payload["schedule"]["tz"] == "Asia/Kolkata"
    assert payload["schedule_clock"]["state"] == "in_progress"
    assert payload["schedule"]["today_grouped"][0]["start_iso"].endswith("+05:30")

    # PWA HTML contains live clock, visibilitychange, sticky headers, Done dimming, and Jump to now
    assert "computeScheduleClockJS" in cloud_bot._ANDROID_PWA_HTML
    assert "visibilitychange" in cloud_bot._ANDROID_PWA_HTML
    assert "tt-sticky-head" in cloud_bot._ANDROID_PWA_HTML
    assert "tt-jump-btn" in cloud_bot._ANDROID_PWA_HTML
    assert "tt-card-done" in cloud_bot._ANDROID_PWA_HTML


















