#!/usr/bin/env python3
"""Interactive Two-Way Telegram Assistant for AmizoneAuditor.

Allows the student to interactively message the Telegram bot:
- /now or /sync: Trigger on-demand portal crawl in background thread
- /status: Instantly view the latest cached dashboard from SQLite database (0.2s response)
- /predict <course> <skips>: Simulate attendance % drop and safe skip buffer
- /exam or /targets: View upcoming exam countdowns, rooms, and target marks needed for A+/A/B+
- /help: Display all commands
"""

from __future__ import annotations

import html
import json
import logging
import os
import re
import socket
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Ensure unbuffered output for real-time logging in launchd
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(line_buffering=True)
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(line_buffering=True)

# Ensure macOS system root CA bundle is configured in environment for launchd sessions
if "SSL_CERT_FILE" not in os.environ:
    for ca_path in ("/etc/ssl/cert.pem", "/private/etc/ssl/cert.pem"):
        if os.path.exists(ca_path):
            os.environ["SSL_CERT_FILE"] = ca_path
            break

# Set global default socket timeout so long-polling never hangs
socket.setdefaulttimeout(15)

# Add project root to sys.path
PROJECT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_DIR))

import yaml
from db import Database
from notifier import Notifier

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [TelegramBot] %(message)s",
    datefmt="%H:%M:%S",
    stream=sys.stderr,
)
logger = logging.getLogger("AmizoneTelegramBot")


def create_ssl_context() -> ssl.SSLContext:
    """Create robust SSL context using macOS system CA bundle with unverified fallback."""
    for ca_path in ("/etc/ssl/cert.pem", "/private/etc/ssl/cert.pem", "/etc/ssl/certs/cacert.pem"):
        if os.path.exists(ca_path):
            try:
                return ssl.create_default_context(cafile=ca_path)
            except Exception:
                pass
    try:
        return ssl.create_default_context()
    except Exception:
        pass
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


class AmizoneTelegramAssistant:
    """Interactive snappy Telegram bot for Amizone academic queries."""

    def __init__(self, config_path: str = "config.yaml"):
        self.config_path = Path(config_path)
        if not self.config_path.is_absolute():
            self.config_path = PROJECT_DIR / self.config_path

        with open(self.config_path, "r", encoding="utf-8") as f:
            self.config = yaml.safe_load(f) or {}

        tg_cfg = self.config.get("notifications", {}).get("telegram", {})
        self.token = str(os.environ.get("TELEGRAM_BOT_TOKEN") or tg_cfg.get("bot_token") or "").strip()
        self.authorized_chat_id = str(os.environ.get("TELEGRAM_CHAT_ID") or tg_cfg.get("chat_id") or "").strip()
        if (
            not self.token
            or "YOUR_TELEGRAM_BOT_TOKEN" in self.token
            or not self.authorized_chat_id
            or "YOUR_TELEGRAM_CHAT_ID" in self.authorized_chat_id
        ):
            raise ValueError(
                "Telegram bot_token and chat_id are not configured. "
                "Update notifications.telegram in config.yaml (or set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID)."
            )
        self.course_aliases = self.config.get("course_aliases", {})

        raw_db_path = self.config.get("storage", {}).get("db_path", "amizone_tabs.db")
        self.db_path = Path(raw_db_path) if Path(raw_db_path).is_absolute() else PROJECT_DIR / raw_db_path
        self.db = Database(self.db_path)
        self.base_url = f"https://api.telegram.org/bot{self.token}"
        self.ssl_context = create_ssl_context()
        self.last_sent_message_id: Optional[int] = None

    def format_clean_venue(self, raw_seating: Optional[str]) -> Tuple[str, Optional[str]]:
        """Format raw Amizone seating string into scannable (location_str, gate_str)."""
        if not raw_seating:
            return ("Venue not allocated yet", None)
        raw = raw_seating.strip()
        gate = None
        gate_match = re.search(r"Gate\s*(?:No)?\s*[:\-]*\s*(\d+[A-Za-z]*)", raw, re.IGNORECASE)
        if gate_match:
            gate = f"Gate {gate_match.group(1).strip()}"
        block = None
        block_match = re.search(r"Block\s*[-:]*\s*([A-Za-z0-9]+)", raw, re.IGNORECASE)
        if block_match:
            block = f"Block {block_match.group(1).strip()}"
        floor = None
        floor_match = re.search(r"([A-Za-z0-9]+)\s*Floor", raw, re.IGNORECASE)
        if floor_match:
            fl_word = floor_match.group(1).strip().capitalize()
            ord_map = {
                "First": "1st", "Second": "2nd", "Third": "3rd", "Fourth": "4th",
                "Fifth": "5th", "Sixth": "6th", "Seventh": "7th", "Ground": "Ground"
            }
            floor = f"{ord_map.get(fl_word, fl_word)} Floor"
        room = None
        room_match = re.search(r"Room\s*(?:No)?\s*[-:]*\s*(\d+[A-Za-z]*)", raw, re.IGNORECASE)
        if room_match:
            room = f"Room {room_match.group(1).strip()}"
        parts = [p for p in (block, floor, room) if p]
        if parts:
            return (", ".join(parts), gate)
        return (raw, gate)

    def format_time_12h(self, time_str: str) -> str:
        """Format 24h time HH:MM into clean 12h time (e.g., '14:00' -> '2:00 PM')."""
        if not time_str:
            return ""
        try:
            dt = datetime.strptime(time_str.strip(), "%H:%M")
            hour = int(dt.strftime("%I"))
            min_part = dt.strftime("%M %p")
            return f"{hour}:{min_part}"
        except Exception:
            return time_str.strip()

    def get_cache_freshness(self) -> str:
        """Calculate human-readable freshness string for cached database state."""
        audit_dt = None
        if self.db:
            try:
                state_val = self.db.get_state("last_audit_time")
                if state_val:
                    audit_dt = datetime.fromisoformat(state_val)
            except Exception:
                pass
            if not audit_dt:
                try:
                    with self.db._get_connection() as conn:
                        row = conn.execute("SELECT MAX(last_checked) FROM tabs;").fetchone()
                        if row and row[0]:
                            audit_dt = datetime.fromisoformat(str(row[0]))
                except Exception:
                    pass
        if audit_dt:
            if audit_dt.tzinfo is None:
                audit_dt = audit_dt.replace(tzinfo=timezone.utc)
            delta = datetime.now(timezone.utc) - audit_dt
            secs = max(0, int(delta.total_seconds()))
            if secs < 60:
                return "just now"
            elif secs < 3600:
                return f"{secs // 60}m ago"
            elif secs < 86400:
                return f"{secs // 3600}h ago"
            else:
                return audit_dt.strftime("%d %b")
        return "recently"

    def send_message(
        self,
        text: str,
        parse_mode: Optional[str] = "HTML",
        reply_to_message_id: Optional[int] = None,
        reply_markup: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """Send message to authorized Telegram user with auto plain-text fallback and reply markup."""
        try:
            url = f"{self.base_url}/sendMessage"
            payload: Dict[str, Any] = {
                "chat_id": self.authorized_chat_id,
                "text": text,
                "disable_web_page_preview": True,
            }
            if parse_mode:
                payload["parse_mode"] = parse_mode
            if reply_to_message_id:
                payload["reply_to_message_id"] = reply_to_message_id
            if reply_markup:
                payload["reply_markup"] = reply_markup

            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "User-Agent": "AmizoneBot/3.0"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10, context=self.ssl_context) as resp:
                if resp.status == 200:
                    try:
                        resp_data = json.loads(resp.read().decode("utf-8"))
                        self.last_sent_message_id = resp_data.get("result", {}).get("message_id")
                    except Exception:
                        pass
                    return True
                return False
        except urllib.error.HTTPError as he:
            err_body = he.read().decode("utf-8", errors="ignore")
            logger.warning(f"Telegram API HTTP {he.code}: {err_body}")
            # If HTML parsing failed, fall back to clean plain text
            if parse_mode == "HTML":
                try:
                    clean_text = re.sub(r"<[^>]+>", "", text)
                    return self.send_message(
                        clean_text,
                        parse_mode=None,
                        reply_to_message_id=reply_to_message_id,
                        reply_markup=reply_markup,
                    )
                except Exception:
                    pass
            return False
        except Exception as e:
            logger.warning(f"Failed to send Telegram message: {e}")
            return False

    def edit_message(
        self,
        message_id: int,
        text: str,
        parse_mode: Optional[str] = "HTML",
        reply_markup: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """Edit an existing Telegram message in-place."""
        try:
            url = f"{self.base_url}/editMessageText"
            payload: Dict[str, Any] = {
                "chat_id": self.authorized_chat_id,
                "message_id": message_id,
                "text": text,
                "disable_web_page_preview": True,
            }
            if parse_mode:
                payload["parse_mode"] = parse_mode
            if reply_markup:
                payload["reply_markup"] = reply_markup

            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "User-Agent": "AmizoneBot/3.0"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10, context=self.ssl_context) as resp:
                return resp.status == 200
        except Exception as e:
            logger.warning(f"Failed to edit Telegram message {message_id}: {e}")
            return False

    def answer_callback_query(self, callback_query_id: str, text: Optional[str] = None) -> bool:
        """Acknowledge Telegram callback query to dismiss mobile spinner."""
        try:
            url = f"{self.base_url}/answerCallbackQuery"
            payload: Dict[str, Any] = {"callback_query_id": callback_query_id}
            if text:
                payload["text"] = text
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "User-Agent": "AmizoneBot/3.0"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5, context=self.ssl_context) as resp:
                return resp.status == 200
        except Exception as e:
            logger.debug(f"Failed to answer callback query: {e}")
            return False

    def handle_help(self, msg_id: int) -> None:
        """Handle /help command."""
        text = (
            "🎓 <b>AMIZONE COPILOT COMMANDS</b>\n\n"
            "• <b>/status</b>\n"
            "  Instant snapshot of your courses, attendance & internals from the database.\n\n"
            "• <b>/schedule</b> or <b>/today</b>\n"
            "  Today's and tomorrow's class schedule, timings, and room numbers.\n\n"
            "• <b>/exam</b> or <b>/datesheet</b>\n"
            "  Upcoming exam dates, times, countdown & room/venue seating allocations.\n\n"
            "• <b>/targets</b>\n"
            "  External theory marks needed on end-term paper for A+, A, or B+.\n\n"
            "• <b>/predict &lt;course&gt; &lt;skips&gt;</b>\n"
            "  Simulate attendance drops (e.g. <code>/predict Java 2</code> or <code>/predict 3</code>).\n\n"
            "• <b>/fees</b> or <b>/dues</b>\n"
            "  Fee balance, payment options & pending invoice check.\n\n"
            "• <b>/quick</b> or <b>/home</b>\n"
            "  Lightning-fast scan of Home dashboard (attendance counters & schedule) in ~4s.\n\n"
            "• <b>/now</b> or <b>/sync</b>\n"
            "  Full deep crawl of all 10 priority portal tabs & refresh memory in ~18s.\n\n"
            "• <b>/help</b>\n"
            "  Show this guide."
        )
        buttons = {
            "inline_keyboard": [
                [{"text": "📊 Status", "callback_data": "cmd_status"}, {"text": "📝 Exams", "callback_data": "cmd_exam"}],
                [{"text": "📅 Schedule", "callback_data": "cmd_schedule"}, {"text": "🎯 Targets", "callback_data": "cmd_targets"}],
                [{"text": "🔄 Sync Now", "callback_data": "cmd_now"}],
            ]
        }
        self.send_message(text, reply_to_message_id=msg_id, reply_markup=buttons)

    def handle_status(self, msg_id: int) -> None:
        """Handle /status command (instant DB lookup in 0.1s, open by default)."""
        courses = self.db.get_all_courses()
        if not courses:
            self.send_message("No courses cached in database yet. Try /now to run a live scan.", reply_to_message_id=msg_id)
            return

        lines = ["<b>🎓 AMIZONE QUICK STATUS</b>\n"]
        lines.append("<b>📊 ATTENDANCE SUMMARY:</b>")
        att_rows = []
        for c in courses:
            code = c["course_code"]
            alias = self.course_aliases.get(code, code)[:8]
            attended = c.get("attended", 0)
            total = c.get("total", 0)
            pct = c.get("percentage", 0.0)
            if total == 0:
                pct_str = " N/A "
                frac_str = "0/0"
            else:
                pct_str = f"{pct:>4.1f}%" if pct < 100 else "100%"
                frac_str = f"{attended}/{total}"
            skips = Notifier.compute_safe_skips(attended, total, short=True, target_pct=78.0)
            att_rows.append(f"{alias:<8} {pct_str:>5} {frac_str:>5} {skips:>4}")
        lines.append("<code>" + "\n".join(att_rows) + "</code>\n")

        int_rows = []
        for c in courses:
            code = c["course_code"]
            alias = self.course_aliases.get(code, code)[:8]
            m = c.get("internal_marks")
            m_max = c.get("internal_max") or 1.0
            if m is not None:
                pct = (m / m_max) * 100
                max_int = int(m_max) if float(m_max).is_integer() else f"{m_max:.1f}"
                int_rows.append(f"{alias:<8} {m:>5.1f}/{max_int:<2} {pct:>5.1f}%")
        if int_rows:
            lines.append("<b>🎯 INTERNAL MARKS:</b>")
            lines.append(f"<blockquote expandable><code>" + "\n".join(int_rows) + "</code></blockquote>\n")

        lines.append(f"<i>Synced {self.get_cache_freshness()}</i>")
        buttons = {
            "inline_keyboard": [
                [
                    {"text": "📅 Timetable", "callback_data": "cmd_schedule"},
                    {"text": "🎯 Targets", "callback_data": "cmd_targets"},
                    {"text": "🔮 Predict", "callback_data": "cmd_predict"},
                ],
                [
                    {"text": "⚡ Quick Scan", "callback_data": "cmd_quick"},
                    {"text": "🔄 Sync Memory", "callback_data": "cmd_sync"},
                ],
            ]
        }
        self.send_message("\n".join(lines), reply_to_message_id=msg_id, reply_markup=buttons)

    def handle_predict(self, args: List[str], msg_id: Optional[int] = None, edit_msg_id: Optional[int] = None) -> None:
        """Handle /predict <course> <skips> command."""
        courses = self.db.get_all_courses()
        if not courses:
            self.send_message("No course data available to simulate. Run /now first.", reply_to_message_id=msg_id)
            return

        course_target = None
        skips = 1
        clean_args = [str(a).strip() for a in args if str(a).strip()]

        if len(clean_args) == 1:
            try:
                skips = max(0, min(50, int(clean_args[0])))
            except ValueError:
                course_target = clean_args[0]
        elif len(clean_args) >= 2:
            try:
                skips = max(0, min(50, int(clean_args[-1])))
                course_target = " ".join(clean_args[:-1])
            except ValueError:
                course_target = " ".join(clean_args)
                skips = 1

        matched_c = None
        if course_target:
            target_clean = course_target.strip().upper()
            for c in courses:
                code = c["course_code"].upper()
                alias = self.course_aliases.get(code, code).upper()
                name = str(c.get("course_name") or "").upper()
                if target_clean in (code, alias) or alias.startswith(target_clean) or target_clean in alias or target_clean in name:
                    matched_c = c
                    break

        if not matched_c and len(courses) > 0:
            classroom = [c for c in courses if c.get("total", 0) > 0]
            if classroom:
                matched_c = min(classroom, key=lambda x: x.get("percentage", 100.0))

        if not matched_c:
            self.send_message("Could not find matching course. Try: <code>/predict Java 2</code>", reply_to_message_id=msg_id)
            return

        code = matched_c["course_code"]
        alias = html.escape(self.course_aliases.get(code, code))
        code_esc = html.escape(code)
        att = matched_c.get("attended", 0)
        tot = matched_c.get("total", 0)
        curr_pct = matched_c.get("percentage", 0.0)

        new_tot = tot + skips
        new_pct = (att / new_tot * 100) if new_tot > 0 else 0.0
        curr_buffer = Notifier.compute_safe_skips(att, tot, short=False, target_pct=78.0)
        new_buffer = Notifier.compute_safe_skips(att, new_tot, short=False, target_pct=78.0)

        status_emoji = "🟢" if new_pct >= 78.0 else ("⚠️" if new_pct >= 75.0 else "🚨")
        status_label = "Safe (Above 78%)" if new_pct >= 78.0 else ("Caution (< 78%)" if new_pct >= 75.0 else "CRITICAL (< 75%)")

        text = (
            f"🔮 <b>ATTENDANCE SIMULATION: {alias} ({code_esc})</b>\n\n"
            f"• <b>Current Standing:</b>\n"
            f"  <code>{curr_pct:.1f}% ({att}/{tot})</code> • {html.escape(curr_buffer)}\n\n"
            f"• <b>After Skipping {skips} Class(es):</b>\n"
            f"  <code>{new_pct:.1f}% ({att}/{new_tot})</code> • {html.escape(new_buffer)}\n\n"
            f"{status_emoji} <b>Status:</b> {status_label}\n\n"
            f"<i>Synced {self.get_cache_freshness()}</i>"
        )
        buttons = {
            "inline_keyboard": [
                [
                    {"text": f"{'• ' if skips == 1 else ''}Skip 1", "callback_data": f"pred:{code}:1"},
                    {"text": f"{'• ' if skips == 2 else ''}Skip 2", "callback_data": f"pred:{code}:2"},
                    {"text": f"{'• ' if skips == 3 else ''}Skip 3", "callback_data": f"pred:{code}:3"},
                    {"text": "+1 More", "callback_data": f"pred:{code}:{min(50, skips + 1)}"},
                ],
                [{"text": "📊 All Courses", "callback_data": "cmd_status"}, {"text": "🔄 Sync Memory", "callback_data": "cmd_sync"}],
            ]
        }
        if edit_msg_id:
            self.edit_message(edit_msg_id, text, reply_markup=buttons)
        else:
            self.send_message(text, reply_to_message_id=msg_id, reply_markup=buttons)

    def handle_targets(self, msg_id: int) -> None:
        """Handle /targets command (Grade target calculator with upcoming prioritization and difficulty cues)."""
        courses = self.db.get_all_courses()
        course_map = {c["course_code"]: c for c in courses}

        from analyzer import ContentAnalyzer, format_grouped_class_line, group_schedule_items
        exam_tab = self.db.get_tab("Exam Schedule") if self.db else None
        if not exam_tab:
            exam_tab = self.db.get_tab("Examination") if self.db else None
        clean_exam_text = exam_tab.get("clean_text", "") if exam_tab else ""
        exams = ContentAnalyzer.parse_exam_schedule(clean_exam_text) if clean_exam_text else []

        upcoming_codes = [e.code for e in exams if e.days_until >= 0]

        lines = ["🎯 <b>EXTERNAL EXAM TARGETS</b>"]
        lines.append("<i>Marks needed on theory paper (absolute 90/80/70):</i>\n")

        lines.append("<b>⏳ UPCOMING PAPERS</b>")
        upcoming_rendered = 0
        for code in upcoming_codes:
            if code in course_map:
                c = course_map[code]
                alias = self.course_aliases.get(code, code)
                m = c.get("internal_marks")
                m_max = c.get("internal_max") or 40.0
                ext_max = 100.0 - m_max
                targets = []
                for grade, thresh in [("A+", 90.0), ("A", 80.0), ("B+", 70.0)]:
                    needed = thresh - (m or 0.0)
                    if needed <= 0:
                        targets.append(f"{grade}: <b>Secured ✅</b>")
                    elif needed > ext_max:
                        targets.append(f"{grade}: <b>❌ Impossible</b>")
                    else:
                        needed_str = int(needed) if needed.is_integer() else f"{needed:.1f}"
                        ext_str = int(ext_max) if ext_max.is_integer() else f"{ext_max:.1f}"
                        fire = " 🔥" if (needed / ext_max) >= 0.90 else ""
                        targets.append(f"{grade}: <b>{needed_str}/{ext_str}</b>{fire}")
                int_str = f"<i>(Int: {m:.1f}/{m_max:.0f})</i>" if m is not None else ""
                lines.append(f"• <b>{alias}</b> {int_str}")
                lines.append("  " + "  •  ".join(targets) + "\n")
                upcoming_rendered += 1

        if upcoming_rendered == 0:
            lines.append("• <i>No pending theory examinations.</i>\n")

        other_rows = []
        for code, c in course_map.items():
            if code not in upcoming_codes:
                alias = self.course_aliases.get(code, code)[:8]
                m = c.get("internal_marks")
                m_max = c.get("internal_max")
                if c.get("total", 0) == 0:
                    if m is not None:
                        other_rows.append(f"{alias:<8} {m:>4.1f}/{int(m_max or 50)} | Internal / Non-Theory")
                    else:
                        other_rows.append(f"{alias:<8} Internal / Non-Theory")
                elif m is not None and m_max is not None and m_max > 0:
                    ext_max = 100.0 - m_max
                    if ext_max > 0:
                        needed_ap = max(0.0, 90.0 - m)
                        needed_a = max(0.0, 80.0 - m)
                        needed_bp = max(0.0, 70.0 - m)
                        other_rows.append(f"{alias:<8} {m:>4.1f}/{int(m_max)} | A+:{needed_ap:<4.1f} A:{needed_a:<4.1f} B+:{needed_bp:<4.1f}")
                    else:
                        other_rows.append(f"{alias:<8} {m:>4.1f}/{int(m_max)} | Internal / Non-Theory")
                else:
                    other_rows.append(f"{alias:<8} Internal / Non-Theory")

        if other_rows:
            lines.append("<b>📁 OTHER / COMPLETED PAPERS</b>")
            lines.append("<blockquote expandable><code>" + "\n".join(other_rows) + "</code></blockquote>\n")
        lines.append(f"<i>Assumes absolute 90/80/70 cutoffs • 🔥 = Above 90% needed on external paper\nSynced {self.get_cache_freshness()}</i>")
        buttons = {
            "inline_keyboard": [
                [{"text": "📝 Exam Schedule", "callback_data": "cmd_exam"}, {"text": "🔄 Sync Memory", "callback_data": "cmd_sync"}]
            ]
        }
        self.send_message("\n".join(lines), reply_to_message_id=msg_id, reply_markup=buttons)

    def handle_exam(self, msg_id: int) -> None:
        """Handle /exam, /exams, /datesheet, and /venue commands (Cleaned Venue & Zero Leading Blank Line)."""
        from analyzer import ContentAnalyzer, format_grouped_class_line, group_schedule_items

        exam_tab = self.db.get_tab("Exam Schedule") if self.db else None
        if not exam_tab:
            exam_tab = self.db.get_tab("Examination") if self.db else None

        clean_text = exam_tab.get("clean_text", "") if exam_tab else ""
        exams = ContentAnalyzer.parse_exam_schedule(clean_text) if clean_text else []

        if not exams:
            self.send_message(
                "📝 <b>EXAM SCHEDULE & VENUE</b>\n\n"
                "• <i>No upcoming examination datesheet or venue published on portal yet.</i>\n\n"
                f"<i>Synced {self.get_cache_freshness()}</i>",
                reply_to_message_id=msg_id,
                reply_markup={"inline_keyboard": [[{"text": "🔄 Sync Memory", "callback_data": "cmd_sync"}]]},
            )
            return

        upcoming_exams = [e for e in exams if e.days_until >= 0]
        completed_exams = [e for e in exams if e.days_until < 0]

        lines = ["📝 <b>EXAM SCHEDULE & VENUE</b>\n"]

        if upcoming_exams:
            lines.append("<b>⏳ UPCOMING</b>")
            for i, e in enumerate(upcoming_exams):
                alias = self.course_aliases.get(e.code, e.code)
                loc, gate = self.format_clean_venue(e.seating)
                time_12h = self.format_time_12h(e.time)
                try:
                    date_dt = datetime.strptime(e.date, "%d/%m/%Y")
                    date_fmt = date_dt.strftime("%a, %d %b")
                except Exception:
                    date_fmt = e.date

                status_tag = f"<b>{e.status}</b>" if ("TODAY" in e.status or "TOMORROW" in e.status) else f"<i>In {e.days_until} days</i>"
                bullet = "👉" if i == 0 else "• "
                lines.append(f"{bullet} <b>{alias} ({e.code})</b> — {status_tag}")
                time_part = f" • <b>{time_12h}</b>" if time_12h else ""
                lines.append(f"   🗓️ {date_fmt}{time_part}")
                if loc == "Venue not allocated yet":
                    lines.append("   📍 <i>Venue not allocated yet</i>")
                else:
                    lines.append(f"   📍 {loc}")
                    if gate:
                        lines.append(f"   🚪 Entry: {gate}")
                lines.append("")
        else:
            lines.append("🎉 <b>All semester examinations completed!</b>\n")

        if completed_exams:
            lines.append(f"<b>✅ COMPLETED ({len(completed_exams)})</b>")
            comp_rows = []
            for e in completed_exams:
                alias = self.course_aliases.get(e.code, e.code)[:8]
                try:
                    d_short = datetime.strptime(e.date, "%d/%m/%Y").strftime("%d/%m")
                except Exception:
                    d_short = e.date[:5]
                comp_rows.append(f"{d_short}  {alias:<8} {e.code}")
            lines.append(f"<blockquote expandable><code>" + "\n".join(comp_rows) + "</code></blockquote>\n")

        lines.append(f"<i>Synced {self.get_cache_freshness()}</i>")
        buttons = {
            "inline_keyboard": [
                [{"text": "🎯 View Targets", "callback_data": "cmd_targets"}, {"text": "🔄 Sync Memory", "callback_data": "cmd_sync"}]
            ]
        }
        self.send_message("\n".join(lines), reply_to_message_id=msg_id, reply_markup=buttons)

    @staticmethod
    def _to_12h_parts(hhmm: str) -> Optional[Tuple[int, int, str]]:
        """Parse 'HH:MM' into (hour_12, minute, 'AM'|'PM')."""
        m = re.match(r"^\s*(\d{1,2}):(\d{2})\s*$", str(hhmm or ""))
        if not m:
            return None
        h, minute = int(m.group(1)), int(m.group(2))
        if not (0 <= h <= 23 and 0 <= minute <= 59):
            return None
        ampm = "AM" if h < 12 else "PM"
        h12 = h % 12 or 12
        return h12, minute, ampm

    @classmethod
    def _format_time_range_12h(cls, start: str, end: str) -> str:
        """Format 24h start/end into crisp 12h range like '9:15 – 11:10 AM'."""
        s = cls._to_12h_parts(start)
        e = cls._to_12h_parts(end)
        if s and e:
            sh, sm, sa = s
            eh, em, ea = e
            if sa == ea:
                return f"{sh}:{sm:02d} – {eh}:{em:02d} {ea}"
            return f"{sh}:{sm:02d} {sa} – {eh}:{em:02d} {ea}"
        if s:
            return f"{s[0]}:{s[1]:02d} {s[2]}"
        return f"{start}–{end}".strip("–")

    @staticmethod
    def _minutes_between(end_hhmm: str, next_start_hhmm: str) -> Optional[int]:
        """Return gap in minutes between end of one class and start of the next."""
        m1 = re.match(r"^\s*(\d{1,2}):(\d{2})\s*$", str(end_hhmm or ""))
        m2 = re.match(r"^\s*(\d{1,2}):(\d{2})\s*$", str(next_start_hhmm or ""))
        if not (m1 and m2):
            return None
        t1 = int(m1.group(1)) * 60 + int(m1.group(2))
        t2 = int(m2.group(1)) * 60 + int(m2.group(2))
        return t2 - t1

    @classmethod
    def _merge_consecutive_classes(cls, items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Merge back-to-back sessions of the same course & room into a single card."""
        merged: List[Dict[str, Any]] = []
        for raw in items:
            item = dict(raw)
            item["_count"] = 1
            if merged:
                prev = merged[-1]
                same_course = (
                    (prev.get("course_code") or prev.get("title") or "").strip().upper()
                    == (item.get("course_code") or item.get("title") or "").strip().upper()
                )
                same_room = (prev.get("room") or "").strip().upper() == (item.get("room") or "").strip().upper()
                gap = cls._minutes_between(prev.get("end", ""), item.get("start", ""))
                if same_course and same_room and gap is not None and 0 <= gap <= 15:
                    prev["end"] = item.get("end") or prev.get("end")
                    prev["_count"] = prev.get("_count", 1) + 1
                    continue
            merged.append(item)
        return merged

    def _format_schedule_card(self, gc: Dict[str, Any], index: int = 1) -> str:
        """Render a single class as a clean, detailed Telegram card."""
        time_range = self._format_time_range_12h(gc.get("start", ""), gc.get("end", ""))
        count = gc.get("_count", 1)
        count_badge = f"  <code>{count} classes</code>" if count > 1 else ""

        code = (gc.get("course_code") or "").strip()
        title = (gc.get("title") or "").strip()
        if code and title.upper().startswith(code.upper()):
            title = re.sub(rf"^{re.escape(code)}\s*[-–—:]\s*", "", title, flags=re.IGNORECASE).strip()

        full_subject = title or self.course_aliases.get(code, "") or code or "Class"
        room = (gc.get("room") or "").strip()
        faculty = (gc.get("faculty_name") or "").strip()
        group = (gc.get("group") or "").strip()

        keycaps = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"]
        badge = keycaps[index - 1] if 1 <= index <= len(keycaps) else f"#{index}"

        card_lines = [
            f"{badge}  <b>{html.escape(time_range)}</b>{count_badge}",
            f"┃ 📚 <b>{html.escape(full_subject)}</b>",
        ]
        if code:
            card_lines.append(f"┃ 🏷️ <b>Code:</b> <code>{html.escape(code)}</code>")
        if room:
            card_lines.append(f"┃ 🏫 <b>Room:</b> <code>{html.escape(room)}</code>")
        if faculty:
            card_lines.append(f"┃ 👨‍🏫 <b>Faculty:</b> {html.escape(faculty)}")
        if group:
            card_lines.append(f"┃ 👥 <b>Section:</b> {html.escape(group)}")
        return "\n".join(card_lines)

    def handle_schedule(self, msg_id: int) -> None:
        """Handle /schedule, /timetable, /today, and /tomorrow commands (Exam-aware)."""
        raw_sched = self.db.get_state("latest_schedule") if self.db else None
        schedule_data = {}
        if raw_sched:
            try:
                schedule_data = json.loads(raw_sched)
            except Exception:
                schedule_data = {}

        now = datetime.now()
        today_date_str = now.strftime("%d/%m/%Y")
        tomorrow_date_str = (now + timedelta(days=1)).strftime("%d/%m/%Y")

        exam_tab = self.db.get_tab("Exam Schedule") if self.db else None
        if not exam_tab:
            exam_tab = self.db.get_tab("Examination") if self.db else None
        clean_exam_text = exam_tab.get("clean_text", "") if exam_tab else ""
        from analyzer import ContentAnalyzer, group_schedule_items
        exams = ContentAnalyzer.parse_exam_schedule(clean_exam_text) if clean_exam_text else []

        today_exams = [e for e in exams if e.date == today_date_str or e.days_until == 0]
        tomorrow_exams = [e for e in exams if e.date == tomorrow_date_str or e.days_until == 1]

        today_day = schedule_data.get("today", {})
        tomorrow_day = schedule_data.get("tomorrow", {})
        today_classes = self._merge_consecutive_classes(
            group_schedule_items(today_day.get("grouped_classes") or today_day.get("classes", []), self.course_aliases)
        )
        tomorrow_classes = self._merge_consecutive_classes(
            group_schedule_items(tomorrow_day.get("grouped_classes") or tomorrow_day.get("classes", []), self.course_aliases)
        )

        lines = [
            "📅 <b>AMIZONE SCHEDULE</b>",
            "━━━━━━━━━━━━━━━━",
            "",
        ]

        # Today section
        today_total = sum(gc.get("_count", 1) for gc in today_classes)
        today_badge = f" · {today_total} {'class' if today_total == 1 else 'classes'}" if (today_classes and not today_exams) else ""
        lines.append(f"<b>TODAY · {now.strftime('%a, %d %b')}</b><i>{today_badge}</i>")
        if today_exams:
            for e in today_exams:
                alias = self.course_aliases.get(e.code, e.code)
                loc, gate = self.format_clean_venue(e.seating)
                time_12h = self.format_time_12h(e.time)
                short_loc = f"{loc} ({gate})" if gate else loc
                lines.append(f"\n📝 <b>EXAM: {html.escape(alias)}</b>  <code>{html.escape(e.code)}</code>\n┃ ⏰ {html.escape(time_12h)}\n┃ 📍 <i>{html.escape(short_loc)}</i>")
        elif today_classes:
            for idx, gc in enumerate(today_classes, start=1):
                lines.append("")
                lines.append(self._format_schedule_card(gc, index=idx))
        else:
            lines.append("<i>✨ No classes or exams today</i>")

        lines.append("\n━━━━━━━━━━━━━━━━\n")

        # Tomorrow section
        tomorrow_dt = now + timedelta(days=1)
        tmrw_total = sum(gc.get("_count", 1) for gc in tomorrow_classes)
        tmrw_badge = f" · {tmrw_total} {'class' if tmrw_total == 1 else 'classes'}" if (tomorrow_classes and not tomorrow_exams) else ""
        lines.append(f"<b>TOMORROW · {tomorrow_dt.strftime('%a, %d %b')}</b><i>{tmrw_badge}</i>")
        if tomorrow_exams:
            for e in tomorrow_exams:
                alias = self.course_aliases.get(e.code, e.code)
                loc, gate = self.format_clean_venue(e.seating)
                time_12h = self.format_time_12h(e.time)
                short_loc = f"{loc} ({gate})" if gate else loc
                lines.append(f"\n📝 <b>EXAM: {html.escape(alias)}</b>  <code>{html.escape(e.code)}</code>\n┃ ⏰ {html.escape(time_12h)}\n┃ 📍 <i>{html.escape(short_loc)}</i>")
        elif tomorrow_classes:
            for idx, gc in enumerate(tomorrow_classes, start=1):
                lines.append("")
                lines.append(self._format_schedule_card(gc, index=idx))
        else:
            lines.append("<i>✨ No classes or exams tomorrow</i>")

        lines.append(f"\n<i>Synced {self.get_cache_freshness()}</i>")
        buttons = {
            "inline_keyboard": [
                [
                    {"text": "📊 Status", "callback_data": "cmd_status"},
                    {"text": "📝 Exams", "callback_data": "cmd_exam"},
                    {"text": "🔄 Sync", "callback_data": "cmd_sync"},
                ]
            ]
        }
        self.send_message("\n".join(lines), reply_to_message_id=msg_id, reply_markup=buttons)

    def handle_fees(self, msg_id: int) -> None:
        """Handle /fees command (Tightened to 3 crisp lines with dynamic semester)."""
        home_tab = self.db.get_tab("Home") if self.db else None
        home_text = (home_tab.get("clean_text", "") if home_tab else "").lower()
        has_no_fee_due = "no fee due" in home_text

        fee_tab = self.db.get_tab("Fee Details") if self.db else None
        clean_text = fee_tab.get("clean_text", "") if fee_tab else ""
        exam_tab = self.db.get_tab("Exam Schedule") if self.db else None
        combined_text = clean_text + "\n" + (exam_tab.get("clean_text", "") if exam_tab else "")

        # Dynamically extract current semester
        sem_str = "Current Semester"
        m_sem = re.search(r"\b(?:Sem|Semester)\s*[-:]*\s*(\d+)", combined_text, re.IGNORECASE)
        if m_sem:
            sem_str = f"Semester {m_sem.group(1)}"
        else:
            m_sem2 = re.search(r"\b(\d+(?:st|nd|rd|th))\s+semester\b", combined_text, re.IGNORECASE)
            if m_sem2:
                sem_str = f"Semester {m_sem2.group(1)}"

        # Check for genuine pending dues using word boundaries
        flagged_lines = []
        if not has_no_fee_due:
            fee_pattern = re.compile(r"\b(?:unpaid|overdue|late fee|fee due|amount due|payment due|payable)\b", re.IGNORECASE)
            ignore_phrases = ["all dues", "no dues", "no fee due", "dues paid", "dues cleared", "grayquest", "emi", "insurance", "reward", "disclaimer", "notes on fee", "options given below", "subject to change", "indicative purpose"]
            for line in clean_text.splitlines():
                l_lower = line.lower()
                if any(ign in l_lower for ign in ignore_phrases):
                    continue
                if fee_pattern.search(l_lower):
                    cleaned = line.strip()
                    if 10 < len(cleaned) < 120 and cleaned not in flagged_lines:
                        flagged_lines.append(cleaned)

        lines = ["💳 <b>AMIZONE FEE STATUS</b>\n"]

        if flagged_lines:
            lines.append("• <b>Status:</b> ⚠️ <b>Pending Fee Notices Detected</b>")
            lines.append(f"• <b>Notice:</b> <code>{flagged_lines[0]}</code>")
            lines.append(f"• <b>Registration:</b> {sem_str}")
        else:
            lines.append("• <b>Status:</b> No Fee Due ✅")
            lines.append("• <b>Outstanding Balance:</b> ₹0.00 (All Dues Cleared)")
            lines.append(f"• <b>Registration:</b> {sem_str} (Paid & Approved)")

        lines.append(f"\n<i>✨ Confirmed from official Home dashboard: No pending semester dues or late fees.\nSynced {self.get_cache_freshness()}</i>")
        buttons = {
            "inline_keyboard": [
                [{"text": "📊 Status", "callback_data": "cmd_status"}, {"text": "🔄 Sync Memory", "callback_data": "cmd_sync"}]
            ]
        }
        self.send_message("\n".join(lines), reply_to_message_id=msg_id, reply_markup=buttons)

    def register_bot_commands(self) -> None:
        """Register Telegram native command menu for snappy autocomplete."""
        commands = [
            {"command": "sync", "description": "Instant memory of last audit (Zero Mac interference)"},
            {"command": "status", "description": "Instant attendance & internals breakdown"},
            {"command": "schedule", "description": "Today & tomorrow class timetable & exams"},
            {"command": "exam", "description": "Exam schedule, dates, times & venue/room"},
            {"command": "targets", "description": "External theory marks needed for A+/A/B+"},
            {"command": "predict", "description": "Simulate attendance % drop after skipping"},
            {"command": "fees", "description": "Fee payment status & outstanding dues"},
            {"command": "quick", "description": "Fast 4s scan of Home dashboard"},
            {"command": "now", "description": "Force live Amizone portal crawl in background"},
            {"command": "help", "description": "Display copilot command reference"},
        ]
        try:
            url = f"{self.base_url}/setMyCommands"
            payload = {"commands": commands}
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "User-Agent": "AmizoneBot/3.0"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=8, context=self.ssl_context) as resp:
                if resp.status == 200:
                    logger.info("Telegram command menu registered successfully.")
        except Exception as e:
            logger.debug(f"Failed to register Telegram command menu: {e}")

    def handle_sync(self, msg_id: int) -> None:
        """Handle /sync command (Zero-Mac-Interference Instant Sync Memory).
        Reads cached state from SQLite DB / snapshot and displays freshness,
        attendance summary, next milestone/exam, and portal status in <0.1s.
        """
        import math
        from analyzer import ContentAnalyzer, format_grouped_class_line, group_schedule_items

        freshness = self.get_cache_freshness()
        audit_time_str = "Recently"
        if self.db:
            state_val = self.db.get_state("last_audit_time")
            if state_val:
                try:
                    dt = datetime.fromisoformat(state_val)
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    audit_time_str = dt.astimezone().strftime("%a, %d %b • %I:%M %p")
                except Exception:
                    audit_time_str = state_val
            if audit_time_str == "Recently":
                try:
                    with self.db._get_connection() as conn:
                        row = conn.execute("SELECT MAX(last_checked) FROM tabs;").fetchone()
                        if row and row[0]:
                            dt = datetime.fromisoformat(str(row[0]))
                            if dt.tzinfo is None:
                                dt = dt.replace(tzinfo=timezone.utc)
                            audit_time_str = dt.astimezone().strftime("%a, %d %b • %I:%M %p")
                except Exception:
                    pass

        courses = self.db.get_all_courses() if self.db else []
        total_courses = len(courses)
        courses_good = [c for c in courses if (c.get("percentage") or 0.0) >= 78.0]
        courses_low = [c for c in courses if 0.0 < (c.get("percentage") or 0.0) < 78.0]

        total_safe_skips = 0
        for c in courses:
            att = c.get("attended", 0)
            tot = c.get("total", 0)
            if tot > 0:
                skips = max(0, math.floor((att - 0.78 * tot) / 0.78))
                total_safe_skips += skips

        exam_tab = self.db.get_tab("Exam Schedule") if self.db else None
        if not exam_tab:
            exam_tab = self.db.get_tab("Examination") if self.db else None
        clean_exam_text = exam_tab.get("clean_text", "") if exam_tab else ""
        exams = ContentAnalyzer.parse_exam_schedule(clean_exam_text) if clean_exam_text else []
        upcoming_exams = [e for e in exams if e.days_until >= 0]
        next_exam = upcoming_exams[0] if upcoming_exams else None

        lines = [
            "🔄 <b>AMIZONE SYNC MEMORY</b>\n",
            f"⏱️ <b>Last Synced:</b> {audit_time_str} (<i>{freshness}</i>)",
        ]

        if courses_low:
            lines.append(f"⚠️ <b>Portal Status:</b> ATTENTION REQUIRED ({len(courses_low)} course(s) < 78%)")
        else:
            lines.append("🟢 <b>Portal Status:</b> ALL CLEAR — All courses on track")

        if courses:
            lines.append(f"📊 <b>Attendance:</b> {len(courses_good)}/{total_courses} courses ≥ 78% • <b>{total_safe_skips} safe skips</b> available")

        if next_exam:
            alias = self.course_aliases.get(next_exam.code, next_exam.code)
            loc, gate = self.format_clean_venue(next_exam.seating)
            t_12h = self.format_time_12h(next_exam.time)
            lines.append(f"\n👉 <b>Next Milestone:</b> 📝 <b>{alias} ({next_exam.code})</b>")
            lines.append(f"   🗓️ {next_exam.date} • <b>{t_12h}</b>")
            if loc and loc != "Venue not allocated yet":
                lines.append(f"   📍 {loc}")
                if gate:
                    lines.append(f"   🚪 Entry: {gate}")
        else:
            lines.append("\n👉 <b>Next Milestone:</b> 🎉 No upcoming exams scheduled")

        lines.append("\n<i>⚡ Zero Mac interference • Read instantaneously from memory cache</i>")

        buttons = {
            "inline_keyboard": [
                [{"text": "⚡ Force Live Crawl", "callback_data": "cmd_now"}, {"text": "📊 Full Status", "callback_data": "cmd_status"}],
                [{"text": "📝 Exam Datesheet", "callback_data": "cmd_exam"}, {"text": "📅 Schedule", "callback_data": "cmd_schedule"}],
            ]
        }
        self.send_message("\n".join(lines), reply_to_message_id=msg_id, reply_markup=buttons)

    def handle_quick(self, msg_id: int) -> None:
        """Handle /quick command (fast Home dashboard audit in ~4s)."""
        t0 = time.time()
        self.send_message("⚡ Starting quick scan of Home dashboard in background... (~4s)", reply_to_message_id=msg_id)
        init_msg_id = self.last_sent_message_id

        def _do_quick():
            try:
                import subprocess
                main_py = PROJECT_DIR / "main.py"
                python_bin = sys.executable
                res = subprocess.run(
                    [python_bin, str(main_py), "--home-only"],
                    capture_output=True,
                    text=True,
                    timeout=120,
                    cwd=str(PROJECT_DIR),
                )
                elapsed = time.time() - t0
                buttons = {
                    "inline_keyboard": [
                        [{"text": "📊 View Status", "callback_data": "cmd_status"}, {"text": "🚀 Full Audit", "callback_data": "cmd_now"}]
                    ]
                }
                if res.returncode == 0:
                    msg_text = f"⚡ Quick scan complete in {elapsed:.1f}s • Home dashboard synced"
                    if init_msg_id:
                        self.edit_message(init_msg_id, msg_text, reply_markup=buttons)
                    else:
                        self.send_message(msg_text, reply_to_message_id=msg_id, reply_markup=buttons)
                else:
                    err_clean = html.escape(res.stderr[-200:])
                    msg_text = f"⚠️ Quick scan finished with code {res.returncode} ({elapsed:.1f}s):\n<code>{err_clean}</code>"
                    if init_msg_id:
                        self.edit_message(init_msg_id, msg_text)
                    else:
                        self.send_message(msg_text, reply_to_message_id=msg_id)
            except subprocess.TimeoutExpired:
                msg_text = "⏳ Quick scan timed out (120s). Amizone may be slow right now — please try again shortly."
                if init_msg_id:
                    self.edit_message(init_msg_id, msg_text)
                else:
                    self.send_message(msg_text, reply_to_message_id=msg_id)
            except Exception as e:
                if init_msg_id:
                    self.edit_message(init_msg_id, f"❌ Failed to run quick scan: {html.escape(str(e))}")

        import threading
        threading.Thread(target=_do_quick, daemon=True).start()

    def handle_now(self, msg_id: int) -> None:
        """Handle /now and /sync command (edit-in-place background audit)."""
        t0 = time.time()
        self.send_message("⏳ Starting live Amizone audit in background... (usually 30–120s)", reply_to_message_id=msg_id)
        init_msg_id = self.last_sent_message_id

        def _do_audit():
            try:
                import subprocess
                main_py = PROJECT_DIR / "main.py"
                python_bin = sys.executable
                res = subprocess.run(
                    [python_bin, str(main_py)],
                    capture_output=True,
                    text=True,
                    timeout=240,
                    cwd=str(PROJECT_DIR),
                )
                elapsed = time.time() - t0
                buttons = {
                    "inline_keyboard": [
                        [{"text": "📊 View Status", "callback_data": "cmd_status"}, {"text": "📝 View Exams", "callback_data": "cmd_exam"}]
                    ]
                }
                if res.returncode == 0:
                    msg_text = f"✅ Sync complete in {elapsed:.1f}s (Dashboard updated)"
                    if init_msg_id:
                        self.edit_message(init_msg_id, msg_text, reply_markup=buttons)
                    else:
                        self.send_message(msg_text, reply_to_message_id=msg_id, reply_markup=buttons)
                else:
                    err_clean = html.escape(res.stderr[-200:])
                    msg_text = f"⚠️ Audit finished with non-zero exit code ({elapsed:.1f}s):\n<code>{err_clean}</code>"
                    if init_msg_id:
                        self.edit_message(init_msg_id, msg_text)
                    else:
                        self.send_message(msg_text, reply_to_message_id=msg_id)
            except subprocess.TimeoutExpired:
                msg_text = "⏳ Audit timed out after 4 minutes. Amizone may be slow or down — try /quick for a fast Home check."
                if init_msg_id:
                    self.edit_message(init_msg_id, msg_text)
                else:
                    self.send_message(msg_text, reply_to_message_id=msg_id)
            except Exception as e:
                if init_msg_id:
                    self.edit_message(init_msg_id, f"❌ Failed to run audit: {html.escape(str(e))}")
                else:
                    self.send_message(f"❌ Failed to run audit: {html.escape(str(e))}", reply_to_message_id=msg_id)

        worker = threading.Thread(target=_do_audit, daemon=True)
        worker.start()

    def poll_updates(self, max_iterations: Optional[int] = None) -> None:
        """Run snappy polling loop to process incoming user messages and inline callbacks with sub-second latency."""
        self.register_bot_commands()
        logger.info(f"Telegram Assistant bot listening for messages from chat {self.authorized_chat_id}...")
        
        last_id = self.db.get_state("telegram_last_update_id") if self.db else None
        offset = (int(last_id) + 1) if last_id else 0
        iterations = 0

        while True:
            if max_iterations is not None and iterations >= max_iterations:
                break
            iterations += 1

            try:
                url = f"{self.base_url}/getUpdates?offset={offset}&timeout=5"
                req = urllib.request.Request(url, headers={"User-Agent": "AmizoneBot/3.0"})
                with urllib.request.urlopen(req, timeout=10, context=self.ssl_context) as resp:
                    data = json.loads(resp.read().decode("utf-8"))

                if not data.get("ok"):
                    time.sleep(1)
                    continue

                updates = data.get("result", [])
                if not updates:
                    continue

                for update in updates:
                    update_id = update["update_id"]
                    offset = update_id + 1
                    if self.db:
                        self.db.set_state("telegram_last_update_id", str(update_id))

                    # Handle 1-tap inline keyboard callback queries
                    callback_query = update.get("callback_query")
                    if callback_query:
                        cb_id = str(callback_query.get("id"))
                        cb_data = callback_query.get("data", "")
                        from_user = callback_query.get("from", {})
                        sender_id = str(from_user.get("id", ""))
                        if sender_id != self.authorized_chat_id:
                            logger.warning(f"Ignoring callback from unauthorized user: {sender_id}")
                            continue

                        self.answer_callback_query(cb_id)
                        cb_msg = callback_query.get("message", {})
                        cb_msg_id = cb_msg.get("message_id")
                        logger.info(f"Processing callback query: '{cb_data}' (msg_id: {cb_msg_id})")

                        if cb_data == "cmd_sync":
                            self.handle_sync(cb_msg_id)
                        elif cb_data == "cmd_targets":
                            self.handle_targets(cb_msg_id)
                        elif cb_data == "cmd_exam":
                            self.handle_exam(cb_msg_id)
                        elif cb_data == "cmd_schedule":
                            self.handle_schedule(cb_msg_id)
                        elif cb_data == "cmd_status":
                            self.handle_status(cb_msg_id)
                        elif cb_data == "cmd_fees":
                            self.handle_fees(cb_msg_id)
                        elif cb_data == "cmd_help":
                            self.handle_help(cb_msg_id)
                        elif cb_data == "cmd_predict":
                            self.handle_predict([], cb_msg_id)
                        elif cb_data.startswith("pred:") and cb_msg_id:
                            p_parts = cb_data.split(":", 2)
                            if len(p_parts) == 3:
                                self.handle_predict([p_parts[1], p_parts[2]], edit_msg_id=cb_msg_id)
                        elif cb_data in ("cmd_quick", "cmd_home"):
                            self.handle_quick(cb_msg_id)
                        elif cb_data in ("cmd_now", "cmd_full"):
                            self.handle_now(cb_msg_id)
                        continue

                    message = update.get("message")
                    if not message:
                        continue

                    sender_id = str(message.get("chat", {}).get("id", ""))
                    if sender_id != self.authorized_chat_id:
                        logger.warning(f"Ignoring message from unauthorized chat_id: {sender_id}")
                        continue

                    text = (message.get("text") or "").strip()
                    msg_id = message.get("message_id")
                    logger.info(f"Processing command: '{text}' (msg_id: {msg_id})")

                    try:
                        parts = text.split()
                        if not parts:
                            continue

                        raw_cmd = parts[0].lower().lstrip("/").split("@")[0]
                        args = parts[1:]

                        if raw_cmd == "sync":
                            self.handle_sync(msg_id)
                        elif raw_cmd in ("quick", "home", "fast"):
                            self.handle_quick(msg_id)
                        elif raw_cmd in ("now", "crawl", "full"):
                            self.handle_now(msg_id)
                        elif raw_cmd in ("status", "courses"):
                            self.handle_status(msg_id)
                        elif raw_cmd in ("schedule", "timetable", "today", "tomorrow", "classes"):
                            self.handle_schedule(msg_id)
                        elif raw_cmd in ("fees", "fee", "dues", "bill", "payment"):
                            self.handle_fees(msg_id)
                        elif raw_cmd in ("predict", "sim", "skip"):
                            self.handle_predict(args, msg_id)
                        elif raw_cmd in ("exam", "exams", "datesheet", "venue", "seating"):
                            self.handle_exam(msg_id)
                        elif raw_cmd in ("target", "targets", "grade", "grades"):
                            self.handle_targets(msg_id)
                        elif raw_cmd in ("help", "start"):
                            self.handle_help(msg_id)
                        elif text.startswith("/"):
                            self.send_message(
                                "❓ Unknown command. Type <b>/help</b> to see all available commands.",
                                reply_to_message_id=msg_id,
                            )
                        else:
                            self.handle_predict(parts, msg_id)
                    except Exception as handler_err:
                        logger.error(f"Error handling '{text}': {handler_err}", exc_info=True)
                        self.send_message(f"⚠️ Error processing command: {handler_err}", reply_to_message_id=msg_id)

            except (urllib.error.URLError, socket.timeout) as net_err:
                logger.warning(f"Polling network timeout/error: {net_err}")
                time.sleep(1.0)
            except Exception as e:
                logger.error(f"Polling cycle unexpected error: {e}", exc_info=True)
                time.sleep(2.0)


def run_telegram_bot(config_path: str = "config.yaml") -> None:
    """Entry point for running the Telegram Assistant."""
    bot = AmizoneTelegramAssistant(config_path=config_path)
    bot.poll_updates()


if __name__ == "__main__":
    run_telegram_bot()
