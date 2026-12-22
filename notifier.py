"""Executive-grade macOS Notification, Apple Notes, and Dashboard generator for AmizoneAuditor.

Generates human-readable, aesthetically pleasing daily academic briefings:
1. Executive Health Check Pill (Immediate status at a glance).
2. Daily Class Schedule (Today & Tomorrow with dates and weekday names).
3. Attendance Overview (Highlighting any subject < 78%).
4. Internal Assessment Marks (Course scores & totals).
5. Dynamic Examination Schedule Table (Sorted by date with real-time countdown relative to today).
6. Smart Deduplication (Suppresses previously reported alerts).
7. Live Updating Dashboard (`dashboard.html` — single-file modern alternative to Apple Notes).
"""

from __future__ import annotations

import html
import logging
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

# Ensure macOS system root CA bundle is configured in environment for launchd sessions
if "SSL_CERT_FILE" not in os.environ:
    for ca_path in ("/etc/ssl/cert.pem", "/private/etc/ssl/cert.pem"):
        if os.path.exists(ca_path):
            os.environ["SSL_CERT_FILE"] = ca_path
            break

from analyzer import (
    ContentAnalyzer,
    CourseRecord,
    ExamRecord,
    HolidayRecord,
    TabAuditResult,
    build_change_events,
    format_attention_push_lines,
    format_grouped_class_line,
    group_schedule_items,
)

logger = logging.getLogger("AmizoneNotifier")


class Notifier:
    """Dispatches executive summaries to Apple Notes, live HTML dashboard, and macOS alerts."""

    def __init__(
        self,
        notes_folder: str = "Notes",
        notification_sound: str = "Glass",
        dry_run: bool = False,
        no_notes: bool = False,
        database: Optional[Any] = None,
        dashboard_path: str = "dashboard.html",
        discord_webhook: Optional[str] = None,
        status_webhook: Optional[str] = None,
        ping_everyone: bool = True,
        telegram_bot_token: Optional[str] = None,
        telegram_chat_id: Optional[str] = None,
        show_student_id: bool = False,
        course_aliases: Optional[Dict[str, str]] = None,
        edit_in_place: bool = True,
        cloud_sync_url: Optional[str] = None,
        cloud_sync_secret: Optional[str] = None,
        attendance_threshold: float = 78.0,
        green_threshold: Optional[float] = None,
    ):
        self.notes_folder = notes_folder
        self.notification_sound = notification_sound
        self.dry_run = dry_run
        self.no_notes = no_notes
        self.db = database
        self.dashboard_path = Path(dashboard_path)
        self.discord_webhook = discord_webhook
        self.status_webhook = status_webhook
        self.ping_everyone = ping_everyone
        self.telegram_bot_token = telegram_bot_token
        self.telegram_chat_id = telegram_chat_id
        self.show_student_id = show_student_id
        self.course_aliases = course_aliases or {}
        self.edit_in_place = edit_in_place
        self.cloud_sync_url = cloud_sync_url
        self.cloud_sync_secret = cloud_sync_secret
        self.attendance_threshold = float(attendance_threshold)
        self.green_threshold = float(green_threshold) if green_threshold is not None else max(85.0, self.attendance_threshold + 7.0)

    def get_course_alias(self, code: str) -> str:
        """Resolve short clean alias for course code (fallback to code if none configured)."""
        return self.course_aliases.get(code.strip().upper(), code.strip().upper())

    def get_audit_strip(self, results: List[TabAuditResult]) -> str:
        """Generate audit health verification strip."""
        total = len(results)
        if total == 0:
            return "🔍 Portal Audit: Verified"
        successful = [r for r in results if r.status != "ERROR" and not r.error]
        failed = [r for r in results if r.status == "ERROR" or r.error]
        if failed:
            failed_names = ", ".join([r.tab_name for r in failed])
            return f"⚠️ Portal Audit: {len(successful)}/{total} tabs verified (Error in {failed_names})"
        names = []
        for r in successful:
            clean = r.tab_name.replace(" / Dashboard", "").replace("My ", "").replace("(SS)", "")
            names.append(clean)
        return f"🔍 Portal Audit: {len(successful)}/{total} tabs verified ({', '.join(names)})"

    @staticmethod
    def compute_safe_skips(attended: int, total: int, short: bool = False, target_pct: float = 78.0) -> str:
        """Calculate safe skips buffer or required classes relative to target threshold (default 78%)."""
        if total == 0:
            return "--" if short else "Exempt"
        pct = (attended / total) * 100.0
        target = target_pct / 100.0
        if pct >= target_pct:
            skips = int((attended - target * total) / target)
            return f"+{skips}" if short else f"+{skips} safe (≥{int(target_pct)}%)"
        else:
            needed = int((target * total - attended) / (1.0 - target) + 0.9999)
            return f"!{needed}" if short else f"need {needed} (for {int(target_pct)}%)"

    @staticmethod
    def get_exam_unix_timestamp(exam: ExamRecord) -> Optional[int]:
        """Extract Unix timestamp for dynamic Discord relative timestamps."""
        try:
            dt_str = f"{exam.date} {exam.time}".strip()
            for fmt in ("%d/%m/%Y %H:%M", "%d/%m/%Y %I:%M %p", "%d/%m/%Y"):
                try:
                    dt = datetime.strptime(dt_str, fmt)
                    return int(dt.astimezone().timestamp())
                except ValueError:
                    continue
        except Exception:
            pass
        return None

    def get_footer_text(self, now: datetime) -> str:
        """Generate privacy-aware footer string."""
        if self.show_student_id:
            return f"AmizoneAuditor • Aryavir Singh Chauhan (A1049525002) • Synced {now.strftime('%I:%M %p')}"
        return f"AmizoneAuditor • Synced {now.strftime('%I:%M %p')}"

    def compute_change_events(
        self,
        results: List[TabAuditResult],
        courses: Optional[List[CourseRecord]] = None,
        old_fees: Optional[Dict[str, Any]] = None,
        new_fees: Optional[Dict[str, Any]] = None,
        fee_alerts: Optional[List[str]] = None,
        detected_at: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Build typed, deterministic change events using configured thresholds and aliases."""
        extracted = courses if courses is not None else self.extract_courses(results)
        return build_change_events(
            results=results,
            courses=extracted,
            aliases=self.course_aliases,
            attendance_threshold=self.attendance_threshold,
            debarment_floor=75.0,
            old_fees=old_fees,
            new_fees=new_fees,
            fee_alerts=fee_alerts,
            detected_at=detected_at,
        )

    def extract_deltas(self, results: List[TabAuditResult], courses: List[CourseRecord]) -> List[str]:
        """Extract actionable changes (internal marks, attendance, new notices) since last sync."""
        deltas: List[str] = []

        # 1. Course Internal Marks & Attendance Deltas
        for c in courses:
            if c.internal_marks is not None and c.prev_internal_marks is not None:
                diff = c.internal_marks - c.prev_internal_marks
                if abs(diff) >= 0.01:
                    sign = "▲ +" if diff > 0 else "▼ "
                    deltas.append(
                        f"• <b><code>{c.code}</code></b>: Internals updated {c.prev_internal_marks:.2f} ➔ {c.internal_marks:.2f} ({sign}{diff:.2f})"
                    )
            if c.total > 0 and c.prev_total is not None and (c.attended != c.prev_attended or c.total != c.prev_total):
                pct_diff = c.percentage - (c.prev_percentage or 0.0)
                sign = "▲ +" if pct_diff > 0 else "▼ "
                deltas.append(
                    f"• <b><code>{c.code}</code></b>: Attendance updated {c.prev_attended}/{c.prev_total} ➔ {c.attended}/{c.total} ({sign}{pct_diff:.1f}%)"
                )

        # 2. Portal Content & Notice Diffs (deduplicated & noise-filtered)
        import re as _re
        chrome_noise = {
            "amizone", "toggle sidebar", "amity university uttar pradesh, noida",
            "notices to read", "view", "syllabus", "home", "registration",
            "student detail", "student", "faculty :",
        }
        seen_notices: set[str] = set()
        for r in results:
            if not r.suppress_in_report and r.status == "CHANGED":
                tab_label = "Home" if r.tab_name.strip().lower() in ("home / dashboard", "home") else r.tab_name
                tab_added = 0
                for line in r.new_lines:
                    clean = " ".join(line.split()).strip()
                    low = clean.lower()
                    # Skip timetable sub-line fragments (Group/Sec, bare room codes, faculty+ID, bare time ranges)
                    is_tt_fragment = bool(
                        low.startswith("group/sec")
                        or low.startswith("group :")
                        or _re.match(r"^[A-Z]\d+\s*-\s*\d+[A-Z]?$", clean)
                        or _re.match(r"^(?:Dr|Prof|Mr|Ms|Mrs)\.?\s+.+\(\d{4,}\)$", clean, _re.IGNORECASE)
                        or _re.match(r"^\d{1,2}:\d{2}\s*[-–]\s*\d{1,2}:\d{2}$", clean)
                    )
                    if (
                        not clean
                        or len(clean) <= 3
                        or low in chrome_noise
                        or is_tt_fragment
                        or ContentAnalyzer.is_ignorable_diff_line(clean)
                        or low in seen_notices
                    ):
                        continue
                    seen_notices.add(low)
                    deltas.append(f"• <b>{tab_label}:</b> {clean[:90]}")
                    tab_added += 1
                    if tab_added >= 2:
                        break
                if tab_added == 0 and r.new_lines and tab_label not in ("Home",):
                    deltas.append(f"• <b>{tab_label}:</b> Tab content updated")

        return deltas

    @staticmethod
    def html_to_discord_markdown(text: str) -> str:
        """Convert Telegram-style HTML formatting (<b>, <code>, <i>, <a>) to Discord Markdown."""
        if not text:
            return ""
        import re
        # Convert <b>...</b> and <strong>...</strong> to **...**
        t = re.sub(r"</?(?:b|strong)>", "**", text)
        # Convert <code>...</code> to `...`
        t = re.sub(r"</?code>", "`", t)
        # Convert <i>...</i> and <em>...</em> to *...*
        t = re.sub(r"</?(?:i|em)>", "*", t)
        # Convert <a href="URL">TEXT</a> to [TEXT](URL)
        t = re.sub(r'<a\s+href="([^"]+)">([^<]+)</a>', r"[\2](\1)", t)
        # Strip any remaining stray HTML tags
        t = re.sub(r"<[^>]+>", "", t)
        return t

    @staticmethod
    def _escape_applescript_string(text: str) -> str:
        """Escape backslashes and double quotes for AppleScript string literals."""
        return text.replace("\\", "\\\\").replace('"', '\\"').replace("\r", "")

    def extract_courses(self, results: List[TabAuditResult]) -> List[CourseRecord]:
        """Aggregate unique courses discovered across all audited tabs, merging attendance and internal marks."""
        course_map: Dict[str, CourseRecord] = {}
        for r in results:
            for c in r.courses:
                existing = course_map.get(c.code)
                if existing is None:
                    course_map[c.code] = c
                else:
                    if existing.total == 0 and c.total > 0:
                        existing.attended = c.attended
                        existing.total = c.total
                        existing.percentage = c.percentage
                    if c.internal_marks is not None:
                        existing.internal_marks = c.internal_marks
                        existing.internal_max = c.internal_max
                    if existing.name == "Course" and c.name != "Course":
                        existing.name = c.name
                    if existing.prev_internal_marks is None and c.prev_internal_marks is not None:
                        existing.prev_internal_marks = c.prev_internal_marks
                    if existing.prev_total is None and c.prev_total is not None:
                        existing.prev_attended = c.prev_attended
                        existing.prev_total = c.prev_total
                        existing.prev_percentage = c.prev_percentage
        return list(course_map.values())

    def extract_exams(self, results: List[TabAuditResult]) -> List[ExamRecord]:
        """Aggregate and sort examination schedule records across all audited tabs."""
        import re
        code_re = re.compile(r"^[A-Z]{2,6}\d{2,4}[A-Z]?$")
        exam_map: Dict[str, ExamRecord] = {}
        for r in results:
            for e in r.exams:
                if code_re.match(e.code.strip().upper()):
                    exam_map[e.code] = e
        sorted_exams = sorted(exam_map.values(), key=lambda x: x.days_until)
        # Ensure next upcoming exam is flagged
        for e in sorted_exams:
            if e.days_until >= 0:
                e.is_next = True
                break
        return sorted_exams

    def extract_holidays(self, results: List[TabAuditResult]) -> List[HolidayRecord]:
        """Aggregate upcoming holidays from audited tabs."""
        all_holidays: List[HolidayRecord] = []
        for r in results:
            all_holidays.extend(r.holidays)
        seen = set()
        deduped = []
        for h in all_holidays:
            key = (h.name, h.date_str)
            if key not in seen:
                seen.add(key)
                deduped.append(h)
        return deduped

    def extract_schedule(self, results: List[TabAuditResult]) -> Dict[str, Any]:
        """Extract timetable schedule for today and tomorrow, with Home clean_text fallback."""
        import re as _re
        for r in results:
            if r.schedule and ((r.schedule.get("today") or {}).get("classes") or (r.schedule.get("tomorrow") or {}).get("classes")):
                return r.schedule

        now = datetime.now()
        fallback = {
            "today": {"date": now.strftime("%A, %d %b %Y"), "classes": []},
            "tomorrow": {"date": (now + timedelta(days=1)).strftime("%A, %d %b %Y"), "classes": []},
        }
        # Fallback: parse "My Classes" block from Home clean_text if widget selector missed it
        weekdays = {"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}
        month_date_re = _re.compile(r"^(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{1,2},?\s*\d{4}$", _re.IGNORECASE)
        for r in results:
            if "home" in r.tab_name.lower() and r.clean_text:
                m_blk = _re.search(r"My Classes\s*(.*?)\s*(?:My Attendance|Amity Central Library)", r.clean_text, _re.DOTALL | _re.IGNORECASE)
                if m_blk and "no events to display" not in m_blk.group(1).lower():
                    cls_lines = []
                    for ln in m_blk.group(1).splitlines():
                        s = ln.strip()
                        low = s.lower()
                        if s and len(s) < 90 and low not in weekdays and not month_date_re.match(s):
                            cls_lines.append(s)
                    if cls_lines:
                        fallback["today"]["classes"] = cls_lines
                        return fallback
        for r in results:
            if r.schedule and (r.schedule.get("today") or r.schedule.get("tomorrow")):
                return r.schedule
        return fallback

    def filter_fresh_attention_items(self, results: List[TabAuditResult]) -> List[tuple[str, str]]:
        """Filter out repetitive alerts that have already been shown previously."""
        fresh_items: List[tuple[str, str]] = []
        for r in results:
            for item in r.attention_items:
                is_low_attendance = "Low Attendance" in item
                if self.db and not is_low_attendance:
                    if self.db.is_alert_seen(item):
                        continue
                    if not self.dry_run:
                        self.db.mark_alert_seen(r.tab_name, item)

                fresh_items.append((r.tab_name, item))
        return fresh_items

    def format_plaintext_report(self, results: List[TabAuditResult]) -> str:
        """Generate a clean, readable terminal executive briefing."""
        now = datetime.now()
        now_str = now.strftime("%A, %d %b %Y • %I:%M %p")
        courses = self.extract_courses(results)
        exams = self.extract_exams(results)
        schedule = self.extract_schedule(results)
        fresh_attention = self.filter_fresh_attention_items(results)

        low_attendance_courses = [c for c in courses if 0 < c.percentage < self.attendance_threshold]
        has_urgent = len(low_attendance_courses) > 0 or len(fresh_attention) > 0

        lines = [
            "╔════════════════════════════════════════════════════════════════════════╗",
            "║                  🦅 AMIZONE ACADEMIC BRIEFING                          ║",
            "╚════════════════════════════════════════════════════════════════════════╝",
            f" Generated: {now_str}",
            "",
        ]

        # 1. Executive Summary Pill
        if has_urgent:
            lines.append(f" ⚠️  STATUS: ATTENTION REQUIRED ({len(low_attendance_courses)} Low Attendance / {len(fresh_attention)} Fresh Notices)")
        else:
            lines.append(" 🟢 STATUS: ALL CLEAR — All courses on track, no urgent items.")
        lines.append(" ────────────────────────────────────────────────────────────────────────")

        # 2. Today's & Tomorrow's Schedule
        today_date = schedule.get("today", {}).get("date", "Today")
        today_classes = schedule.get("today", {}).get("classes", [])
        tomorrow_date = schedule.get("tomorrow", {}).get("date", "Tomorrow")
        tomorrow_classes = schedule.get("tomorrow", {}).get("classes", [])

        lines.append("\n 📅 TIMETABLE AT A GLANCE:")
        lines.append(f"  • Today [{today_date}]:")
        today_grouped = group_schedule_items(
            schedule.get("today", {}).get("grouped_classes") or today_classes,
            self.course_aliases,
        )
        if today_grouped:
            for gc in today_grouped:
                lines.append(f"      📖 {format_grouped_class_line(gc)}")
        else:
            lines.append("      🎉 No classes scheduled today (Off / Study leave)")

        lines.append(f"\n  • Tomorrow [{tomorrow_date}]:")
        tom_grouped = group_schedule_items(
            schedule.get("tomorrow", {}).get("grouped_classes") or tomorrow_classes,
            self.course_aliases,
        )
        if tom_grouped:
            for gc in tom_grouped:
                lines.append(f"      📖 {format_grouped_class_line(gc)}")
        else:
            lines.append("      🎉 No classes scheduled tomorrow")
        lines.append(" ────────────────────────────────────────────────────────────────────────")

        # 3. Dynamic Examination Schedule Table (if available)
        if exams:
            lines.append("\n 📝 EXAMINATION SCHEDULE (LIVE COUNTDOWN):")
            for e in exams:
                next_tag = "👉 [NEXT EXAM]" if e.is_next else "  "
                lines.append(f"{next_tag} {e.code:<7} {e.title:<40} {e.date} ({e.time}) | {e.status} [{e.mode}]")
            lines.append(" ────────────────────────────────────────────────────────────────────────")

        # 4. Upcoming Holidays & Academic Breaks (Current Month)
        month_name = now.strftime("%B %Y")
        holidays = self.extract_holidays(results)
        curr_month_holidays = [h for h in holidays if h.is_current_month]
        lines.append(f"\n 🌴 UPCOMING HOLIDAYS & ACADEMIC BREAKS ({month_name}):")
        if curr_month_holidays:
            for h in curr_month_holidays:
                lines.append(f"   • {h.name} — {h.date_str}")
        else:
            lines.append(f"   🎉 No upcoming university holidays announced for {month_name}.")
        lines.append(" ────────────────────────────────────────────────────────────────────────")

        # 5. Attendance Overview
        if courses:
            lines.append("\n 📊 COURSE ATTENDANCE OVERVIEW:")
            for c in courses:
                status_icon = "⚠️ LOW " if 0 < c.percentage < self.attendance_threshold else ("⚪ EXMPT" if c.total == 0 else "🟢 GOOD")
                att_str = f"{c.attended}/{c.total} classes" if c.total > 0 else "N/A"
                pct_str = f"{c.percentage:>6.2f}%" if c.total > 0 else "   N/A"
                marks_str = f" | Internal: {c.internal_marks}/{c.internal_max}" if c.internal_marks is not None else ""
                lines.append(f"  [{status_icon}] {c.code:<7} {c.name:<50} {pct_str} ({att_str}){marks_str}")
            lines.append(" ────────────────────────────────────────────────────────────────────────")

        # 5. Examination & Portal Changes (Only if changes detected)
        changed_tabs = [r for r in results if not r.suppress_in_report and r.status == "CHANGED"]
        if changed_tabs:
            lines.append("\n 🚨 PORTAL CHANGES DETECTED:")
            for r in changed_tabs:
                lines.append(f"  📁 {r.tab_name}:")
                for nl in r.new_lines[:8]:
                    lines.append(f"     + {nl}")
            lines.append(" ────────────────────────────────────────────────────────────────────────")

        return "\n".join(lines)

    def format_html_report(self, results: List[TabAuditResult]) -> str:
        """Generate an executive-grade HTML briefing styled natively for Apple Notes & Web Dashboard."""
        now = datetime.now()
        date_heading = now.strftime("%A, %d %B %Y")
        time_heading = now.strftime("%I:%M %p")

        courses = self.extract_courses(results)
        exams = self.extract_exams(results)
        schedule = self.extract_schedule(results)
        fresh_attention = self.filter_fresh_attention_items(results)

        low_attendance_courses = [c for c in courses if 0 < c.percentage < self.attendance_threshold]
        has_urgent = len(low_attendance_courses) > 0 or len(fresh_attention) > 0

        # Executive Pill Styles
        if has_urgent:
            pill_bg = "#fef2f2"
            pill_border = "#f87171"
            pill_color = "#991b1b"
            pill_title = f"⚠️ ATTENTION REQUIRED ({len(low_attendance_courses)} Low Attendance / {len(fresh_attention)} Alerts)"
            pill_sub = "Review low attendance warnings or examination updates below."
        else:
            pill_bg = "#f0fdf4"
            pill_border = "#86efac"
            pill_color = "#166534"
            pill_title = "🟢 ALL CLEAR — No Action Needed Today"
            pill_sub = f"All course attendances are above your {self.attendance_threshold:.1f}% threshold. Examination and fee schedules are unchanged."

        html_out = [
            f"<div style='font-family:-apple-system,BlinkMacSystemFont,\"Segoe UI\",Roboto,sans-serif; max-width:800px; margin:0 auto; color:#1e293b; line-height:1.5;'>",
            # Header
            f"<h1 style='font-size:22px; font-weight:700; color:#0f172a; margin:0 0 4px 0;'>🎓 Amizone Academic Briefing</h1>",
            f"<p style='font-size:13px; color:#64748b; margin:0 0 16px 0;'><strong>Date:</strong> {html.escape(date_heading)} at {time_heading}</p>",
            # Top Executive Status Banner
            f"<div style='background:{pill_bg}; border:1px solid {pill_border}; border-radius:10px; padding:12px 16px; margin-bottom:20px;'>",
            f"<div style='font-size:15px; font-weight:700; color:{pill_color};'>{html.escape(pill_title)}</div>",
            f"<div style='font-size:13px; color:{pill_color}; opacity:0.9; margin-top:2px;'>{html.escape(pill_sub)}</div>",
            f"</div>",
        ]

        # Section 1: Timetable & Classes (Today & Tomorrow)
        today_date = schedule.get("today", {}).get("date", "Today")
        today_classes = schedule.get("today", {}).get("classes", [])
        tomorrow_date = schedule.get("tomorrow", {}).get("date", "Tomorrow")
        tomorrow_classes = schedule.get("tomorrow", {}).get("classes", [])

        html_out.append("<div style='background:#f8fafc; border:1px solid #e2e8f0; border-radius:10px; padding:16px; margin-bottom:20px;'>")
        html_out.append("<h2 style='font-size:16px; font-weight:600; color:#0f172a; margin:0 0 12px 0;'>📅 Class Schedule</h2>")
        
        def _render_html_day(label: str, date_txt: str, day_dict: Dict[str, Any], empty_msg: str) -> None:
            raw_list = day_dict.get("grouped_classes") or day_dict.get("classes") or []
            grouped = group_schedule_items(raw_list, self.course_aliases)
            html_out.append(f"<p style='font-size:14px; font-weight:600; color:#334155; margin:0 0 6px 0;'>• {label} ({html.escape(date_txt)}):</p>")
            if not grouped:
                html_out.append(f"<p style='font-size:13px; color:#64748b; margin:0 0 10px 14px;'>🎉 <em>{empty_msg}</em></p>")
                return
            html_out.append("<div style='display:flex; flex-direction:column; gap:8px; margin:0 0 12px 0;'>")
            for gc in grouped:
                t_rng = f"{gc['start']}–{gc['end']}" if gc.get("start") and gc.get("end") else (gc.get("start") or "")
                code = gc.get("course_code") or ""
                title = gc.get("alias") or gc.get("title") or "Class"
                title_full = f"{code} — {gc['title']}" if code and gc.get("title") and not gc["title"].upper().startswith(code.upper()) else (gc.get("title") or title)
                meta_parts = []
                if gc.get("faculty_name"):
                    meta_parts.append(html.escape(gc["faculty_name"]))
                if gc.get("room"):
                    meta_parts.append(f"<span style='background:#e2e8f0; color:#334155; padding:1px 6px; border-radius:4px; font-size:11px; font-weight:600;'>{html.escape(gc['room'])}</span>")
                if gc.get("group"):
                    meta_parts.append(f"<span style='color:#64748b; font-size:11px;'>[{html.escape(gc['group'])}]</span>")
                extra_html = f"<div style='font-size:11px; color:#64748b; margin-top:2px;'>{html.escape('; '.join(gc['extra']))}</div>" if gc.get("extra") else ""
                html_out.append(
                    "<div style='background:#ffffff; border:1px solid #e2e8f0; border-radius:8px; padding:8px 12px; font-size:13px; display:flex; gap:12px; align-items:flex-start;'>"
                    + (f"<div style='min-width:86px; font-weight:700; color:#0284c7; font-variant-numeric:tabular-nums;'>{html.escape(t_rng)}</div>" if t_rng else "")
                    + f"<div style='flex:1;'><div><strong>{html.escape(title_full)}</strong></div>"
                    + (f"<div style='color:#475569; font-size:12px; margin-top:2px;'>{' • '.join(meta_parts)}</div>" if meta_parts else "")
                    + f"{extra_html}</div></div>"
                )
            html_out.append("</div>")

        # Today
        _render_html_day("Today", today_date, schedule.get("today", {}), "No lectures scheduled today (Off / Study leave)")
        # Tomorrow
        _render_html_day("Tomorrow", tomorrow_date, schedule.get("tomorrow", {}), "No lectures scheduled tomorrow")
        html_out.append("</div>")

        # Section 2: Upcoming Holidays & Academic Breaks (Current Month)
        month_name = now.strftime("%B %Y")
        holidays = self.extract_holidays(results)
        curr_month_holidays = [h for h in holidays if h.is_current_month]
        html_out.append("<div style='background:#ffffff; border:1px solid #e2e8f0; border-radius:10px; padding:16px; margin-bottom:20px;'>")
        html_out.append(f"<h2 style='font-size:16px; font-weight:600; color:#0f172a; margin:0 0 12px 0;'>🌴 Upcoming Holidays & Academic Breaks ({html.escape(month_name)})</h2>")
        if curr_month_holidays:
            html_out.append("<ul style='margin:0 0 4px 20px; font-size:13px;'>")
            for h in curr_month_holidays:
                html_out.append(f"<li><strong>{html.escape(h.name)}</strong> — {html.escape(h.date_str)}</li>")
            html_out.append("</ul>")
        else:
            html_out.append(f"<p style='font-size:13px; color:#64748b; margin:0;'>🎉 <em>No upcoming university holidays scheduled for {html.escape(month_name)}.</em></p>")
        html_out.append("</div>")

        # Section 3: Dynamic Examination Schedule Table (with Live Countdown)
        if exams:
            html_out.append("<div style='background:#ffffff; border:1px solid #e2e8f0; border-radius:10px; padding:16px; margin-bottom:20px;'>")
            html_out.append("<h2 style='font-size:16px; font-weight:600; color:#0f172a; margin:0 0 12px 0;'>📝 Examination Schedule & Live Countdown</h2>")
            html_out.append("<table style='width:100%; border-collapse:collapse; font-size:13px;'>")
            html_out.append("<tr style='background:#f1f5f9; text-align:left; color:#475569;'>")
            html_out.append("<th style='padding:8px 10px; border-bottom:1px solid #e2e8f0;'>Course</th>")
            html_out.append("<th style='padding:8px 10px; border-bottom:1px solid #e2e8f0;'>Exam Date & Time</th>")
            html_out.append("<th style='padding:8px 10px; border-bottom:1px solid #e2e8f0;'>Mode</th>")
            html_out.append("<th style='padding:8px 10px; border-bottom:1px solid #e2e8f0;'>Countdown / Status</th>")
            html_out.append("</tr>")

            for e in exams:
                if e.is_next:
                    row_bg = "#eff6ff"
                    badge = f"<span style='background:#3b82f6; color:#ffffff; padding:2px 8px; border-radius:12px; font-weight:700;'>👉 {html.escape(e.status)} (NEXT)</span>"
                elif e.days_until < 0:
                    row_bg = "#f8fafc"
                    badge = "<span style='color:#64748b; font-weight:600;'>✅ Completed</span>"
                elif e.days_until == 0:
                    row_bg = "#fef2f2"
                    badge = "<span style='background:#dc2626; color:#ffffff; padding:2px 8px; border-radius:12px; font-weight:700;'>🔥 TODAY</span>"
                else:
                    row_bg = "#ffffff"
                    badge = f"<span style='color:#2563eb; font-weight:600;'>{html.escape(e.status)}</span>"

                time_display = f" at {e.time}" if e.time else ""
                html_out.append(f"<tr style='background:{row_bg}; border-bottom:1px solid #f1f5f9;'>")
                html_out.append(f"<td style='padding:8px 10px;'><strong>{html.escape(e.code)}</strong> — {html.escape(e.title)}</td>")
                html_out.append(f"<td style='padding:8px 10px;'>{html.escape(e.date)}{time_display}</td>")
                html_out.append(f"<td style='padding:8px 10px;'>{html.escape(e.mode)}</td>")
                html_out.append(f"<td style='padding:8px 10px;'>{badge}</td>")
                html_out.append("</tr>")

            html_out.append("</table></div>")

        # Section 3: Attendance Overview
        if courses:
            html_out.append("<div style='background:#ffffff; border:1px solid #e2e8f0; border-radius:10px; padding:16px; margin-bottom:20px;'>")
            html_out.append("<h2 style='font-size:16px; font-weight:600; color:#0f172a; margin:0 0 12px 0;'>📊 Course Attendance Overview</h2>")
            html_out.append("<table style='width:100%; border-collapse:collapse; font-size:13px;'>")
            html_out.append("<tr style='background:#f1f5f9; text-align:left; color:#475569;'>")
            html_out.append("<th style='padding:8px 10px; border-bottom:1px solid #e2e8f0;'>Course</th>")
            html_out.append("<th style='padding:8px 10px; border-bottom:1px solid #e2e8f0;'>Classes Held</th>")
            html_out.append("<th style='padding:8px 10px; border-bottom:1px solid #e2e8f0;'>Attendance %</th>")
            html_out.append("<th style='padding:8px 10px; border-bottom:1px solid #e2e8f0;'>Status</th>")
            html_out.append("</tr>")

            for c in courses:
                is_low = 0 < c.percentage < self.attendance_threshold
                row_bg = "#fff5f5" if is_low else "#ffffff"
                badge = "<span style='color:#dc2626; font-weight:700;'>⚠️ Low</span>" if is_low else "<span style='color:#16a34a; font-weight:600;'>🟢 Good</span>"
                att_classes = f"{c.attended} / {c.total}" if c.total > 0 else "N/A"
                pct_display = f"{c.percentage:.2f}%" if c.percentage > 0 else "N/A"

                html_out.append(f"<tr style='background:{row_bg}; border-bottom:1px solid #f1f5f9;'>")
                html_out.append(f"<td style='padding:8px 10px;'><strong>{html.escape(c.code)}</strong> — {html.escape(c.name)}</td>")
                html_out.append(f"<td style='padding:8px 10px;'>{att_classes}</td>")
                html_out.append(f"<td style='padding:8px 10px;'><strong>{pct_display}</strong></td>")
                html_out.append(f"<td style='padding:8px 10px;'>{badge}</td>")
                html_out.append("</tr>")

            html_out.append("</table></div>")

        # Section 4: Internal Assessment Marks
        courses_with_marks = [c for c in courses if c.internal_marks is not None]
        if courses_with_marks:
            html_out.append("<div style='background:#ffffff; border:1px solid #e2e8f0; border-radius:10px; padding:16px; margin-bottom:20px;'>")
            html_out.append("<h2 style='font-size:16px; font-weight:600; color:#0f172a; margin:0 0 12px 0;'>🎯 Internal Assessment Marks</h2>")
            html_out.append("<table style='width:100%; border-collapse:collapse; font-size:13px;'>")
            html_out.append("<tr style='background:#f1f5f9; text-align:left; color:#475569;'>")
            html_out.append("<th style='padding:8px 10px; border-bottom:1px solid #e2e8f0;'>Course</th>")
            html_out.append("<th style='padding:8px 10px; border-bottom:1px solid #e2e8f0;'>Score</th>")
            html_out.append("<th style='padding:8px 10px; border-bottom:1px solid #e2e8f0;'>Max Marks</th>")
            html_out.append("<th style='padding:8px 10px; border-bottom:1px solid #e2e8f0;'>Percentage</th>")
            html_out.append("</tr>")

            for c in courses_with_marks:
                pct_marks = f"{(c.internal_marks / c.internal_max * 100):.1f}%" if c.internal_max and c.internal_max > 0 else "N/A"
                html_out.append(f"<tr style='border-bottom:1px solid #f1f5f9;'>")
                html_out.append(f"<td style='padding:8px 10px;'><strong>{html.escape(c.code)}</strong> — {html.escape(c.name)}</td>")
                html_out.append(f"<td style='padding:8px 10px; font-weight:700;'>{c.internal_marks:.2f}</td>")
                html_out.append(f"<td style='padding:8px 10px;'>{c.internal_max:.2f}</td>")
                html_out.append(f"<td style='padding:8px 10px;'>{pct_marks}</td>")
                html_out.append("</tr>")

            html_out.append("</table></div>")

        # Section 5: Portal Changes & Alerts (typed events: attention -> info -> collapsed minor)
        change_events = self.compute_change_events(results, courses)
        attn_evs = [e for e in change_events if e.get("severity") == "attention"]
        info_evs = [e for e in change_events if e.get("severity") == "info"]
        minor_evs = [e for e in change_events if e.get("severity") == "minor"]
        changed_tabs = [r for r in results if not r.suppress_in_report and r.status == "CHANGED"]

        if attn_evs or info_evs:
            border_hex = "#f59e0b" if attn_evs else "#cbd5e1"
            title_hex = "#b45309" if attn_evs else "#0f172a"
            sum_txt = f"{len(attn_evs)} need attention" if attn_evs else f"{len(info_evs)} update{'s' if len(info_evs) != 1 else ''}"
            html_out.append(f"<div style='background:#ffffff; border:1px solid {border_hex}; border-radius:10px; padding:16px; margin-bottom:20px;'>")
            html_out.append(f"<h2 style='font-size:16px; font-weight:600; color:{title_hex}; margin:0 0 12px 0;'>🚨 Portal Updates & Changes ({html.escape(sum_txt)})</h2>")
            html_out.append("<ul style='margin:4px 0 8px 18px; padding:0; font-size:12.5px; color:#1e293b;'>")
            for ev in (attn_evs + info_evs):
                chg = str(ev.get("change") or "updated").upper()
                tag_col = "#b91c1c" if chg == "REMOVED" else ("#15803d" if chg == "NEW" else "#b45309")
                b_a = ""
                if ev.get("before") or ev.get("after"):
                    b_a = f" <span style='color:#475569;'>({html.escape(ev.get('before') or '—')} → {html.escape(ev.get('after') or '—')})</span>"
                html_out.append(
                    f"<li style='margin:4px 0;'><span style='font-size:10px;font-weight:700;color:{tag_col};border:1px solid {tag_col};border-radius:4px;padding:0 4px;margin-right:6px;'>{chg}</span>"
                    f"<strong>{html.escape(ev.get('title', ''))}</strong>: {html.escape(ev.get('detail', ''))}{b_a}</li>"
                )
            html_out.append("</ul>")
            if minor_evs:
                html_out.append(f"<details style='margin-top:8px;color:#64748b;font-size:12px;'><summary style='cursor:pointer;'>Minor page changes ({len(minor_evs)})</summary><ul style='margin:6px 0 0 18px;padding:0;'>")
                for ev in minor_evs:
                    html_out.append(f"<li>{html.escape(ev.get('tab', 'Portal'))}: {html.escape(ev.get('detail', ''))}</li>")
                html_out.append("</ul></details>")
            html_out.append("</div>")
        elif changed_tabs and not change_events:
            html_out.append("<div style='background:#ffffff; border:1px solid #fecaca; border-radius:10px; padding:16px; margin-bottom:20px;'>")
            html_out.append("<h2 style='font-size:16px; font-weight:600; color:#b91c1c; margin:0 0 12px 0;'>🚨 Portal Updates & Changes</h2>")
            grouped_html: Dict[str, List[str]] = {}
            for r in changed_tabs:
                tab_lbl = "Home" if r.tab_name.strip().lower() in ("home / dashboard", "home") else r.tab_name
                bucket = grouped_html.setdefault(tab_lbl, [])
                for nl in r.new_lines[:15]:
                    s_nl = nl.strip()
                    if s_nl and s_nl not in bucket:
                        bucket.append(s_nl)
            for tab_lbl, lines_list in grouped_html.items():
                cnt = len(lines_list)
                html_out.append(f"<div style='margin:10px 0 6px 0; font-size:14px; font-weight:600; color:#334155;'>• {html.escape(tab_lbl)} <span style='font-size:12px; color:#64748b; font-weight:500;'>({cnt} update{'s' if cnt != 1 else ''})</span></div>")
                if lines_list:
                    html_out.append("<ul style='margin:4px 0 8px 18px; padding:0; font-size:12.5px; color:#1e293b;'>")
                    for nl in lines_list:
                        low_nl = nl.lower()
                        tag = "REMOVED" if any(k in low_nl for k in ("removed", "cancelled", "dropped")) else ("NEW" if any(k in low_nl for k in ("added", "new ")) else "UPDATED")
                        tag_col = "#b91c1c" if tag == "REMOVED" else ("#15803d" if tag == "NEW" else "#b45309")
                        html_out.append(f"<li style='margin:3px 0;'><span style='font-size:10px; font-weight:700; color:{tag_col}; border:1px solid {tag_col}; border-radius:4px; padding:0 4px; margin-right:6px;'>{tag}</span>{html.escape(nl)}</li>")
                    html_out.append("</ul>")
            html_out.append("</div>")

        html_out.append("</div>")
        return "".join(html_out)

    def write_dashboard_html(self, html_content: str) -> None:
        """Write single-page interactive dashboard for browser viewing."""
        try:
            full_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Amizone Academic Dashboard</title>
    <style>
        :root {{
            color-scheme: dark light;
            --c-canvas: #0b0e14; --c-surface: #131823; --c-elevated: #1b2232;
            --c-border: rgba(255,255,255,0.10); --c-text: #f3f6fc; --c-text-sec: #9ba6bd;
        }}
        @media (prefers-color-scheme: light) {{
            :root {{
                --c-canvas: #f4f6fa; --c-surface: #ffffff; --c-elevated: #eef2f8;
                --c-border: rgba(15,23,42,0.10); --c-text: #0f172a; --c-text-sec: #475569;
            }}
        }}
        body {{
            background-color: var(--c-canvas);
            color: var(--c-text);
            font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", Roboto, sans-serif;
            margin: 0;
            padding: 32px 18px;
            -webkit-font-smoothing: antialiased;
        }}
        .cockpit-doc > div {{ color: var(--c-text) !important; max-width: 920px !important; }}
        .cockpit-doc h1, .cockpit-doc h2, .cockpit-doc h3 {{ color: var(--c-text) !important; }}
        .cockpit-doc p {{ color: var(--c-text-sec) !important; }}
        .cockpit-doc div[style*="border-radius:10px"] {{
            background: var(--c-surface) !important;
            border: 1px solid var(--c-border) !important;
            border-radius: 16px !important;
            padding: 18px !important;
        }}
        .cockpit-doc table {{ font-variant-numeric: tabular-nums; }}
        .cockpit-doc tr[style*="background:#f1f5f9"] {{ background: var(--c-elevated) !important; color: var(--c-text-sec) !important; }}
        .cockpit-doc tr[style*="background:#ffffff"], .cockpit-doc tr[style*="background:#f8fafc"] {{ background: transparent !important; color: var(--c-text) !important; }}
        .cockpit-doc tr, .cockpit-doc td, .cockpit-doc th {{ border-color: var(--c-border) !important; }}
    </style>
</head>
<body>
    <main class="cockpit-doc">
    {html_content}
    </main>
</body>
</html>"""
            self.dashboard_path.write_text(full_html, encoding="utf-8")
            logger.info(f"🌐 Live Dashboard updated: {self.dashboard_path.resolve()}")
        except Exception as e:
            logger.warning(f"Could not update dashboard.html: {e}")

    def send_macos_notification(self, title: str, subtitle: str, message: str) -> bool:
        """Trigger native macOS banner notification with sound."""
        if self.dry_run:
            logger.info(f"[DRY-RUN] Notification: {title} | {subtitle} | {message}")
            return True

        esc_title = self._escape_applescript_string(title)
        esc_subtitle = self._escape_applescript_string(subtitle)
        esc_message = self._escape_applescript_string(message)
        sound_clause = f'sound name "{self.notification_sound}"' if self.notification_sound else ""

        applescript = (
            f'display notification "{esc_message}" '
            f'with title "{esc_title}" '
            f'subtitle "{esc_subtitle}" '
            f"{sound_clause}"
        )

        try:
            res = subprocess.run(["osascript", "-e", applescript], capture_output=True, text=True, check=False)
            return res.returncode == 0
        except Exception as e:
            logger.warning(f"Notification error: {e}")
            return False

    def push_to_apple_notes(self, title: str, html_body: str) -> bool:
        """Push clean HTML note directly into Apple Notes via osascript."""
        if self.dry_run or self.no_notes:
            logger.info("[DRY-RUN / NO-NOTES] Skipping Apple Notes export.")
            return True

        esc_title = self._escape_applescript_string(title)
        esc_body = self._escape_applescript_string(html_body)
        esc_folder = self._escape_applescript_string(self.notes_folder)

        applescript = f"""
        tell application "Notes"
            set targetFolder to missing value
            try
                set targetFolder to folder "{esc_folder}"
            on error
                set targetFolder to default account
            end try

            tell targetFolder
                make new note with properties {{name:"{esc_title}", body:"{esc_body}"}}
            end tell
        end tell
        """

        try:
            res = subprocess.run(["osascript", "-e", applescript], capture_output=True, text=True, check=False)
            if res.returncode == 0:
                logger.info(f"Successfully created Apple Note: '{title}'")
                return True
            else:
                fallback_script = f"""
                tell application "Notes"
                    make new note with properties {{name:"{esc_title}", body:"{esc_body}"}}
                end tell
                """
                fallback_res = subprocess.run(["osascript", "-e", fallback_script], capture_output=True, text=True, check=False)
                return fallback_res.returncode == 0
        except Exception as e:
            logger.warning(f"Apple Notes error: {e}")
            return False

    def dispatch(self, results: List[TabAuditResult]) -> None:
        """Format executive summary, push to Apple Notes, live Dashboard, and fire macOS notifications."""
        plaintext = self.format_plaintext_report(results)
        print("\n" + plaintext + "\n")

        courses = self.extract_courses(results)
        exams = self.extract_exams(results)
        low_attendance_courses = [c for c in courses if 0 < c.percentage < self.attendance_threshold]
        fresh_attention = self.filter_fresh_attention_items(results)

        now = datetime.now()
        date_str = now.strftime("%d %b %Y, %I:%M %p")

        # Live HTML Dashboard Generation (Single-file in-place updated dashboard)
        html_report = self.format_html_report(results)
        self.write_dashboard_html(html_report)

        # Check for immediate upcoming exam
        next_exam = next((e for e in exams if e.is_next), None)

        # Check specific change categories (push macOS notifications ONLY on attention events)
        change_events = self.compute_change_events(results, courses)
        attn_events = [e for e in change_events if e.get("severity") == "attention"]
        timetable_changed = any(e.get("kind") == "timetable" for e in attn_events)
        exam_changed = any(e.get("kind") == "exam" for e in attn_events)
        is_night = now.hour >= 20 or now.hour < 5

        # Intelligent Context-Aware Notification Decision
        if timetable_changed:
            sub = "⚡ Class Schedule Rescheduled / Updated"
            msg = "Timetable changes detected on Amizone. Check your updated briefing."
            self.send_macos_notification("Amizone Academic Briefing", sub, msg)
        elif exam_changed or (next_exam and next_exam.days_until in [0, 1]):
            if next_exam and next_exam.days_until == 0:
                sub = f"🔥 TODAY: {next_exam.code} Examination!"
                msg = f"{next_exam.title} at {next_exam.time}. Good luck!"
            elif next_exam and next_exam.days_until == 1:
                sub = f"⚡ TOMORROW: {next_exam.code} Examination"
                msg = f"{next_exam.title} at {next_exam.time}. Review syllabus."
            else:
                sub = "📝 Examination Schedule / Notice Updated"
                msg = "Changes detected in examination dates or admit card portal."
            self.send_macos_notification("Amizone Academic Briefing", sub, msg)
        elif low_attendance_courses:
            sub = f"⚠️ Low Attendance in {len(low_attendance_courses)} Course(s)"
            msg = f"{low_attendance_courses[0].code} is at {low_attendance_courses[0].percentage:.1f}%. Immediate attention needed."
            self.send_macos_notification("Amizone Academic Briefing", sub, msg)
        elif fresh_attention:
            first_notice = fresh_attention[0][1]
            sub = f"🔔 Portal Alert: {len(fresh_attention)} Fresh Update(s)"
            msg = first_notice[:80] + ("..." if len(first_notice) > 80 else "")
            self.send_macos_notification("Amizone Academic Briefing", sub, msg)
        elif attn_events:
            sub = f"🔔 Attention: {len(attn_events)} Portal Update(s)"
            msg = attn_events[0].get("detail", "Check your dashboard.")[:80]
            self.send_macos_notification("Amizone Academic Briefing", sub, msg)
        else:
            # Explicitly tell the user that NOTHING changed
            next_text = f" • Next exam: {next_exam.code} in {next_exam.days_until}d" if next_exam else ""
            if is_night:
                title = "🌙 Amizone Night Briefing"
                sub = "🟢 All Clear — No Changes Tonight"
                msg = f"Tomorrow's schedule verified{next_text}. Everything quiet."
            else:
                title = "🦅 Amizone Academic Briefing"
                sub = "🟢 All Clear — No Changes"
                msg = f"Timetable & attendance verified{next_text}. All quiet."
            self.send_macos_notification(title, sub, msg)

        # Push to Apple Notes
        if not self.no_notes:
            status_text = f"⚠️ {len(low_attendance_courses)} Low Attendance" if low_attendance_courses else "🟢 All Clear"
            note_title = f"Amizone Briefing — {date_str} ({status_text})"
            self.push_to_apple_notes(note_title, html_report)

        # Push to Discord Channel via Webhook
        if self.discord_webhook and not self.dry_run:
            self.send_discord_report(results)

        # Push to Telegram via Bot API
        if self.telegram_bot_token and self.telegram_chat_id and not self.dry_run:
            self.send_telegram_report(results)

        # Update last audit timestamp in database and export sync snapshot
        if getattr(self, "db", None) and not self.dry_run:
            try:
                self.db.set_state("last_audit_time", datetime.now(timezone.utc).isoformat())
            except Exception as e:
                logger.warning(f"Could not persist last_audit_time to database: {e}")
            try:
                self.write_sync_snapshot(results)
            except Exception as e:
                logger.warning(f"Could not write sync snapshot: {e}")

    def write_sync_snapshot(self, results: List[TabAuditResult]) -> None:
        """Write lightweight, decoupled JSON snapshot representing the latest sync memory and push to cloud if enabled."""
        try:
            import json
            import urllib.request
            courses = self.extract_courses(results)
            exams = self.extract_exams(results)
            schedule = self.extract_schedule(results)
            holidays = self.extract_holidays(results)
            thresh = self.attendance_threshold
            low_att = [c for c in courses if 0 < c.percentage < thresh]
            next_exam = next((e for e in exams if e.is_next), None)

            dash_path = getattr(self, "dashboard_path", None)
            target_path = Path(dash_path).parent / "sync_snapshot.json" if dash_path else Path("sync_snapshot.json")

            old_snapshot: Dict[str, Any] = {}
            if target_path.exists():
                try:
                    with open(target_path, "r", encoding="utf-8") as f:
                        old_snapshot = json.load(f)
                except Exception:
                    pass

            old_courses_map = {c.get("course_code"): c for c in old_snapshot.get("courses", []) if c.get("course_code")}
            courses_dicts = []
            if courses:
                for c in courses:
                    c_dict = {
                        "course_code": c.code,
                        "course_name": c.name,
                        "attended": c.attended,
                        "total": c.total,
                        "percentage": c.percentage,
                        "internal_marks": c.internal_marks,
                        "internal_max": c.internal_max,
                    }
                    if c.internal_marks is None and c.code in old_courses_map:
                        old_c = old_courses_map[c.code]
                        c_dict["internal_marks"] = old_c.get("internal_marks")
                        c_dict["internal_max"] = old_c.get("internal_max")
                    courses_dicts.append(c_dict)
            elif old_snapshot.get("courses"):
                courses_dicts = old_snapshot.get("courses", [])

            exams_dicts = []
            if exams:
                for e in exams:
                    exams_dicts.append({
                        "code": e.code,
                        "title": e.title,
                        "date": e.date,
                        "time": e.time,
                        "seating": e.seating,
                        "status": e.status,
                        "days_until": e.days_until,
                        "mode": e.mode,
                    })
            elif old_snapshot.get("exams"):
                exams_dicts = old_snapshot.get("exams", [])

            if exams and next_exam:
                next_exam_dict = {
                    "code": next_exam.code,
                    "title": next_exam.title,
                    "date": next_exam.date,
                    "time": next_exam.time,
                    "seating": next_exam.seating,
                    "status": next_exam.status,
                    "days_until": next_exam.days_until,
                }
            else:
                next_exam_dict = old_snapshot.get("next_exam")

            now_iso = datetime.now(timezone.utc).isoformat()
            import re as _re

            # Fees extraction + change/alert tracking
            fee_tabs = [r for r in results if "fee" in r.tab_name.lower()]
            home_tabs = [r for r in results if "home" in r.tab_name.lower()]
            old_fees = old_snapshot.get("fees") or {}
            fee_alerts: List[str] = []
            fee_changes: List[str] = []
            for ft in fee_tabs:
                fee_alerts.extend(ft.attention_items or [])
                if ft.status == "CHANGED" and ft.new_lines:
                    for nl in ft.new_lines[:5]:
                        cl = nl.strip()
                        if cl and len(cl) > 3 and not ContentAnalyzer.is_ignorable_diff_line(cl):
                            fee_changes.append(cl[:120])

            # Also check Home strip for "No Fee Due" vs unexpected fee due text
            home_text = "\n".join(ht.clean_text for ht in home_tabs if ht.clean_text)
            has_home_no_due = "no fee due" in home_text.lower()

            if fee_tabs:
                has_fee_alert = bool(fee_alerts or fee_changes)
                if fee_alerts:
                    fee_status_str = "⚠️ Fee Due / Alert"
                    fee_balance = "Check Amizone Fee Bill"
                elif fee_changes:
                    fee_status_str = "🔔 Fee Details Updated"
                    fee_balance = old_fees.get("balance", "₹0.00 (All Dues Cleared)")
                else:
                    fee_status_str = "No Fee Due ✅"
                    fee_balance = "₹0.00 (All Dues Cleared)"

                combined_fee_alerts = list(dict.fromkeys([
                    _re.sub(r"<[^>]+>", "", a).strip()
                    for a in (fee_alerts + fee_changes)
                    if a and a.strip()
                ]))[:6]
                prev_fee_changed = old_fees.get("last_changed")
                fees_dict = {
                    "status": fee_status_str,
                    "balance": fee_balance,
                    "registration": old_fees.get("registration", "Semester 3 (Paid & Approved)"),
                    "has_alert": has_fee_alert,
                    "alerts": combined_fee_alerts,
                    "last_changed": now_iso if has_fee_alert else prev_fee_changed,
                }
            elif old_fees:
                fees_dict = dict(old_fees)
                if has_home_no_due and not fees_dict.get("has_alert"):
                    fees_dict["status"] = "No Fee Due ✅"
            else:
                fees_dict = {
                    "status": "No Fee Due ✅",
                    "balance": "₹0.00 (All Dues Cleared)",
                    "registration": "Semester 3 (Paid & Approved)",
                    "has_alert": False,
                    "alerts": [],
                    "last_changed": None,
                }

            # Detect if fee status itself changed vs previous snapshot
            if old_fees and old_fees.get("status") and fees_dict.get("status") != old_fees.get("status"):
                fees_dict["has_alert"] = True
                fees_dict["last_changed"] = now_iso
                msg = f"Fee status changed: {old_fees.get('status')} → {fees_dict.get('status')}"
                if msg not in fees_dict.get("alerts", []):
                    fees_dict.setdefault("alerts", []).insert(0, msg)

            # Aggregate recent changes & portal alerts for widget alert banner
            deltas_raw = self.extract_deltas(results, courses)
            clean_changes = []
            for d in deltas_raw:
                txt = _re.sub(r"<[^>]+>", "", d).lstrip("• ").strip()
                if txt and txt not in clean_changes:
                    clean_changes.append(txt)
            for fa in fee_alerts:
                txt = _re.sub(r"<[^>]+>", "", fa).strip()
                if txt and txt not in clean_changes:
                    clean_changes.append(txt)

            # Build typed, deterministic change_events (keeping recent_changes unchanged)
            change_events = self.compute_change_events(
                results,
                courses,
                old_fees=old_fees,
                new_fees=fees_dict,
                fee_alerts=fee_alerts,
                detected_at=now_iso,
            )

            if clean_changes:
                recent_changes = {"timestamp": now_iso, "items": clean_changes[:8]}
            else:
                old_rc = old_snapshot.get("recent_changes") or {}
                keep_old = False
                if old_rc.get("items") and old_rc.get("timestamp"):
                    try:
                        rc_dt = datetime.fromisoformat(old_rc["timestamp"])
                        if rc_dt.tzinfo is None:
                            rc_dt = rc_dt.replace(tzinfo=timezone.utc)
                        keep_old = (datetime.now(timezone.utc) - rc_dt).total_seconds() < 86400
                    except Exception:
                        keep_old = False
                recent_changes = old_rc if keep_old else {"timestamp": None, "items": []}

            if not change_events:
                old_ev = old_snapshot.get("change_events") or []
                if old_ev:
                    try:
                        ev_ts = old_ev[0].get("detected_at") or old_snapshot.get("timestamp")
                        if ev_ts:
                            ev_dt = datetime.fromisoformat(ev_ts)
                            if ev_dt.tzinfo is None:
                                ev_dt = ev_dt.replace(tzinfo=timezone.utc)
                            if (datetime.now(timezone.utc) - ev_dt).total_seconds() < 86400:
                                change_events = old_ev
                    except Exception:
                        pass

            calendar_scanned = any("calendar" in r.tab_name.lower() for r in results)
            if calendar_scanned or holidays:
                holidays_dicts = [
                    {
                        "name": h.name,
                        "date": h.date_str,
                        "is_current_month": h.is_current_month,
                    }
                    for h in holidays
                ]
            else:
                holidays_dicts = old_snapshot.get("holidays", [])

            base_schedule = schedule if schedule.get("today", {}).get("classes") or schedule.get("tomorrow", {}).get("classes") else old_snapshot.get("schedule", schedule)
            sched_with_grouped: Dict[str, Any] = {}
            for dk in ("today", "tomorrow"):
                day_src = dict((base_schedule or {}).get(dk) or {})
                flat_cls = list(day_src.get("classes") or [])
                day_src["grouped_classes"] = group_schedule_items(
                    day_src.get("grouped_classes") if day_src.get("grouped_classes") is not None else flat_cls,
                    self.course_aliases,
                )
                sched_with_grouped[dk] = day_src

            snapshot = {
                "timestamp": now_iso,
                "status": "ATTENTION REQUIRED" if (low_att or fees_dict.get("has_alert")) else "ALL CLEAR",
                "courses_count": len(courses_dicts),
                "low_attendance_count": len([c for c in courses_dicts if 0 < (c.get("percentage") or 0.0) < thresh]),
                "thresholds": {
                    "attendance": thresh,
                    "green": self.green_threshold,
                },
                "courses": courses_dicts,
                "schedule": sched_with_grouped,
                "holidays": holidays_dicts,
                "exams": exams_dicts,
                "next_exam": next_exam_dict,
                "fees": fees_dict,
                "recent_changes": recent_changes,
                "change_events": change_events,
                "course_aliases": self.course_aliases,
            }
            dash_path = getattr(self, "dashboard_path", None)
            target_path = Path(dash_path).parent / "sync_snapshot.json" if dash_path else Path("sync_snapshot.json")
            with open(target_path, "w", encoding="utf-8") as f:
                json.dump(snapshot, f, indent=2)

            # Auto-push to Cloud Bot if URL configured
            if getattr(self, "cloud_sync_url", None) and not self.dry_run:
                try:
                    headers = {"Content-Type": "application/json", "User-Agent": "AmizoneMacPusher/3.0"}
                    if getattr(self, "cloud_sync_secret", None):
                        headers["X-Sync-Secret"] = str(self.cloud_sync_secret)
                    req = urllib.request.Request(
                        self.cloud_sync_url,
                        data=json.dumps(snapshot).encode("utf-8"),
                        headers=headers,
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=10) as resp:
                        if resp.status == 200:
                            logger.info("Cloud sync: Successfully pushed snapshot to 24/7 cloud bot.")
                except Exception as ex:
                    logger.warning(f"Cloud sync push failed (bot will use previous memory): {ex}")
        except Exception as e:
            logger.debug(f"Failed to write sync snapshot: {e}")

    def send_discord_report(self, results: List[TabAuditResult]) -> bool:
        """Send rich v3 embed dashboard to Discord channel via webhook with in-place editing."""
        if not self.discord_webhook:
            return False

        try:
            import json
            import urllib.request

            courses = self.extract_courses(results)
            exams = self.extract_exams(results)
            schedule = self.extract_schedule(results)
            deltas = self.extract_deltas(results, courses)
            low_attendance = [c for c in courses if 0 < c.percentage < self.attendance_threshold]
            has_urgent = any(r.is_urgent for r in results)
            next_exam = next((e for e in exams if e.is_next), None)
            is_all_clear = not deltas and not low_attendance and not has_urgent and not (next_exam and next_exam.days_until in [0, 1])

            now = datetime.now()

            # Determine embed color and status description
            if low_attendance or has_urgent or (next_exam and next_exam.days_until in [0, 1]):
                color = 0xE74C3C  # Red for Urgent / Low Attendance / Exam today
                if low_attendance:
                    status_desc = f"⚠️ **ATTENTION REQUIRED**: Low attendance detected in {len(low_attendance)} subject(s)."
                else:
                    status_desc = "⚠️ **ATTENTION REQUIRED**: Immediate examination or portal alert."
            elif deltas:
                color = 0xF39C12  # Amber for new diffs/notices/marks changes
                status_desc = f"🆕 **PORTAL UPDATES DETECTED**: {len(deltas)} change(s) found since last sync."
            else:
                color = 0x2ECC71  # Green for All Clear
                status_desc = "🟢 **All clear • No changes detected since last sync**"

            fields = []

            # 1. Changes Field (Top-level if any changes exist)
            if deltas:
                discord_deltas = [self.html_to_discord_markdown(d) for d in deltas]
                fields.append({
                    "name": "🆕 Changes Since Last Sync",
                    "value": "\n".join(discord_deltas)[:1024],
                    "inline": False,
                })

            # 2. Schedule Field (Collapsed if no classes both days)
            today_date = schedule.get("today", {}).get("date", "Today")
            today_classes = schedule.get("today", {}).get("classes", [])
            tomorrow_date = schedule.get("tomorrow", {}).get("date", "Tomorrow")
            tomorrow_classes = schedule.get("tomorrow", {}).get("classes", [])

            pending_classes = self.extract_pending_classes(schedule, courses)
            if not today_classes and not tomorrow_classes:
                fields.append({
                    "name": "📅 Schedule",
                    "value": "No classes today or tomorrow",
                    "inline": False,
                })
            else:
                sched_lines = []
                if today_classes:
                    sched_lines.append(f"**Today ({today_date}):**\n" + "\n".join([f"• {c}" for c in today_classes]))
                    if pending_classes:
                        sched_lines.append(f"⏳ *Pending Faculty Upload: {', '.join(pending_classes)}*")
                else:
                    sched_lines.append(f"**Today ({today_date}):** 🎉 *No classes*")

                if tomorrow_classes:
                    sched_lines.append(f"**Tomorrow ({tomorrow_date}):**\n" + "\n".join([f"• {c}" for c in tomorrow_classes]))
                else:
                    sched_lines.append(f"**Tomorrow ({tomorrow_date}):** 🎉 *No classes*")

                fields.append({
                    "name": "📅 Schedule",
                    "value": "\n".join(sched_lines)[:1024],
                    "inline": False,
                })

            # 3. Upcoming Exams Field (with Unix relative timestamps & target scores)
            upcoming_exams = [e for e in exams if e.days_until >= 0 and "completed" not in e.status.lower()]
            completed_exams = [e for e in exams if e.days_until < 0 or "completed" in e.status.lower()]

            if upcoming_exams or completed_exams:
                exam_lines = []
                for i, e in enumerate(upcoming_exams):
                    alias = self.get_course_alias(e.code)
                    ts = self.get_exam_unix_timestamp(e)
                    ts_str = f"<t:{ts}:f> (<t:{ts}:R>)" if ts else f"{e.date} at {e.time} ({e.status})"
                    prefix = "👉 " if i == 0 else "•  "
                    line = f"{prefix}**{alias}** ({e.code}) — {e.title}\n   {ts_str}"
                    if e.seating:
                        line += f"\n   📍 *Seating: {e.seating}*"
                    if i == 0:
                        matched_c = next((c for c in courses if c.code == e.code), None)
                        if matched_c:
                            targets = matched_c.calculate_targets()
                            if targets:
                                tgt_str = " • ".join([f"**{g}**: {int(v) if v.is_integer() else v}" for g, v in targets.items() if v is not None])
                                line += f"\n   🎯 *Targets:* {tgt_str}"
                    exam_lines.append(line)

                exam_title = f"📝 Upcoming Exams ({len(completed_exams)} completed)" if completed_exams else "📝 Upcoming Exams"
                fields.append({
                    "name": exam_title,
                    "value": "\n".join(exam_lines)[:1024] if exam_lines else "🎉 *All examinations completed!*",
                    "inline": False,
                })

            # 4. Attendance Full-Width Monospace Code Block
            if courses:
                classroom_courses = [c for c in courses if c.total > 0]
                exempt_courses = [c for c in courses if c.total == 0]
                min_pct = min([c.percentage for c in classroom_courses], default=100.0)
                att_header = f"📊 Attendance (All Safe • Min {min_pct:.1f}%)" if min_pct >= self.attendance_threshold else f"⚠️ Attendance ({len(low_attendance)} Low)"

                sorted_att = sorted(classroom_courses, key=lambda x: x.percentage, reverse=True) + exempt_courses
                att_rows = [
                    "Course    Attend  Frac   Safe",
                    "─────────────────────────────",
                ]
                for c in sorted_att:
                    alias = self.get_course_alias(c.code)[:8]
                    skips = self.compute_safe_skips(c.attended, c.total, short=False, target_pct=self.attendance_threshold)
                    if c.total == 0:
                        pct_str = " N/A "
                        frac_str = "0/0"
                    else:
                        pct_str = f"{c.percentage:>5.1f}%"
                        frac_str = f"{c.attended:>2}/{c.total:<2}"
                    att_rows.append(f"{alias:<8} {pct_str} {frac_str:>5}  {skips}")

                fields.append({
                    "name": att_header,
                    "value": ("```\n" + "\n".join(att_rows))[:1010] + "\n```",
                    "inline": False,
                })

            # 5. Internal Marks Full-Width Monospace Code Block
            courses_with_marks = [c for c in courses if c.internal_marks is not None]
            if courses_with_marks:
                total_obtained = sum(c.internal_marks for c in courses_with_marks)
                total_max = sum(c.internal_max for c in courses_with_marks if c.internal_max)
                avg_pct = (total_obtained / total_max * 100) if total_max > 0 else 0.0

                sorted_marks = sorted(
                    courses_with_marks,
                    key=lambda x: ((x.internal_marks or 0.0) / (x.internal_max or 1.0)),
                    reverse=True,
                )
                marks_rows = [
                    "Course     Marks / Max   Score%",
                    "───────────────────────────────",
                ]
                for c in sorted_marks:
                    alias = self.get_course_alias(c.code)[:8]
                    m_max = c.internal_max or 1.0
                    m_pct = (c.internal_marks / m_max) * 100
                    max_int = int(m_max) if m_max.is_integer() else f"{m_max:.1f}"
                    marks_rows.append(f"{alias:<8}  {c.internal_marks:>5.2f} / {max_int:<2}  {m_pct:>5.1f}%")

                fields.append({
                    "name": f"🎯 Internals ({avg_pct:.1f}% Avg • {total_obtained:.1f}/{total_max:.0f})",
                    "value": ("```\n" + "\n".join(marks_rows))[:1010] + "\n```",
                    "inline": False,
                })

            footer_text = self.get_footer_text(now)
            audit_strip = self.get_audit_strip(results)
            embed = {
                "title": f"🎓 Amizone Dashboard — {now.strftime('%a, %d %b')}",
                "description": status_desc,
                "color": color,
                "fields": fields,
                "footer": {
                    "text": f"{footer_text} • {audit_strip}",
                },
                "timestamp": now.astimezone().isoformat(),
            }

            payload = {
                "username": "Amizone Auditor",
                "avatar_url": "https://upload.wikimedia.org/wikipedia/en/thumb/e/e4/Amity_University_logo.png/220px-Amity_University_logo.png",
                "embeds": [embed],
            }

            # In-Place Dashboard Update (Mode A)
            dispatched = False
            stored_msg_id = self.db.get_state("discord_dashboard_msg_id") if self.db else None

            if self.edit_in_place and stored_msg_id:
                try:
                    patch_url = f"{self.discord_webhook}/messages/{stored_msg_id}"
                    req = urllib.request.Request(
                        patch_url,
                        data=json.dumps(payload).encode("utf-8"),
                        headers={"Content-Type": "application/json", "User-Agent": "AmizoneAuditor/3.0"},
                        method="PATCH",
                    )
                    with urllib.request.urlopen(req, timeout=10) as resp:
                        if resp.status in (200, 204):
                            logger.info(f"Successfully updated live Discord dashboard message in-place ({stored_msg_id}).")
                            dispatched = True
                except Exception as patch_err:
                    logger.debug(f"Could not patch existing Discord dashboard message ({patch_err}). Re-posting...")

            if not dispatched:
                post_url = f"{self.discord_webhook}?wait=true"
                req = urllib.request.Request(
                    post_url,
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json", "User-Agent": "AmizoneAuditor/3.0"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=10) as resp:
                    if resp.status in (200, 204):
                        dispatched = True
                        try:
                            raw_resp = resp.read()
                            if isinstance(raw_resp, bytes):
                                raw_resp = raw_resp.decode("utf-8")
                            if isinstance(raw_resp, str) and raw_resp.strip():
                                res_data = json.loads(raw_resp)
                                new_id = res_data.get("id")
                                if new_id and self.db:
                                    self.db.set_state("discord_dashboard_msg_id", str(new_id))
                        except Exception as e:
                            logger.debug(f"Could not parse Discord response id: {e}")
                        logger.info("Successfully published new live Discord dashboard message.")

            # Separate Event Push Alert (Mode B): send ONLY for attention events
            push_events = self.compute_change_events(results, courses)
            attention_deltas = format_attention_push_lines(push_events)
            if attention_deltas and self.ping_everyone:
                self.send_discord_change_alert(attention_deltas)

            return dispatched

        except Exception as e:
            logger.warning(f"Failed to dispatch to Discord webhook: {e}")
            return False

    def send_discord_change_alert(self, deltas: List[str]) -> bool:
        """Send an urgent push alert to Discord channel with @everyone mention on detected diffs."""
        if not deltas or not self.discord_webhook or self.dry_run:
            return False

        try:
            import json
            import urllib.request
            now = datetime.now()

            discord_deltas = [self.html_to_discord_markdown(d) for d in deltas]
            desc = "\n".join(discord_deltas) if discord_deltas else "Academic status or examination alert requires your immediate attention."
            embed = {
                "title": f"🚨 AMIZONE UPDATE DETECTED ({len(deltas)} change(s))",
                "description": desc[:2048] + "\n\n🔗 [Open Amizone Portal](https://s.amizone.net/)",
                "color": 0xE74C3C,  # Red
                "footer": {"text": f"Amizone Health Alert • {now.strftime('%I:%M %p')}"},
                "timestamp": now.astimezone().isoformat(),
            }
            payload = {
                "username": "Amizone Auditor",
                "avatar_url": "https://upload.wikimedia.org/wikipedia/en/thumb/e/e4/Amity_University_logo.png/220px-Amity_University_logo.png",
                "content": "@everyone 🚨 **Amizone Portal Update Detected!**",
                "embeds": [embed],
            }
            req = urllib.request.Request(
                self.discord_webhook,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "User-Agent": "AmizoneAuditor/3.0"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status in (200, 204)
        except Exception as e:
            logger.warning(f"Failed to dispatch change alert to Discord: {e}")
            return False

    def send_discord_status_alert(
        self,
        is_online: bool,
        status_code: int,
        status_message: str,
        latency_ms: float = 0.0,
        next_retry_str: Optional[str] = None,
    ) -> bool:
        """Send Amizone server health alert to Discord."""
        webhook = self.status_webhook or self.discord_webhook
        if not webhook or self.dry_run:
            return False

        try:
            import json
            import urllib.request
            now = datetime.now()

            if is_online:
                color = 0x10b981  # Green
                title = "🟢 Amizone Portal Back Online!"
                desc = f"Amizone (s.amizone.net) is healthy and responding normally (`HTTP {status_code}`)."
            else:
                color = 0xef4444  # Red
                title = "⚠️ Amizone Server Down / Unreachable"
                desc = f"Amizone (s.amizone.net) is currently unreachable or returning server errors (`{status_message}`)."

            fields = [
                {"name": "📡 Health Status", "value": f"**{status_message}** (Latency: {latency_ms}ms)", "inline": True},
            ]
            if not is_online and next_retry_str:
                fields.append({"name": "⏳ Auto-Recovery Action", "value": f"Crawl paused. Retrying automatically at **{next_retry_str}** (in 30 mins).", "inline": False})
            elif is_online:
                fields.append({"name": "🚀 Action", "value": "Resuming scheduled academic audit routine.", "inline": False})

            embed = {
                "title": title,
                "description": desc,
                "color": color,
                "fields": fields,
                "footer": {"text": f"Amizone Health Monitor • Probed at {now.strftime('%I:%M:%S %p')}"},
                "timestamp": now.astimezone().isoformat(),
            }

            payload = {
                "username": "Amizone Status Monitor",
                "avatar_url": "https://upload.wikimedia.org/wikipedia/en/thumb/e/e4/Amity_University_logo.png/220px-Amity_University_logo.png",
                "embeds": [embed],
            }
            if not is_online and self.ping_everyone:
                payload["content"] = "@everyone ⚠️ **Amizone Portal is Down**"

            req = urllib.request.Request(
                webhook,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "User-Agent": "AmizoneAuditor/2.0"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status in (200, 204)
        except Exception as e:
            logger.warning(f"Failed to dispatch status alert to Discord: {e}")
            return False

    def extract_pending_classes(self, schedule: Dict[str, Any], courses: List[CourseRecord]) -> List[str]:
        """Identify scheduled classes for today whose attendance has not yet been marked on portal."""
        today_classes = schedule.get("today", {}).get("classes", [])
        if not today_classes or not courses:
            return []
        course_map = {c.code.upper(): c for c in courses}
        for c in courses:
            alias = self.get_course_alias(c.code).upper()
            course_map[alias] = c

        pending = []
        for cls in today_classes:
            cls_upper = cls.upper()
            matched = None
            for key, c in course_map.items():
                if key in cls_upper:
                    matched = c
                    break
            if matched and matched.prev_total is not None and matched.total == matched.prev_total:
                alias = self.get_course_alias(matched.code)
                pending.append(alias)
        return list(dict.fromkeys(pending))

    def format_telegram_report(self, results: List[TabAuditResult]) -> str:
        """Format an executive-grade v3 academic dashboard for Telegram in HTML (<= 25 char width)."""
        import html
        now = datetime.now()

        courses = self.extract_courses(results)
        exams = self.extract_exams(results)
        schedule = self.extract_schedule(results)
        deltas = self.extract_deltas(results, courses)
        low_attendance = [c for c in courses if 0 < c.percentage < 78.0]
        has_urgent = any(r.is_urgent for r in results)
        next_exam = next((e for e in exams if e.is_next), None)
        is_all_clear = not deltas and not low_attendance and not has_urgent and not (next_exam and next_exam.days_until in [0, 1])

        lines = [
            "<b>🎓 AMIZONE DASHBOARD</b>",
        ]

        if is_all_clear:
            lines.append(f"<b>🟢 ALL CLEAR</b> • Synced {now.strftime('%I:%M %p')}")
        elif low_attendance:
            lines.append(f"<b>⚠️ ATTENTION REQUIRED</b> • Synced {now.strftime('%I:%M %p')}")
            for c in low_attendance:
                alias = self.get_course_alias(c.code)
                lines.append(f"• <b><code>{alias}</code></b>: Attendance at <b>{c.percentage:.1f}%</b> (< {self.attendance_threshold:g}%)")
        else:
            lines.append(f"<b>🆕 PORTAL UPDATES</b> • Synced {now.strftime('%I:%M %p')}")
            for d in deltas[:3]:
                lines.append(d)
        lines.append("")

        # Section 1: Schedule (Collapsed if empty)
        today_date = schedule.get("today", {}).get("date", "Today")
        today_classes = schedule.get("today", {}).get("classes", [])
        tomorrow_date = schedule.get("tomorrow", {}).get("date", "Tomorrow")
        tomorrow_classes = schedule.get("tomorrow", {}).get("classes", [])

        pending_classes = self.extract_pending_classes(schedule, courses)
        lines.append("<b>📅 SCHEDULE</b>")
        if not today_classes and not tomorrow_classes:
            lines.append("No classes today or tomorrow")
        else:
            if today_classes:
                lines.append(f"• <b>Today ({html.escape(today_date)}):</b>")
                for cls in today_classes:
                    lines.append(f"  📖 {html.escape(cls)}")
                if pending_classes:
                    lines.append(f"  ⏳ <i>Pending upload: {', '.join(pending_classes)}</i>")
            else:
                lines.append("• <b>Today:</b> <i>No classes</i>")

            if tomorrow_classes:
                lines.append(f"• <b>Tomorrow ({html.escape(tomorrow_date)}):</b>")
                for cls in tomorrow_classes:
                    lines.append(f"  📖 {html.escape(cls)}")
            else:
                lines.append("• <b>Tomorrow:</b> <i>No classes</i>")
        lines.append("")

        # Section 2: Examination Schedule
        upcoming_exams = [e for e in exams if e.days_until >= 0 and "completed" not in e.status.lower()]
        completed_exams = [e for e in exams if e.days_until < 0 or "completed" in e.status.lower()]

        if upcoming_exams or completed_exams:
            comp_txt = f" <i>({len(completed_exams)} done)</i>" if completed_exams else ""
            lines.append(f"<b>📝 UPCOMING EXAMS</b>{comp_txt}")
            for i, e in enumerate(upcoming_exams):
                alias = self.get_course_alias(e.code)
                countdown = f"{e.days_until}d" if e.days_until > 1 else ("TOMORROW" if e.days_until == 1 else "TODAY")
                prefix = "👉 " if i == 0 else "•  "
                try:
                    dt = datetime.strptime(e.date, "%d/%m/%Y")
                    day_str = dt.strftime("%a, %d %b")
                except Exception:
                    day_str = e.date
                time_part = f" • {e.time}" if e.time else ""
                lines.append(f"{prefix}<b>{alias}</b> — {day_str}{time_part} <i>({countdown})</i>")
                if e.seating:
                    lines.append(f"   📍 <i>Seating: {html.escape(e.seating)}</i>")
                if i == 0:
                    matched_c = next((c for c in courses if c.code == e.code), None)
                    if matched_c:
                        targets = matched_c.calculate_targets()
                        if targets:
                            tgt_items = [f"{g}: {int(v) if v.is_integer() else v}" for g, v in targets.items() if v is not None]
                            if tgt_items:
                                lines.append(f"   🎯 <i>Targets: {' • '.join(tgt_items)}</i>")
            lines.append("")

        # Section 3: Attendance (Strictly <= 25 chars per row)
        if courses:
            classroom = [c for c in courses if c.total > 0]
            exempt = [c for c in courses if c.total == 0]
            min_pct = min([c.percentage for c in classroom], default=100.0)
            status_tag = "All safe" if min_pct >= self.attendance_threshold else f"⚠️ {len(low_attendance)} low"

            lines.append(f"<b>📊 ATTENDANCE</b> <i>(Min {min_pct:.1f}% • {status_tag})</i>")
            sorted_courses = sorted(classroom, key=lambda x: x.percentage, reverse=True) + exempt

            table_rows = []
            for c in sorted_courses:
                alias = self.get_course_alias(c.code)[:8]
                if c.total == 0:
                    pct_str = " N/A "
                    frac_str = "0/0"
                else:
                    pct_str = f"{c.percentage:>4.1f}%" if c.percentage < 100 else "100%"
                    frac_str = f"{c.attended}/{c.total}"
                skips = self.compute_safe_skips(c.attended, c.total, short=True, target_pct=self.attendance_threshold)
                table_rows.append(f"{alias:<8} {pct_str:>5} {frac_str:>5} {skips:>4}")

            lines.append("<blockquote expandable><code>" + "\n".join(table_rows) + "</code></blockquote>")
            lines.append("")

        # Section 4: Internals (Strictly <= 24 chars per row)
        courses_with_marks = [c for c in courses if c.internal_marks is not None]
        if courses_with_marks:
            total_obtained = sum(c.internal_marks for c in courses_with_marks)
            total_max = sum(c.internal_max for c in courses_with_marks if c.internal_max)
            avg_pct = (total_obtained / total_max * 100) if total_max > 0 else 0.0

            lines.append(f"<b>🎯 INTERNALS</b> <i>(Avg {avg_pct:.1f}% • {total_obtained:.1f}/{total_max:.0f})</i>")
            sorted_marks = sorted(
                courses_with_marks,
                key=lambda x: ((x.internal_marks or 0.0) / (x.internal_max or 1.0)),
                reverse=True,
            )

            marks_rows = []
            for c in sorted_marks:
                alias = self.get_course_alias(c.code)[:8]
                m_max = c.internal_max or 1.0
                m_pct = (c.internal_marks / m_max) * 100
                max_int = int(m_max) if m_max.is_integer() else f"{m_max:.1f}"
                marks_frac = f"{c.internal_marks:.1f}/{max_int}"
                marks_rows.append(f"{alias:<8} {marks_frac:>8} {m_pct:>5.1f}%")

            lines.append("<blockquote expandable><code>" + "\n".join(marks_rows) + "</code></blockquote>")
            lines.append("")

        # Section 5: Audit Health Strip
        audit_strip = self.get_audit_strip(results)
        lines.append(f"<i>{audit_strip}</i>")

        return "\n".join(lines)

    def send_telegram_report(self, results: List[TabAuditResult]) -> bool:
        """Send formatted v3 academic dashboard to Telegram via Bot API with in-place editing."""
        if not self.telegram_bot_token or not self.telegram_chat_id or self.dry_run:
            return False

        try:
            import json
            import urllib.request

            courses = self.extract_courses(results)
            exams = self.extract_exams(results)
            deltas = self.extract_deltas(results, courses)
            low_attendance = [c for c in courses if 0 < c.percentage < self.attendance_threshold]
            has_urgent = any(r.is_urgent for r in results)
            next_exam = next((e for e in exams if e.is_next), None)
            is_all_clear = not deltas and not low_attendance and not has_urgent and not (next_exam and next_exam.days_until in [0, 1])

            text = self.format_telegram_report(results)
            stored_msg_id = self.db.get_state("telegram_dashboard_msg_id") if self.db else None
            dispatched = False
            dash_buttons = {
                "inline_keyboard": [
                    [
                        {"text": "📊 Status", "callback_data": "cmd_status"},
                        {"text": "📅 Schedule", "callback_data": "cmd_schedule"},
                        {"text": "📝 Exams", "callback_data": "cmd_exam"},
                    ],
                    [
                        {"text": "🎯 Targets", "callback_data": "cmd_targets"},
                        {"text": "🔮 Predict", "callback_data": "cmd_predict"},
                        {"text": "⚡ Quick Scan", "callback_data": "cmd_quick"},
                    ],
                ]
            }

            # In-Place Dashboard Edit (Mode A)
            if self.edit_in_place and stored_msg_id:
                try:
                    edit_url = f"https://api.telegram.org/bot{self.telegram_bot_token}/editMessageText"
                    payload = {
                        "chat_id": str(self.telegram_chat_id),
                        "message_id": int(stored_msg_id),
                        "text": text,
                        "parse_mode": "HTML",
                        "disable_web_page_preview": True,
                        "reply_markup": dash_buttons,
                    }
                    req = urllib.request.Request(
                        edit_url,
                        data=json.dumps(payload).encode("utf-8"),
                        headers={"Content-Type": "application/json", "User-Agent": "AmizoneAuditor/3.0"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=12) as resp:
                        if resp.status in (200, 204):
                            logger.info(f"Successfully edited live Telegram dashboard message in-place ({stored_msg_id}).")
                            dispatched = True
                except Exception as edit_err:
                    err_msg = str(edit_err).lower()
                    if "not modified" in err_msg:
                        logger.info("Telegram dashboard content is identical (not modified).")
                        dispatched = True
                    else:
                        logger.debug(f"Could not edit Telegram message ({edit_err}). Re-sending...")

            if not dispatched:
                send_url = f"https://api.telegram.org/bot{self.telegram_bot_token}/sendMessage"
                payload = {
                    "chat_id": str(self.telegram_chat_id),
                    "text": text,
                    "parse_mode": "HTML",
                    "disable_web_page_preview": True,
                    "disable_notification": True,  # Routine dashboard sync is silent
                    "reply_markup": dash_buttons,
                }
                req = urllib.request.Request(
                    send_url,
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json", "User-Agent": "AmizoneAuditor/3.0"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=12) as resp:
                    if resp.status in (200, 204):
                        dispatched = True
                        try:
                            raw_resp = resp.read()
                            if isinstance(raw_resp, bytes):
                                raw_resp = raw_resp.decode("utf-8")
                            if isinstance(raw_resp, str) and raw_resp.strip():
                                res_data = json.loads(raw_resp)
                                new_id = res_data.get("result", {}).get("message_id")
                                if new_id and self.db:
                                    self.db.set_state("telegram_dashboard_msg_id", str(new_id))
                        except Exception as e:
                            logger.debug(f"Could not parse Telegram response id: {e}")
                        logger.info("Successfully published new live Telegram dashboard message.")

            # Separate Event Push Alert (Mode B): send ONLY for attention events
            push_events = self.compute_change_events(results, courses)
            attention_deltas = format_attention_push_lines(push_events)
            if attention_deltas:
                self.send_telegram_change_alert(attention_deltas)

            return dispatched

        except Exception as e:
            logger.warning(f"Failed to dispatch to Telegram: {e}")
            return False

    def send_telegram_change_alert(self, deltas: List[str]) -> bool:
        """Send an urgent push alert to Telegram with sound on detected diffs."""
        if not deltas or not self.telegram_bot_token or not self.telegram_chat_id or self.dry_run:
            return False

        try:
            import json
            import urllib.request

            lines = [f"🚨 <b>AMIZONE UPDATE DETECTED</b> ({len(deltas)} change(s))\n"]
            for d in deltas:
                lines.append(d)
            lines.append('\n🔗 <a href="https://s.amizone.net/">Open Amizone Portal</a>')

            url = f"https://api.telegram.org/bot{self.telegram_bot_token}/sendMessage"
            payload = {
                "chat_id": str(self.telegram_chat_id),
                "text": "\n".join(lines),
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
                "disable_notification": False,  # Sound alert on real changes!
                "reply_markup": {
                    "inline_keyboard": [
                        [
                            {"text": "📊 Status", "callback_data": "cmd_status"},
                            {"text": "📅 Schedule", "callback_data": "cmd_schedule"},
                            {"text": "⚡ Quick Scan", "callback_data": "cmd_quick"},
                        ]
                    ]
                },
            }
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "User-Agent": "AmizoneAuditor/3.0"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status in (200, 204)
        except Exception as e:
            logger.warning(f"Failed to dispatch change alert to Telegram: {e}")
            return False

    def send_telegram_status_alert(
        self,
        is_online: bool,
        status_code: int,
        status_message: str,
        latency_ms: float = 0.0,
        next_retry_str: Optional[str] = None,
    ) -> bool:
        """Send Amizone portal health alert to Telegram."""
        if not self.telegram_bot_token or not self.telegram_chat_id or self.dry_run:
            return False

        try:
            import json
            import urllib.request
            now = datetime.now()

            if is_online:
                title = "🟢 <b>Amizone Portal Back Online!</b>"
                desc = f"Amizone (s.amizone.net) is healthy and responding normally (<code>HTTP {status_code}</code>, {latency_ms}ms)."
                action = "Resuming scheduled academic audit routine."
            else:
                title = "⚠️ <b>Amizone Server Down / Unreachable</b>"
                desc = f"Amizone (s.amizone.net) is currently unreachable or returning errors: <code>{status_message}</code>"
                action = f"Crawl paused. Retrying automatically at <b>{next_retry_str}</b> (in 30 mins)." if next_retry_str else "Audit paused."

            text = f"{title}\n\n{desc}\n\n⏳ <b>Action:</b> {action}\n\n<i>Amizone Health Monitor • {now.strftime('%I:%M:%S %p')}</i>"
            url = f"https://api.telegram.org/bot{self.telegram_bot_token}/sendMessage"
            payload = {
                "chat_id": str(self.telegram_chat_id),
                "text": text,
                "parse_mode": "HTML",
            }

            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "User-Agent": "AmizoneAuditor/2.0"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status in (200, 204)
        except Exception as e:
            logger.warning(f"Failed to dispatch status alert to Telegram: {e}")
            return False
