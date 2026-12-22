"""AmizoneAuditor 24/7 Cloud Assistant (FastAPI Server for Render.com).

Listens for Telegram Webhooks and answers queries (/sync, /status, /schedule,
/exam, /targets, /fees) 24/7/365 from cached memory with zero Mac dependence.
Accepts snapshot pushes from local Mac whenever an audit completes.
"""

from __future__ import annotations

import html
import json
import logging
import math
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from analyzer import format_grouped_class_line, group_schedule_items

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("CloudBot")

app = FastAPI(title="AmizoneAuditor Cloud Assistant", version="3.0")

# Configuration from environment variables
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "9180329196").strip()
SYNC_SECRET = os.environ.get("SYNC_SECRET", "amizone_secret_2026").strip()
DISCORD_PUBLIC_KEY = os.environ.get("DISCORD_PUBLIC_KEY", "6bfd74e5423c087ee22af84c2aeaf25a3d2f4f353a4cf08d885478efdf568997").strip()
DISCORD_APPLICATION_ID = os.environ.get("DISCORD_APPLICATION_ID", "1574686011529756753").strip()
SNAPSHOT_PATH = Path("sync_snapshot.json")
PENDING_STATE_PATH = Path("mac_pending_queue.json")
WATCHDOG_STATE_PATH = Path("mac_watchdog_state.json")
SERVER_STARTED_AT = time.time()

# In-memory snapshot cache
snapshot_cache: Dict[str, Any] = {}

# In-memory external health/cron ping tracker
HEALTH_STATE: Dict[str, Any] = {
    "last_external_ping": 0.0,
    "last_ping_ua": "",
    "external_ping_count": 0,
}

# Watchdog & smart nudge deduplication state
WATCHDOG_STATE: Dict[str, Any] = {
    "last_mac_seen": 0.0,
    "last_saved_at": 0.0,
    "bridge_stale_alert_sent": False,
    "sent_exam_nudges": [],
}

# In-memory Mac bridge status
MAC_STATE: Dict[str, Any] = {
    "last_heartbeat": 0.0,
    "pending_scan": None,
    "scan_mode": "full",
    "scan_requested_at": 0.0,
    "scan_requested_by": None,
    "scan_status": "idle",
    "last_scan_result": None,
}


def _get_thresholds(data: Dict[str, Any]) -> tuple[float, float]:
    """Return dynamic (attendance_threshold, green_threshold) from snapshot with safe defaults."""
    th = data.get("thresholds") or {}
    try:
        att = float(th.get("attendance", 78.0))
    except (TypeError, ValueError):
        att = 78.0
    try:
        green = float(th.get("green", max(85.0, att + 7.0)))
    except (TypeError, ValueError):
        green = max(85.0, att + 7.0)
    return att, green


def _format_duration_short(seconds: float) -> str:
    """Format duration in seconds into concise human string (e.g. '4m', '2h 15m', '3d 4h')."""
    secs = max(0, int(seconds))
    if secs < 60:
        return f"{secs}s"
    mins = secs // 60
    if mins < 60:
        return f"{mins}m"
    hrs, rem_m = divmod(mins, 60)
    if hrs < 24:
        return f"{hrs}h {rem_m}m" if rem_m else f"{hrs}h"
    days, rem_h = divmod(hrs, 24)
    return f"{days}d {rem_h}h" if rem_h else f"{days}d"


def _extract_month_holidays(data: Dict[str, Any], cur: datetime) -> Dict[str, Any]:
    """Filter snapshot holidays down to those occurring in the current month."""
    month_label = cur.strftime("%B %Y")
    curr_mon_name = cur.strftime("%B").lower()
    curr_mon_short = cur.strftime("%b").lower()
    curr_mon_num = f"{cur.month:02d}"
    curr_year = str(cur.year)

    items: List[Dict[str, str]] = []
    seen = set()
    for raw in data.get("holidays") or []:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("name") or "").strip()
        date_str = str(raw.get("date") or "").strip()
        if not name:
            continue
        if "is_current_month" in raw and not bool(raw.get("is_current_month")):
            continue

        is_curr = bool(raw.get("is_current_month", False))
        d_low = date_str.lower()
        if curr_mon_name in d_low or re.search(rf"\b{re.escape(curr_mon_short)}\b", d_low):
            is_curr = True
        elif re.match(r"^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}$", date_str):
            parts = re.split(r"[/-]", date_str)
            yr = parts[2] if len(parts[2]) == 4 else f"20{parts[2]}"
            is_curr = (parts[1].zfill(2) == curr_mon_num and yr == curr_year)

        if is_curr:
            key = (name, date_str)
            if key not in seen:
                seen.add(key)
                items.append({"name": name, "date": date_str or month_label})

    return {"month": month_label, "items": items}


def load_watchdog_state() -> None:
    """Restore persisted watchdog/nudge state from disk."""
    if not WATCHDOG_STATE_PATH.exists():
        return
    try:
        with open(WATCHDOG_STATE_PATH, "r", encoding="utf-8") as f:
            raw = json.load(f)
        WATCHDOG_STATE["last_mac_seen"] = float(raw.get("last_mac_seen") or 0.0)
        WATCHDOG_STATE["bridge_stale_alert_sent"] = bool(raw.get("bridge_stale_alert_sent", False))
        nudges = raw.get("sent_exam_nudges") or []
        WATCHDOG_STATE["sent_exam_nudges"] = list(nudges)[-50:]
    except Exception:
        pass


def save_watchdog_state() -> None:
    """Persist watchdog state to disk."""
    try:
        payload = {
            "last_mac_seen": WATCHDOG_STATE.get("last_mac_seen", 0.0),
            "bridge_stale_alert_sent": bool(WATCHDOG_STATE.get("bridge_stale_alert_sent", False)),
            "sent_exam_nudges": list(WATCHDOG_STATE.get("sent_exam_nudges") or [])[-50:],
        }
        with open(WATCHDOG_STATE_PATH, "w", encoding="utf-8") as f:
            json.dump(payload, f)
        WATCHDOG_STATE["last_saved_at"] = time.time()
    except Exception as e:
        logger.warning(f"Failed to persist watchdog state: {e}")


def save_pending_state() -> None:
    """Persist pending remote scan queue so Render container restarts don't drop queued requests."""
    try:
        payload = {
            "pending_scan": MAC_STATE.get("pending_scan"),
            "scan_mode": MAC_STATE.get("scan_mode"),
            "scan_requested_at": MAC_STATE.get("scan_requested_at"),
            "scan_requested_by": MAC_STATE.get("scan_requested_by"),
            "discord_followup": MAC_STATE.get("discord_followup"),
        }
        with open(PENDING_STATE_PATH, "w", encoding="utf-8") as f:
            json.dump(payload, f)
    except Exception as e:
        logger.warning(f"Failed to persist pending queue: {e}")


def load_pending_state() -> None:
    """Restore any queued scan persisted before a Render restart (expires after 12 hours)."""
    if MAC_STATE.get("pending_scan") is not None or not PENDING_STATE_PATH.exists():
        return
    try:
        with open(PENDING_STATE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        pending = data.get("pending_scan")
        req_at = float(data.get("scan_requested_at") or 0.0)
        if pending and (time.time() - req_at) < 43200:
            MAC_STATE["pending_scan"] = pending
            MAC_STATE["scan_mode"] = data.get("scan_mode", pending)
            MAC_STATE["scan_requested_at"] = req_at
            MAC_STATE["scan_requested_by"] = data.get("scan_requested_by")
            MAC_STATE["discord_followup"] = data.get("discord_followup")
            MAC_STATE["scan_status"] = "queued"
    except Exception:
        pass


def queue_mac_scan(
    mode: str,
    requested_by: str,
    app_id: Optional[str] = None,
    token: Optional[str] = None,
) -> None:
    """Enqueue a quick or full scan for the Mac bridge (both online and sleeping)."""
    MAC_STATE["pending_scan"] = mode
    MAC_STATE["scan_mode"] = mode
    MAC_STATE["scan_requested_at"] = time.time()
    MAC_STATE["scan_requested_by"] = requested_by
    MAC_STATE["scan_status"] = "queued"
    if app_id and token:
        MAC_STATE["discord_followup"] = {"app_id": app_id, "token": token}
    save_pending_state()


def is_mac_online() -> bool:
    """Returns True if Mac agent sent a heartbeat within the last 45 seconds."""
    return (time.time() - MAC_STATE.get("last_heartbeat", 0.0)) < 45.0


def get_mac_status_text() -> str:
    """Human-readable status of local MacBook."""
    if is_mac_online():
        secs = max(0, int(time.time() - MAC_STATE.get("last_heartbeat", 0.0)))
        return f"🟢 <b>MacBook Online</b> (Active {secs}s ago)"
    last_hb = MAC_STATE.get("last_heartbeat", 0.0)
    if last_hb > 0:
        mins = max(1, int((time.time() - last_hb) / 60))
        if mins < 60:
            return f"💤 <b>MacBook Asleep</b> (Last seen {mins}m ago)"
        else:
            return f"💤 <b>MacBook Asleep</b> (Last seen {mins // 60}h ago)"
    return "💤 <b>MacBook Offline</b> (Awaiting bridge connection)"


def _refresh_cached_exam_state(data: Dict[str, Any], now_ist: Optional[datetime] = None) -> Dict[str, Any]:
    """Recompute cached exam days_until/status/next_exam dynamically so finished 2PM exams roll off at 5PM+."""
    exams = data.get("exams")
    if not isinstance(exams, list) or not exams:
        return data

    cur = now_ist or datetime.now(timezone(timedelta(hours=5, minutes=30))).replace(tzinfo=None)
    if cur.tzinfo is not None:
        cur = cur.replace(tzinfo=None)

    for e in exams:
        d_str = (e.get("date") or "").strip()
        t_str = (e.get("time") or "").strip()
        try:
            exam_dt = datetime.strptime(d_str, "%d/%m/%Y")
            delta_days = (exam_dt.date() - cur.date()).days
        except Exception:
            continue

        exam_start = None
        if t_str:
            for fmt in ("%d/%m/%Y %H:%M", "%d/%m/%Y %I:%M %p", "%d/%m/%Y %I:%M%p"):
                try:
                    exam_start = datetime.strptime(f"{d_str} {t_str}", fmt)
                    break
                except ValueError:
                    continue

        if delta_days < 0:
            e["days_until"] = delta_days
            e["status"] = "✅ Completed"
        elif delta_days == 0:
            if exam_start and cur >= exam_start + timedelta(hours=3):
                e["days_until"] = -1
                e["status"] = "✅ Completed"
            elif exam_start and cur >= exam_start:
                e["days_until"] = 0
                e["status"] = "✍️ IN PROGRESS"
            else:
                e["days_until"] = 0
                e["status"] = "🔥 TODAY"
        elif delta_days == 1:
            e["days_until"] = 1
            e["status"] = "⚡ TOMORROW"
        else:
            e["days_until"] = delta_days
            e["status"] = f"⏳ In {delta_days} days"

    upcoming = [e for e in exams if e.get("days_until", 0) >= 0]
    upcoming.sort(key=lambda x: x.get("days_until", 999))
    data["next_exam"] = upcoming[0] if upcoming else None
    return data


def load_snapshot() -> Dict[str, Any]:
    """Load latest snapshot from disk or return empty dict, with live exam state refreshed."""
    global snapshot_cache
    if SNAPSHOT_PATH.exists():
        try:
            with open(SNAPSHOT_PATH, "r", encoding="utf-8") as f:
                snapshot_cache = json.load(f)
                return _refresh_cached_exam_state(snapshot_cache)
        except Exception as e:
            logger.error(f"Failed to load snapshot: {e}")
    return _refresh_cached_exam_state(snapshot_cache) if snapshot_cache else snapshot_cache


def check_watchdog_and_nudges(now_ist: Optional[datetime] = None, now_ts: Optional[float] = None) -> Dict[str, Any]:
    """Check for stale Mac bridge (>24h silent) and imminent exam-day reminders (<= 90m)."""
    cur_ts = now_ts if now_ts is not None else time.time()
    cur = now_ist or datetime.now(timezone(timedelta(hours=5, minutes=30))).replace(tzinfo=None)
    if cur.tzinfo is not None:
        cur = cur.replace(tzinfo=None)

    actions: Dict[str, Any] = {"stale_alert": False, "exam_nudges": []}
    data = _refresh_cached_exam_state(dict(load_snapshot()), now_ist=cur)

    # 1. Stale Mac Bridge Watchdog (>24h without a heartbeat)
    last_seen = max(float(MAC_STATE.get("last_heartbeat") or 0.0), float(WATCHDOG_STATE.get("last_mac_seen") or 0.0))
    if last_seen > 0 and (cur_ts - last_seen) > 86400 and not WATCHDOG_STATE.get("bridge_stale_alert_sent"):
        silent_for = _format_duration_short(cur_ts - last_seen)
        if TELEGRAM_BOT_TOKEN:
            send_telegram(
                f"🚨 <b>WATCHDOG: MacBook Bridge Silent ({silent_for})</b>\n\n"
                f"Render hasn't received a Mac heartbeat in <b>{silent_for}</b>.\n"
                f"<i>Check if your Mac is off/sleeping or reload <code>com.amizone.bridge</code>.</i>"
            )
        WATCHDOG_STATE["bridge_stale_alert_sent"] = True
        save_watchdog_state()
        actions["stale_alert"] = True

    # 2. Smart Exam-Day Nudge (1 to 90 minutes before scheduled start)
    aliases = data.get("course_aliases") or {}
    sent = set(WATCHDOG_STATE.get("sent_exam_nudges") or [])
    for e in data.get("exams") or []:
        if e.get("days_until") != 0:
            continue
        d_str = (e.get("date") or "").strip()
        t_str = (e.get("time") or "").strip()
        if not d_str or not t_str:
            continue
        exam_start = None
        for fmt in ("%d/%m/%Y %H:%M", "%d/%m/%Y %I:%M %p", "%d/%m/%Y %I:%M%p"):
            try:
                exam_start = datetime.strptime(f"{d_str} {t_str}", fmt)
                break
            except ValueError:
                continue
        if not exam_start:
            continue

        mins_to_start = (exam_start - cur).total_seconds() / 60.0
        nudge_key = f"{e.get('code', '')}|{d_str}"
        if 0 < mins_to_start <= 90 and nudge_key not in sent:
            code = e.get("code", "")
            alias = aliases.get(code, code)
            loc, gate = format_clean_venue(e.get("seating") or "")
            t_12h = format_time_12h(t_str)
            venue_line = f"\n📍 <b>Venue:</b> {html.escape(loc)}" if loc and loc != "Venue not allocated yet" else ""
            gate_line = f"\n🚪 <b>Entry:</b> {html.escape(gate)}" if gate else ""
            if TELEGRAM_BOT_TOKEN:
                send_telegram(
                    f"📝 <b>EXAM REMINDER — Starts in {max(1, int(mins_to_start))}m!</b>\n\n"
                    f"<b>{html.escape(alias)} ({html.escape(code)})</b>\n"
                    f"⏰ <b>Time:</b> {t_12h} ({d_str}){venue_line}{gate_line}"
                )
            sent.add(nudge_key)
            WATCHDOG_STATE["sent_exam_nudges"] = list(sent)[-50:]
            save_watchdog_state()
            actions["exam_nudges"].append(nudge_key)

    return actions


def _watchdog_loop() -> None:
    """Background daemon checking bridge health and exam reminders every 5 minutes."""
    while True:
        time.sleep(300)
        try:
            check_watchdog_and_nudges()
        except Exception as e:
            logger.debug(f"Watchdog loop error: {e}")


def setup_telegram_commands():
    """Register command list with Telegram Bot API so autocomplete menu shows all commands."""
    if not TELEGRAM_BOT_TOKEN:
        return
    commands = [
        {"command": "status", "description": "Attendance overview, % standing & internals"},
        {"command": "schedule", "description": "Today & tomorrow timetable, exams & holidays"},
        {"command": "exam", "description": "Exam schedule, countdown & seating venue"},
        {"command": "targets", "description": "Theory paper marks needed for A+/A/B+"},
        {"command": "predict", "description": "Simulate skipping classes (e.g. /predict Java 2)"},
        {"command": "fees", "description": "Fee clearance status & outstanding dues"},
        {"command": "sync", "description": "Instant memory sync & MacBook bridge status"},
        {"command": "health", "description": "Render server, cron pings & bridge watchdog"},
        {"command": "quick", "description": "Fast 4s scan of Home dashboard"},
        {"command": "now", "description": "Full 18s deep audit of all 10 tabs"},
        {"command": "help", "description": "Show list of all commands & usage guide"},
    ]
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/setMyCommands"
        req = urllib.request.Request(
            url,
            data=json.dumps({"commands": commands}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            logger.info("Telegram setMyCommands: successfully registered command menu.")
    except Exception as e:
        logger.warning(f"Failed to set Telegram commands: {e}")


@app.on_event("startup")
def startup_event():
    load_snapshot()
    load_watchdog_state()
    setup_telegram_commands()
    t = threading.Thread(target=_watchdog_loop, daemon=True)
    t.start()
    logger.info(f"Cloud Bot initialized. Cached snapshot courses: {len(snapshot_cache.get('courses', []))}")


def format_clean_venue(raw_venue: str) -> tuple[str, str]:
    """Format messy portal seating strings into clean venue and entry gate."""
    if not raw_venue or raw_venue.strip() == "Venue not allocated yet":
        return ("Venue not allocated yet", "")
    raw = raw_venue.replace("\n", " ").strip()
    gate = ""
    gate_match = re.search(r"(?:Campus\s*Entry\s*[:-]*\s*From\s*Gate\s*(?:No)?\s*[:-]*\s*(\d+[A-Za-z]?)|Gate\s*(?:No)?\s*[:-]*\s*(\d+[A-Za-z]?))", raw, re.IGNORECASE)
    if gate_match:
        g_num = gate_match.group(1) or gate_match.group(2)
        gate = f"Gate {g_num.strip()}"
    block = None
    block_match = re.search(r"\bBlock\s*[-:]*\s*([A-Za-z0-9]+)", raw, re.IGNORECASE)
    if block_match:
        block = f"Block {block_match.group(1).upper()}"
    floor = None
    floor_match = re.search(r"\b(\w+)\s+Floor\b", raw, re.IGNORECASE)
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


def format_time_12h(time_str: str) -> str:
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


def get_cache_freshness(timestamp_iso: Optional[str]) -> str:
    """Calculate human-readable freshness string."""
    if not timestamp_iso:
        return "recently"
    try:
        audit_dt = datetime.fromisoformat(timestamp_iso)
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
    except Exception:
        return "recently"


def compute_safe_skips(attended: int, total: int, target_pct: float = 78.0) -> int:
    """Compute number of lectures that can be safely skipped while staying >= target_pct."""
    if total <= 0:
        return 0
    curr_pct = (attended / total) * 100.0
    if curr_pct < target_pct:
        return 0
    return max(0, math.floor((attended - (target_pct / 100.0) * total) / (target_pct / 100.0)))


def compute_needed_to_recover(attended: int, total: int, target_pct: float = 78.0) -> int:
    """Compute consecutive classes needed to reach target_pct if currently below it."""
    if total <= 0 or (attended / total) * 100.0 >= target_pct:
        return 0
    t_dec = target_pct / 100.0
    if t_dec >= 1.0:
        return 0
    return max(1, math.ceil((t_dec * total - attended) / (1.0 - t_dec)))


def compute_prediction(data: Dict[str, Any], args: List[str]) -> Optional[Dict[str, Any]]:
    """Simulate skipping N classes for a matched or lowest-attendance course."""
    courses = data.get("courses") or []
    if not courses:
        return None
    aliases = data.get("course_aliases") or {}
    att_thresh, _ = _get_thresholds(data)

    course_target: Optional[str] = None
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
        q = course_target.upper()
        for c in courses:
            code = str(c.get("course_code") or "").upper()
            alias = str(aliases.get(c.get("course_code", ""), code)).upper()
            name = str(c.get("course_name") or "").upper()
            if q in (code, alias) or alias.startswith(q) or q in alias or q in name:
                matched_c = c
                break

    if not matched_c:
        classroom = [c for c in courses if int(c.get("total") or 0) > 0]
        if classroom:
            matched_c = min(classroom, key=lambda x: float(x.get("percentage") or 100.0))
        else:
            matched_c = courses[0]

    code = str(matched_c.get("course_code") or "")
    alias = str(aliases.get(code, code))
    att = int(matched_c.get("attended") or 0)
    tot = int(matched_c.get("total") or 0)
    curr_pct = (att / tot * 100.0) if tot > 0 else float(matched_c.get("percentage") or 0.0)
    new_tot = tot + skips
    new_pct = (att / new_tot * 100.0) if new_tot > 0 else 0.0

    curr_skips = compute_safe_skips(att, tot, att_thresh)
    new_skips = compute_safe_skips(att, new_tot, att_thresh)
    curr_need = compute_needed_to_recover(att, tot, att_thresh)
    new_need = compute_needed_to_recover(att, new_tot, att_thresh)

    if tot == 0:
        emoji, label = "ℹ️", "Exempt / Non-classroom course"
    elif new_pct >= att_thresh:
        emoji, label = "🟢", f"Safe (Above {att_thresh:g}%)"
    elif new_pct >= 75.0:
        emoji, label = "⚠️", f"Caution (< {att_thresh:g}%, above 75%)"
    else:
        emoji, label = "🚨", "CRITICAL (< 75% debarment floor)"

    return {
        "code": code,
        "alias": alias,
        "att": att,
        "tot": tot,
        "curr_pct": curr_pct,
        "skips": skips,
        "new_tot": new_tot,
        "new_pct": new_pct,
        "curr_skips": curr_skips,
        "new_skips": new_skips,
        "curr_need": curr_need,
        "new_need": new_need,
        "att_thresh": att_thresh,
        "emoji": emoji,
        "label": label,
        "matched_explicit": bool(course_target),
    }


def _telegram_api_post(method: str, payload: Dict[str, Any]) -> bool:
    """POST JSON payload to Telegram Bot API with plain-text fallback on HTML parse errors."""
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        logger.warning("Telegram bot token or chat ID not configured.")
        return False
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/{method}"
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "AmizoneCloudBot/3.0"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status == 200
    except urllib.error.HTTPError as he:
        err_body = he.read().decode("utf-8", errors="ignore")
        if "not modified" in err_body.lower():
            return True
        logger.warning(f"Telegram {method} HTTP {he.code}: {err_body[:200]}")
        if payload.get("parse_mode") == "HTML" and "text" in payload:
            fallback = dict(payload)
            fallback.pop("parse_mode", None)
            fallback["text"] = html.unescape(re.sub(r"<[^>]+>", "", str(payload["text"])))
            return _telegram_api_post(method, fallback)
        return False
    except Exception as e:
        logger.error(f"Failed to call Telegram {method}: {e}")
        return False


def send_telegram(text: str, reply_to_message_id: Optional[int] = None, reply_markup: Optional[Dict[str, Any]] = None) -> bool:
    """Send message to authorized Telegram chat via HTTP API."""
    payload: Dict[str, Any] = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if reply_to_message_id:
        payload["reply_to_message_id"] = reply_to_message_id
    if reply_markup:
        payload["reply_markup"] = reply_markup
    return _telegram_api_post("sendMessage", payload)


def edit_telegram(message_id: int, text: str, reply_markup: Optional[Dict[str, Any]] = None) -> bool:
    """Edit an existing Telegram message in-place."""
    payload: Dict[str, Any] = {
        "chat_id": TELEGRAM_CHAT_ID,
        "message_id": message_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup
    return _telegram_api_post("editMessageText", payload)


def answer_callback(callback_query_id: str, text: Optional[str] = None) -> None:
    """Dismiss callback query spinner with optional toast text."""
    if not TELEGRAM_BOT_TOKEN:
        return
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/answerCallbackQuery"
        payload: Dict[str, Any] = {"callback_query_id": callback_query_id}
        if text:
            payload["text"] = text
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "AmizoneCloudBot/3.0"},
            method="POST",
        )
        urllib.request.urlopen(req, timeout=5)
    except Exception:
        pass


# =========================================================================
# TELEGRAM COMMAND HANDLERS
# =========================================================================

def _tg_deliver(text: str, msg_id: Optional[int] = None, reply_markup: Optional[Dict[str, Any]] = None, edit_msg_id: Optional[int] = None) -> None:
    """Send a new Telegram reply or edit an existing message in-place."""
    if edit_msg_id:
        edit_telegram(edit_msg_id, text, reply_markup=reply_markup)
    else:
        send_telegram(text, reply_to_message_id=msg_id, reply_markup=reply_markup)


def handle_sync(msg_id: Optional[int] = None, edit_msg_id: Optional[int] = None) -> None:
    data = load_snapshot()
    ts = data.get("timestamp")
    freshness = get_cache_freshness(ts)
    att_thresh, _ = _get_thresholds(data)
    audit_time_str = "Recently"
    if ts:
        try:
            dt = datetime.fromisoformat(ts)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            ist_dt = dt.astimezone(timezone(timedelta(hours=5, minutes=30)))
            audit_time_str = ist_dt.strftime("%a, %d %b • %I:%M %p")
        except Exception:
            audit_time_str = str(ts)

    courses = data.get("courses", [])
    aliases = data.get("course_aliases", {})
    total_courses = len(courses)
    courses_good = [c for c in courses if (c.get("percentage") or 0.0) >= att_thresh]
    courses_low = [c for c in courses if 0.0 < (c.get("percentage") or 0.0) < att_thresh]
    total_safe_skips = sum(compute_safe_skips(c.get("attended", 0), c.get("total", 0), att_thresh) for c in courses)
    next_exam = data.get("next_exam")

    lines = [
        "🔄 <b>AMIZONE SYNC MEMORY</b>\n",
        f"⏱️ <b>Last Synced:</b> {html.escape(audit_time_str)} (<i>{html.escape(freshness)}</i>)",
    ]

    if courses_low:
        lines.append(f"⚠️ <b>Portal Status:</b> ATTENTION REQUIRED ({len(courses_low)} course(s) &lt; {att_thresh:g}%)")
    else:
        lines.append("🟢 <b>Portal Status:</b> ALL CLEAR — All courses on track")

    lines.append(f"💻 <b>MacBook:</b> {get_mac_status_text()}")

    last_ping = float(HEALTH_STATE.get("last_external_ping") or 0.0)
    if last_ping > 0:
        src = html.escape((HEALTH_STATE.get("last_ping_ua") or "External")[:30])
        lines.append(f"📡 <b>Cron/Uptime Ping:</b> 🟢 {_format_duration_short(time.time() - last_ping)} ago (<i>{src}</i>)")
    else:
        lines.append("📡 <b>Cron/Uptime Ping:</b> <i>None since server start</i>")

    if courses:
        lines.append(f"📊 <b>Attendance:</b> {len(courses_good)}/{total_courses} courses ≥ {att_thresh:g}% • <b>{total_safe_skips} safe skips</b> available")

    recent_items = (data.get("recent_changes") or {}).get("items") or []
    if recent_items:
        lines.append("\n🆕 <b>Recent Changes:</b>")
        for item in recent_items[:3]:
            lines.append(f"• {html.escape(str(item)[:110])}")

    if next_exam:
        ex_code = str(next_exam.get("code") or "")
        alias = html.escape(str(aliases.get(ex_code, ex_code)))
        loc, gate = format_clean_venue(next_exam.get("seating", ""))
        t_12h = format_time_12h(next_exam.get("time", ""))
        lines.append(f"\n👉 <b>Next Milestone:</b> 📝 <b>{alias} ({html.escape(ex_code)})</b>")
        lines.append(f"   🗓️ {html.escape(str(next_exam.get('date') or ''))} • <b>{html.escape(t_12h)}</b>")
        if loc and loc != "Venue not allocated yet":
            lines.append(f"   📍 {html.escape(loc)}")
            if gate:
                lines.append(f"   🚪 Entry: {html.escape(gate)}")
    else:
        lines.append("\n👉 <b>Next Milestone:</b> 🎉 No upcoming exams scheduled")

    lines.append("\n<i>⚡ Zero Mac interference • Served 24/7 from Render Cloud</i>")

    buttons = {
        "inline_keyboard": [
            [{"text": "📊 Full Status", "callback_data": "cmd_status"}, {"text": "🩺 Server Health", "callback_data": "cmd_health"}, {"text": "🔄 Refresh", "callback_data": "refresh_sync"}],
            [{"text": "⚡ Quick Scan", "callback_data": "cmd_quick"}, {"text": "🚀 Full Audit", "callback_data": "cmd_now"}, {"text": "📅 Timetable", "callback_data": "cmd_schedule"}],
        ]
    }
    _tg_deliver("\n".join(lines), msg_id=msg_id, reply_markup=buttons, edit_msg_id=edit_msg_id)


def handle_health(msg_id: Optional[int] = None, edit_msg_id: Optional[int] = None) -> None:
    """Server checkup & watchdog diagnostics for Render, cronjob pings, and Mac bridge."""
    data = load_snapshot()
    att_thresh, green_thresh = _get_thresholds(data)
    uptime = _format_duration_short(time.time() - SERVER_STARTED_AT)
    last_ping = float(HEALTH_STATE.get("last_external_ping") or 0.0)
    ping_count = int(HEALTH_STATE.get("external_ping_count") or 0)
    if last_ping > 0:
        ping_src = html.escape((HEALTH_STATE.get("last_ping_ua") or "External")[:36])
        ping_line = f"🟢 {_format_duration_short(time.time() - last_ping)} ago ({ping_count} pings • <i>{ping_src}</i>)"
    else:
        ping_line = "⚠️ None detected since Render booted"

    last_scan = MAC_STATE.get("last_scan_result")
    if isinstance(last_scan, dict):
        st = html.escape(str(last_scan.get("status", "unknown")))
        el = float(last_scan.get("elapsed") or 0.0)
        ago = _format_duration_short(time.time() - float(last_scan.get("time") or time.time()))
        scan_line = f"{'✅' if st == 'success' else '⚠️'} {st} ({el:.1f}s • {ago} ago)"
    else:
        scan_line = "<i>No remote scan run since server start</i>"

    pending = MAC_STATE.get("pending_scan")
    queue_line = f"⏳ <b>{html.escape(str(pending))}</b> pending" if pending else "Idle"

    lines = [
        "🩺 <b>AMIZONE SERVER &amp; WATCHDOG CHECKUP</b>\n",
        f"☁️ <b>Render Cloud:</b> 🟢 Online (Uptime: {uptime})",
        f"📡 <b>External Cron Pings:</b> {ping_line}",
        f"💻 <b>MacBook Bridge:</b> {get_mac_status_text()}",
        f"📬 <b>Scan Queue:</b> {queue_line}",
        f"🧠 <b>Snapshot Freshness:</b> {html.escape(get_cache_freshness(data.get('timestamp')))}",
        f"🔍 <b>Last Remote Scan:</b> {scan_line}",
        f"🎚️ <b>Thresholds:</b> Alert &lt; {att_thresh:g}% • Green ≥ {green_thresh:g}%",
        "\n🛡️ <b>Active Watchdogs:</b>\n"
        "• Mac Bridge silent &gt;24h alert\n"
        "• Exam reminder 90m before start\n"
        f"• Course drop below {att_thresh:g}% alert",
    ]
    buttons = {
        "inline_keyboard": [
            [{"text": "🔄 Refresh Checkup", "callback_data": "refresh_health"}, {"text": "⚡ Quick Scan", "callback_data": "cmd_quick"}],
            [{"text": "📊 Status", "callback_data": "cmd_status"}, {"text": "🔄 Sync Memory", "callback_data": "cmd_sync"}],
        ]
    }
    _tg_deliver("\n".join(lines), msg_id=msg_id, reply_markup=buttons, edit_msg_id=edit_msg_id)


def handle_status(msg_id: Optional[int] = None, edit_msg_id: Optional[int] = None) -> None:
    data = load_snapshot()
    courses = data.get("courses", [])
    aliases = data.get("course_aliases", {})
    att_thresh, _ = _get_thresholds(data)

    if not courses:
        _tg_deliver("No attendance snapshots stored in memory yet.", msg_id=msg_id, edit_msg_id=edit_msg_id)
        return

    lines = [
        "📊 <b>AMIZONE ATTENDANCE OVERVIEW</b>",
        f"<i>Target Safety Buffer: {att_thresh:g}% • 75% Debarment Floor</i>\n",
        "<code>COURSE   ATT%   CLASSES SKIPS</code>",
    ]
    att_rows = []
    for c in courses:
        code = c.get("course_code", "")
        alias = aliases.get(code, code)[:8]
        attended = c.get("attended", 0)
        total = c.get("total", 0)
        pct = c.get("percentage", 0.0)
        if total == 0:
            pct_str = " N/A "
            frac_str = "0/0"
            skips_str = "  --"
        else:
            pct_str = f"{pct:>4.1f}%" if pct < 100 else "100%"
            frac_str = f"{attended}/{total}"
            skips = compute_safe_skips(attended, total, att_thresh)
            if skips > 0:
                skips_str = f"+{skips}"
            elif pct < att_thresh:
                need = compute_needed_to_recover(attended, total, att_thresh)
                skips_str = f"!{need}"
            else:
                skips_str = " 0"
        att_rows.append(html.escape(f"{alias:<8} {pct_str:>5} {frac_str:>5} {skips_str:>4}"))
    lines.append("<code>" + "\n".join(att_rows) + "</code>\n")

    int_rows = []
    for c in courses:
        code = c.get("course_code", "")
        alias = aliases.get(code, code)[:8]
        m = c.get("internal_marks")
        m_max = c.get("internal_max") or 1.0
        if m is not None:
            pct = (m / m_max) * 100
            max_int = int(m_max) if float(m_max).is_integer() else f"{m_max:.1f}"
            int_rows.append(html.escape(f"{alias:<8} {m:>5.1f}/{max_int:<2} {pct:>5.1f}%"))
    if int_rows:
        lines.append("<b>🎯 INTERNAL MARKS:</b>")
        lines.append("<blockquote expandable><code>" + "\n".join(int_rows) + "</code></blockquote>\n")

    lines.append(f"<i>Synced {html.escape(get_cache_freshness(data.get('timestamp')))} • 24/7 Cloud Assistant</i>")
    buttons = {
        "inline_keyboard": [
            [{"text": "📅 Timetable", "callback_data": "cmd_schedule"}, {"text": "🎯 Targets", "callback_data": "cmd_targets"}, {"text": "🔮 Predict", "callback_data": "cmd_predict"}],
            [{"text": "⚡ Quick Scan", "callback_data": "cmd_quick"}, {"text": "🔄 Refresh", "callback_data": "refresh_status"}, {"text": "💳 Fees", "callback_data": "cmd_fees"}],
        ]
    }
    _tg_deliver("\n".join(lines), msg_id=msg_id, reply_markup=buttons, edit_msg_id=edit_msg_id)


def handle_predict(args: List[str], msg_id: Optional[int] = None, edit_msg_id: Optional[int] = None) -> None:
    """Simulate attendance impact of skipping N classes (/predict <course> <skips>)."""
    data = load_snapshot()
    pred = compute_prediction(data, args)
    if not pred:
        _tg_deliver("No course data available to simulate yet. Try /quick or /now first.", msg_id=msg_id, edit_msg_id=edit_msg_id)
        return

    code = pred["code"]
    alias = html.escape(pred["alias"])
    code_esc = html.escape(code)
    att = pred["att"]
    tot = pred["tot"]
    skips = pred["skips"]
    thresh = pred["att_thresh"]

    curr_note = f"+{pred['curr_skips']} safe" if pred["curr_skips"] > 0 else (f"need {pred['curr_need']}" if pred["curr_need"] > 0 else "on edge")
    new_note = f"+{pred['new_skips']} safe" if pred["new_skips"] > 0 else (f"need {pred['new_need']} to hit {thresh:g}%" if pred["new_need"] > 0 else "exact threshold")

    lines = [
        f"🔮 <b>ATTENDANCE SIMULATION: {alias} ({code_esc})</b>\n",
        f"• <b>Current Standing:</b> <code>{pred['curr_pct']:.1f}% ({att}/{tot})</code> • {html.escape(curr_note)}",
        f"• <b>After Skipping {skips} Class(es):</b> <code>{pred['new_pct']:.1f}% ({att}/{pred['new_tot']})</code> • {html.escape(new_note)}",
        f"\n{pred['emoji']} <b>Status:</b> {html.escape(pred['label'])}",
    ]
    if not pred["matched_explicit"]:
        lines.append("<i>Tip: pass any course name, e.g. <code>/predict Java 2</code></i>")
    lines.append(f"\n<i>Synced {html.escape(get_cache_freshness(data.get('timestamp')))} • 24/7 Cloud Assistant</i>")

    buttons = {
        "inline_keyboard": [
            [
                {"text": f"{'• ' if skips == 1 else ''}Skip 1", "callback_data": f"pred:{code}:1"},
                {"text": f"{'• ' if skips == 2 else ''}Skip 2", "callback_data": f"pred:{code}:2"},
                {"text": f"{'• ' if skips == 3 else ''}Skip 3", "callback_data": f"pred:{code}:3"},
                {"text": "+1 More", "callback_data": f"pred:{code}:{min(50, skips + 1)}"},
            ],
            [{"text": "📊 All Courses", "callback_data": "cmd_status"}, {"text": "📅 Schedule", "callback_data": "cmd_schedule"}],
        ]
    }
    _tg_deliver("\n".join(lines), msg_id=msg_id, reply_markup=buttons, edit_msg_id=edit_msg_id)


def handle_schedule(msg_id: Optional[int] = None, edit_msg_id: Optional[int] = None) -> None:
    data = load_snapshot()
    schedule_data = data.get("schedule", {})
    aliases = data.get("course_aliases", {})
    exams = data.get("exams", [])

    now = datetime.now(timezone(timedelta(hours=5, minutes=30)))
    today_date_str = now.strftime("%d/%m/%Y")
    tomorrow_date_str = (now + timedelta(days=1)).strftime("%d/%m/%Y")

    today_exams = [e for e in exams if e.get("date") == today_date_str or e.get("days_until") == 0]
    tomorrow_exams = [e for e in exams if e.get("date") == tomorrow_date_str or e.get("days_until") == 1]

    today_day = schedule_data.get("today", {})
    tomorrow_day = schedule_data.get("tomorrow", {})
    today_classes = group_schedule_items(today_day.get("grouped_classes") or today_day.get("classes", []), aliases)
    tomorrow_classes = group_schedule_items(tomorrow_day.get("grouped_classes") or tomorrow_day.get("classes", []), aliases)

    lines = ["📅 <b>AMIZONE SCHEDULE (TODAY &amp; TOMORROW)</b>\n"]

    lines.append(f"<b>TODAY — {now.strftime('%a, %d %b')}</b>")
    if today_exams:
        for e in today_exams:
            ex_code = str(e.get("code") or "")
            alias = html.escape(str(aliases.get(ex_code, ex_code)))
            loc, gate = format_clean_venue(e.get("seating", ""))
            time_12h = format_time_12h(e.get("time", ""))
            short_loc = f"{loc} ({gate})" if gate else loc
            lines.append(f"• 📝 <b>EXAM: {alias} ({html.escape(ex_code)})</b>\n  ⏰ {html.escape(time_12h)} • {html.escape(short_loc)}")
    elif today_classes:
        lines.append("<blockquote expandable>")
        for gc in today_classes:
            lines.append(f"• <code>{html.escape(format_grouped_class_line(gc))}</code>")
        lines.append("</blockquote>")
    else:
        lines.append("• <i>No classes or exams today (Study leave / Off)</i>")

    lines.append("")

    tomorrow_dt = now + timedelta(days=1)
    lines.append(f"<b>TOMORROW — {tomorrow_dt.strftime('%a, %d %b')}</b>")
    if tomorrow_exams:
        for e in tomorrow_exams:
            ex_code = str(e.get("code") or "")
            alias = html.escape(str(aliases.get(ex_code, ex_code)))
            loc, gate = format_clean_venue(e.get("seating", ""))
            time_12h = format_time_12h(e.get("time", ""))
            short_loc = f"{loc} ({gate})" if gate else loc
            lines.append(f"• 📝 <b>EXAM: {alias} ({html.escape(ex_code)})</b>\n  ⏰ {html.escape(time_12h)} • {html.escape(short_loc)}")
    elif tomorrow_classes:
        lines.append("<blockquote expandable>")
        for gc in tomorrow_classes:
            lines.append(f"• <code>{html.escape(format_grouped_class_line(gc))}</code>")
        lines.append("</blockquote>")
    else:
        lines.append("• <i>No classes or exams tomorrow</i>")

    month_hols = _extract_month_holidays(data, now.replace(tzinfo=None))
    lines.append(f"\n<b>🌴 HOLIDAYS ({html.escape(month_hols['month'])})</b>")
    if month_hols["items"]:
        for h in month_hols["items"]:
            lines.append(f"• <b>{html.escape(h['name'])}</b> — {html.escape(h['date'])}")
    else:
        lines.append(f"• <i>No university holidays scheduled for {html.escape(month_hols['month'])}</i>")

    lines.append(f"\n<i>Synced {html.escape(get_cache_freshness(data.get('timestamp')))} • 24/7 Cloud Assistant</i>")
    buttons = {
        "inline_keyboard": [
            [{"text": "📝 All Exams", "callback_data": "cmd_exam"}, {"text": "📊 Status", "callback_data": "cmd_status"}, {"text": "🔄 Refresh", "callback_data": "refresh_schedule"}]
        ]
    }
    _tg_deliver("\n".join(lines), msg_id=msg_id, reply_markup=buttons, edit_msg_id=edit_msg_id)


def handle_exam(msg_id: Optional[int] = None, edit_msg_id: Optional[int] = None) -> None:
    data = load_snapshot()
    exams = data.get("exams", [])
    aliases = data.get("course_aliases", {})

    if not exams:
        _tg_deliver("📝 <b>EXAM SCHEDULE &amp; VENUE</b>\n\n• <i>No upcoming datesheet in memory.</i>", msg_id=msg_id, edit_msg_id=edit_msg_id)
        return

    upcoming = [e for e in exams if e.get("days_until", 0) >= 0]
    completed = [e for e in exams if e.get("days_until", 0) < 0]

    lines = ["📝 <b>EXAM SCHEDULE &amp; VENUE</b>\n"]

    if upcoming:
        lines.append("<b>⏳ UPCOMING</b>")
        for i, e in enumerate(upcoming):
            ex_code = str(e.get("code") or "")
            alias = html.escape(str(aliases.get(ex_code, ex_code)))
            loc, gate = format_clean_venue(e.get("seating", ""))
            t_12h = format_time_12h(e.get("time", ""))
            raw_st = str(e.get("status") or "")
            if any(k in raw_st for k in ("TODAY", "TOMORROW", "IN PROGRESS")):
                status_tag = f"<b>{html.escape(raw_st)}</b>"
            else:
                status_tag = f"<i>In {e.get('days_until')} days</i>"
            bullet = "👉" if i == 0 else "• "
            lines.append(f"{bullet} <b>{alias} ({html.escape(ex_code)})</b> — {status_tag}")
            lines.append(f"   🗓️ {html.escape(str(e.get('date') or ''))} • <b>{html.escape(t_12h)}</b>")
            if loc == "Venue not allocated yet":
                lines.append("   📍 <i>Venue not allocated yet</i>")
            else:
                lines.append(f"   📍 {html.escape(loc)}")
                if gate:
                    lines.append(f"   🚪 Entry: {html.escape(gate)}")
            lines.append("")
    else:
        lines.append("🎉 <b>All semester examinations completed!</b>\n")

    if completed:
        lines.append(f"<b>✅ COMPLETED ({len(completed)})</b>")
        comp_rows = [
            html.escape(f"{str(e.get('date') or '')[:5]}  {str(aliases.get(e.get('code'), e.get('code')))[:8]:<8} {e.get('code')}")
            for e in completed
        ]
        lines.append("<blockquote expandable><code>" + "\n".join(comp_rows) + "</code></blockquote>\n")

    lines.append(f"<i>Synced {html.escape(get_cache_freshness(data.get('timestamp')))} • 24/7 Cloud Assistant</i>")
    buttons = {
        "inline_keyboard": [
            [{"text": "🎯 View Targets", "callback_data": "cmd_targets"}, {"text": "📅 Schedule", "callback_data": "cmd_schedule"}, {"text": "🔄 Refresh", "callback_data": "refresh_exam"}]
        ]
    }
    _tg_deliver("\n".join(lines), msg_id=msg_id, reply_markup=buttons, edit_msg_id=edit_msg_id)


def handle_targets(msg_id: Optional[int] = None, edit_msg_id: Optional[int] = None) -> None:
    data = load_snapshot()
    courses = data.get("courses", [])
    aliases = data.get("course_aliases", {})
    course_map = {c.get("course_code"): c for c in courses}
    exams = data.get("exams", [])
    upcoming_codes = [e.get("code") for e in exams if e.get("days_until", 0) >= 0]

    lines = ["🎯 <b>EXTERNAL EXAM TARGETS</b>", "<i>Marks needed on theory paper (absolute 90/80/70):</i>\n"]
    lines.append("<b>⏳ UPCOMING PAPERS</b>")
    upcoming_rendered = 0
    for code in upcoming_codes:
        if code in course_map:
            c = course_map[code]
            alias = html.escape(str(aliases.get(code, code)))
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
                    fire = " 🔥" if ext_max > 0 and (needed / ext_max) >= 0.90 else ""
                    targets.append(f"{grade}: <b>{needed_str}/{ext_str}</b>{fire}")
            int_str = f"<i>(Int: {m:.1f}/{m_max:.0f})</i>" if m is not None else ""
            lines.append(f"• <b>{alias}</b> {int_str}")
            lines.append("  " + "  •  ".join(targets) + "\n")
            upcoming_rendered += 1

    if upcoming_rendered == 0:
        lines.append("• <i>No pending theory examinations.</i>\n")

    lines.append(f"<i>Synced {html.escape(get_cache_freshness(data.get('timestamp')))} • 24/7 Cloud Assistant</i>")
    buttons = {
        "inline_keyboard": [
            [{"text": "📝 Exam Schedule", "callback_data": "cmd_exam"}, {"text": "📊 Status", "callback_data": "cmd_status"}, {"text": "🔄 Sync", "callback_data": "cmd_sync"}]
        ]
    }
    _tg_deliver("\n".join(lines), msg_id=msg_id, reply_markup=buttons, edit_msg_id=edit_msg_id)


def handle_fees(msg_id: Optional[int] = None, edit_msg_id: Optional[int] = None) -> None:
    data = load_snapshot()
    fees = data.get("fees", {})
    alerts = fees.get("alerts") or []
    status_val = html.escape(str(fees.get("status", "No Fee Due ✅")))
    balance_val = html.escape(str(fees.get("balance", "₹0.00 (All Dues Cleared)")))
    reg_val = html.escape(str(fees.get("registration", "Semester 3 (Paid & Approved)")))

    lines = [
        "💳 <b>AMIZONE FEE STATUS</b>\n",
        f"• <b>Status:</b> {status_val}",
        f"• <b>Outstanding Balance:</b> {balance_val}",
        f"• <b>Registration:</b> {reg_val}",
    ]
    if alerts:
        lines.append("\n🔔 <b>Recent Fee Notes:</b>")
        for a in alerts[:4]:
            lines.append(f"• {html.escape(str(a))}")
    else:
        lines.append("\n<i>✨ Confirmed from portal: No pending semester dues.</i>")
    lines.append(f"<i>Synced {html.escape(get_cache_freshness(data.get('timestamp')))} • 24/7 Cloud Assistant</i>")
    buttons = {
        "inline_keyboard": [
            [{"text": "📊 Status", "callback_data": "cmd_status"}, {"text": "⚡ Quick Scan", "callback_data": "cmd_quick"}, {"text": "🔄 Sync", "callback_data": "cmd_sync"}]
        ]
    }
    _tg_deliver("\n".join(lines), msg_id=msg_id, reply_markup=buttons, edit_msg_id=edit_msg_id)


def handle_quick(msg_id: Optional[int] = None) -> None:
    """Dispatches fast Home dashboard scan to local Mac via Cloud Bridge (~4s)."""
    data = load_snapshot()
    freshness = get_cache_freshness(data.get("timestamp"))
    queue_mac_scan("quick", requested_by="telegram")

    if is_mac_online():
        text = (
            "⚡ <b>DISPATCHING QUICK SCAN TO MACBOOK</b>\n\n"
            "🟢 <b>MacBook Online &amp; Connected!</b>\n"
            "Scanning Amizone Home dashboard (attendance counters &amp; schedule)... (~4s)\n\n"
            "<i>You will receive a notification the moment the quick scan completes.</i>"
        )
        buttons = {
            "inline_keyboard": [
                [{"text": "📊 Cached Status", "callback_data": "cmd_status"}, {"text": "🚀 Full Audit", "callback_data": "cmd_now"}]
            ]
        }
        send_telegram(text, reply_to_message_id=msg_id, reply_markup=buttons)
    else:
        status_line = get_mac_status_text()
        text = (
            "⏳ <b>QUICK SCAN QUEUED</b>\n\n"
            f"{status_line}\n"
            "Your Mac is currently resting/sleeping with the lid closed. "
            "A fast home scan will run automatically the moment you wake or open your MacBook.\n\n"
            f"<i>Latest snapshot synced {html.escape(freshness)}.</i>"
        )
        buttons = {
            "inline_keyboard": [
                [{"text": "🩺 Bridge Health", "callback_data": "cmd_health"}, {"text": "📊 Cached Status", "callback_data": "cmd_status"}]
            ]
        }
        send_telegram(text, reply_to_message_id=msg_id, reply_markup=buttons)
        handle_sync(msg_id=None)


def handle_now(msg_id: Optional[int] = None) -> None:
    """Dispatches full 10-tab deep audit to local Mac via Cloud Bridge (~18s)."""
    data = load_snapshot()
    freshness = get_cache_freshness(data.get("timestamp"))
    queue_mac_scan("full", requested_by="telegram")

    if is_mac_online():
        text = (
            "🚀 <b>DISPATCHING FULL AUDIT TO MACBOOK</b>\n\n"
            "🟢 <b>MacBook Online &amp; Connected!</b>\n"
            "Initiating deep 10-tab crawl on Amizone... (~18s)\n\n"
            "<i>You will receive a notification the moment the full audit finishes.</i>"
        )
        buttons = {
            "inline_keyboard": [
                [{"text": "📊 Cached Status", "callback_data": "cmd_status"}, {"text": "⚡ Quick Scan", "callback_data": "cmd_quick"}]
            ]
        }
        send_telegram(text, reply_to_message_id=msg_id, reply_markup=buttons)
    else:
        status_line = get_mac_status_text()
        text = (
            "⏳ <b>FULL AUDIT QUEUED</b>\n\n"
            f"{status_line}\n"
            "Your Mac is currently resting/sleeping with the lid closed. "
            "A deep live audit will run automatically the moment you wake or open your MacBook.\n\n"
            f"<i>Latest snapshot synced {html.escape(freshness)}.</i>"
        )
        buttons = {
            "inline_keyboard": [
                [{"text": "🩺 Bridge Health", "callback_data": "cmd_health"}, {"text": "📊 Cached Status", "callback_data": "cmd_status"}]
            ]
        }
        send_telegram(text, reply_to_message_id=msg_id, reply_markup=buttons)
        handle_sync(msg_id=None)


def handle_help(msg_id: Optional[int] = None, edit_msg_id: Optional[int] = None) -> None:
    """Displays comprehensive interactive command manual."""
    lines = [
        "🦅 <b>AMIZONE AUDITOR — AVAILABLE COMMANDS</b>\n",
        "• <b>/status</b> — Attendance breakdown, % standing &amp; internal marks",
        "• <b>/schedule</b> — Today &amp; tomorrow timetable, exams &amp; holidays",
        "• <b>/exam</b> — Examination schedule, countdown, seating room &amp; gate",
        "• <b>/targets</b> — External theory marks needed for A+, A, and B+",
        "• <b>/predict &lt;course&gt; &lt;skips&gt;</b> — Simulate skipping classes (or just type <code>Java 2</code>)",
        "• <b>/fees</b> — Fee clearance status &amp; outstanding semester dues",
        "• <b>/sync</b> — Snapshot memory, recent changes &amp; Mac bridge status",
        "• <b>/health</b> — Render server checkup, cron pings &amp; watchdog status",
        "• <b>/quick</b> — Fast 4s scan of Home dashboard",
        "• <b>/now</b> — Full 18s deep crawl of all 10 portal tabs",
        "• <b>/help</b> — Display this command guide\n",
        "<i>⚡ Zero Mac battery drain • Served 24/7 from Render Cloud</i>",
    ]
    buttons = {
        "inline_keyboard": [
            [{"text": "📊 Status", "callback_data": "cmd_status"}, {"text": "📅 Schedule", "callback_data": "cmd_schedule"}, {"text": "📝 Exams", "callback_data": "cmd_exam"}],
            [{"text": "🔮 Predict Skips", "callback_data": "cmd_predict"}, {"text": "🩺 Health", "callback_data": "cmd_health"}, {"text": "🔄 Sync", "callback_data": "cmd_sync"}],
            [{"text": "⚡ Quick Scan", "callback_data": "cmd_quick"}, {"text": "🚀 Full Audit", "callback_data": "cmd_now"}],
        ]
    }
    _tg_deliver("\n".join(lines), msg_id=msg_id, reply_markup=buttons, edit_msg_id=edit_msg_id)


# =========================================================================
# FASTAPI ENDPOINTS
# =========================================================================

@app.get("/")
@app.get("/health")
def health(request: Request):
    try:
        ua = (request.headers.get("user-agent") or "").strip()
        if not ua.startswith("AmizoneMacBridge"):
            HEALTH_STATE["last_external_ping"] = time.time()
            HEALTH_STATE["last_ping_ua"] = ua or "External Monitor"
            HEALTH_STATE["external_ping_count"] = int(HEALTH_STATE.get("external_ping_count") or 0) + 1
    except Exception:
        pass

    data = load_snapshot()
    last_hb = MAC_STATE.get("last_heartbeat", 0.0)
    now_ts = time.time()
    diff = now_ts - last_hb if last_hb > 0 else None
    last_ext = float(HEALTH_STATE.get("last_external_ping") or 0.0)
    ext_diff = round(now_ts - last_ext, 1) if last_ext > 0 else None
    return {
        "status": "online",
        "service": "AmizoneAuditor 24/7 Cloud Assistant",
        "uptime_seconds": round(now_ts - SERVER_STARTED_AT, 1),
        "cached_snapshot_time": data.get("timestamp"),
        "courses_tracked": len(data.get("courses", [])),
        "mac_online": is_mac_online(),
        "mac_seconds_ago": round(diff, 1) if diff is not None else None,
        "mac_status_text": get_mac_status_text(),
        "last_external_ping_ago_sec": ext_diff,
        "last_ping_source": HEALTH_STATE.get("last_ping_ua") or None,
        "external_ping_count": int(HEALTH_STATE.get("external_ping_count") or 0),
    }


@app.get("/set-webhook")
def setup_webhook(request: Request):
    """Convenience endpoint to configure Telegram Webhook in one click."""
    if not TELEGRAM_BOT_TOKEN:
        raise HTTPException(status_code=400, detail="TELEGRAM_BOT_TOKEN environment variable not set")
    
    host_url = str(request.base_url).rstrip("/")
    webhook_url = f"{host_url}/telegram"
    tg_url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/setWebhook?url={urllib.parse.quote(webhook_url)}"
    
    try:
        req = urllib.request.Request(tg_url, headers={"User-Agent": "AmizoneCloudBot/3.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return {"configured_webhook": webhook_url, "telegram_response": data}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to set webhook: {e}")


@app.post("/sync-snapshot")
async def update_snapshot(request: Request, x_sync_secret: Optional[str] = Header(None)):
    """Receives JSON sync snapshot pushed by your local Mac."""
    if SYNC_SECRET and x_sync_secret != SYNC_SECRET:
        raise HTTPException(status_code=403, detail="Invalid sync secret")
    
    global snapshot_cache
    try:
        prev_snapshot = dict(snapshot_cache) if snapshot_cache else load_snapshot()
        payload = await request.json()

        # Detect live deltas between prev_snapshot and incoming payload for widget alerts
        att_thresh, _ = _get_thresholds(payload)
        aliases = payload.get("course_aliases") or {}
        prev_map = {c.get("course_code"): c for c in (prev_snapshot.get("courses") or []) if c.get("course_code")}
        detected_diffs: List[str] = []
        dropped_lines: List[str] = []

        for c in payload.get("courses") or []:
            code = c.get("course_code", "")
            alias = aliases.get(code, code)
            tot = int(c.get("total") or 0)
            att = int(c.get("attended") or 0)
            pct = float(c.get("percentage") or 0.0)
            m_val = c.get("internal_marks")
            prev_c = prev_map.get(code)
            if prev_c:
                p_att = int(prev_c.get("attended") or 0)
                p_tot = int(prev_c.get("total") or 0)
                if p_tot > 0 and (att != p_att or tot != p_tot):
                    detected_diffs.append(f"{alias}: Attendance {p_att}/{p_tot} → {att}/{tot} ({pct:.1f}%)")
                p_mark = prev_c.get("internal_marks")
                if m_val is not None and p_mark is not None and abs(float(m_val) - float(p_mark)) >= 0.01:
                    detected_diffs.append(f"{alias}: Internal {float(p_mark):.1f} → {float(m_val):.1f}")
                elif m_val is not None and p_mark is None:
                    detected_diffs.append(f"{alias}: Internal marks posted ({float(m_val):.1f})")

            if tot > 0 and pct < att_thresh:
                prev_pct = float(prev_c.get("percentage") or 100.0) if prev_c and int(prev_c.get("total") or 0) > 0 else 100.0
                if prev_pct >= att_thresh:
                    t_dec = att_thresh / 100.0
                    needed = max(1, math.ceil((t_dec * tot - att) / (1.0 - t_dec))) if t_dec < 1.0 else 1
                    dropped_lines.append(f"• <b>{html.escape(alias)} ({html.escape(code)})</b>: {pct:.2f}% ({att}/{tot}) — attend next <b>{needed}</b>")

        # Fee status / balance change detection
        prev_fees = prev_snapshot.get("fees") or {}
        new_fees = payload.get("fees") or {}
        if prev_fees and new_fees:
            if new_fees.get("status") != prev_fees.get("status") or new_fees.get("balance") != prev_fees.get("balance"):
                fee_diff = f"Fees updated: {new_fees.get('status', '')} ({new_fees.get('balance', '')})".strip()
                detected_diffs.append(fee_diff)
                if isinstance(payload.get("fees"), dict):
                    payload["fees"]["has_alert"] = True
                    existing_alerts = list(payload["fees"].get("alerts") or [])
                    if fee_diff not in existing_alerts:
                        existing_alerts.insert(0, fee_diff)
                    payload["fees"]["alerts"] = existing_alerts[:6]
                    payload["fees"]["last_changed"] = payload.get("timestamp") or datetime.now(timezone.utc).isoformat()

        # Exam schedule / venue change detection
        prev_exams = {e.get("code"): e for e in (prev_snapshot.get("exams") or []) if e.get("code")}
        for ex in payload.get("exams") or []:
            ex_code = ex.get("code", "")
            p_ex = prev_exams.get(ex_code)
            if not p_ex and ex_code:
                detected_diffs.append(f"New exam added: {aliases.get(ex_code, ex_code)} ({ex.get('date', '')})")
            elif p_ex and (ex.get("seating") or "") != (p_ex.get("seating") or "") and ex.get("seating"):
                detected_diffs.append(f"Venue updated for {aliases.get(ex_code, ex_code)}: {ex.get('seating')}")

        # Merge detected_diffs into recent_changes for widget alerts
        rc = payload.get("recent_changes")
        if detected_diffs:
            existing_items = list(rc.get("items") or []) if isinstance(rc, dict) else []
            merged = list(dict.fromkeys(existing_items + detected_diffs))[:8]
            payload["recent_changes"] = {
                "timestamp": payload.get("timestamp") or datetime.now(timezone.utc).isoformat(),
                "items": merged,
            }

        snapshot_cache = payload
        with open(SNAPSHOT_PATH, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        logger.info(f"Snapshot updated successfully! Courses: {len(payload.get('courses', []))}")

        if dropped_lines and TELEGRAM_BOT_TOKEN:
            send_telegram(
                f"⚠️ <b>ATTENDANCE DROP ALERT (&lt; {att_thresh:g}%)</b>\n\n"
                + "\n".join(dropped_lines)
            )

        return {"ok": True, "timestamp": payload.get("timestamp")}
    except Exception as e:
        logger.error(f"Failed to save snapshot: {e}")
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/mac/heartbeat")
async def mac_heartbeat(request: Request, x_sync_secret: Optional[str] = Header(None)):
    """Heartbeat endpoint polled by the Mac background bridge agent."""
    if SYNC_SECRET and x_sync_secret != SYNC_SECRET:
        raise HTTPException(status_code=403, detail="Invalid sync secret")

    load_pending_state()
    try:
        hb_payload = await request.json()
    except Exception:
        hb_payload = {}

    lid_closed = bool(hb_payload.get("lid_closed", False))
    if not lid_closed:
        now_hb = time.time()
        MAC_STATE["last_heartbeat"] = now_hb
        WATCHDOG_STATE["last_mac_seen"] = now_hb
        if WATCHDOG_STATE.get("bridge_stale_alert_sent"):
            WATCHDOG_STATE["bridge_stale_alert_sent"] = False
            save_watchdog_state()
            if TELEGRAM_BOT_TOKEN:
                send_telegram("🟢 <b>MacBook Bridge Back Online!</b>\nHeartbeat restored — queued remote scans & live sync active.")
        elif now_hb - float(WATCHDOG_STATE.get("last_saved_at") or 0.0) >= 300:
            save_watchdog_state()

    command = "idle"
    pending = MAC_STATE.get("pending_scan")
    # Defer dispatching queued remote scans during closed-lid DarkWake until lid opens
    if pending and not lid_closed:
        command = "crawl_quick" if pending == "quick" else "crawl_full"
        MAC_STATE["pending_scan"] = None
        MAC_STATE["scan_status"] = "running"
        save_pending_state()
        logger.info(f"[Bridge] Dispatched '{command}' command to local Mac agent.")

    return {
        "ok": True,
        "command": command,
        "timestamp": time.time(),
        "scan_status": MAC_STATE.get("scan_status", "idle"),
    }


def _verify_widget_secret(secret: Optional[str], x_sync_secret: Optional[str]) -> str:
    """Validate optional ?secret= or x-sync-secret header against configured SYNC_SECRET."""
    provided = (secret or x_sync_secret or "").strip()
    if SYNC_SECRET and provided != SYNC_SECRET:
        raise HTTPException(status_code=403, detail="Invalid widget secret")
    return provided


def _parse_class_slot(raw_slot: Any, aliases: Dict[str, str], ref_dt: datetime) -> Dict[str, Any]:
    """Normalize dict or raw Amizone timetable line into structured slot with start/end bounds."""
    if isinstance(raw_slot, dict):
        time_str = str(raw_slot.get("time") or "").strip() or None
        course_str = str(raw_slot.get("course") or "Class").strip()
        room_str = str(raw_slot.get("room") or "").strip() or None
        faculty_str = str(raw_slot.get("faculty") or "").strip() or None
    else:
        remaining = str(raw_slot).strip()
        time_str = None
        room_str = None
        faculty_str = None

        t_pat = r"(?:[01]?\d|2[0-3]):[0-5]\d(?:\s*(?:AM|PM|am|pm))?(?:\s*[-–to]+\s*(?:[01]?\d|2[0-3]):[0-5]\d(?:\s*(?:AM|PM|am|pm))?)?"
        t_m = re.search(t_pat, remaining)
        if t_m:
            time_str = t_m.group(0).strip()
            remaining = (remaining[:t_m.start()] + " " + remaining[t_m.end():]).strip()

        r_pat = r"\((?:Room[^)]*|Lab[^)]*|[A-Z]\d[\-\s]\d{2,4}[^)]*)\)|(?:Room(?:\s*No)?\s*[:\-]?\s*[A-Za-z0-9\-]+)"
        r_m = re.search(r_pat, remaining, re.IGNORECASE)
        if r_m:
            room_str = r_m.group(0).strip("() ")
            remaining = (remaining[:r_m.start()] + " " + remaining[r_m.end():]).strip()

        course_str = re.sub(r"\s{2,}", " ", remaining.replace("|", " ").strip(" -–:•\t")) or str(raw_slot).strip()

    short_alias = course_str
    for code, al in aliases.items():
        if code.lower() in course_str.lower():
            short_alias = al
            break
    else:
        short_alias = " ".join(course_str.split()[:2])

    start_dt = None
    end_dt = None
    if time_str:
        parts = [p.strip() for p in re.split(r"[-–]", time_str) if p.strip()]
        if parts:
            for fmt in ("%H:%M", "%I:%M %p", "%I:%M%p"):
                try:
                    t_only = datetime.strptime(parts[0].upper(), fmt)
                    start_dt = ref_dt.replace(hour=t_only.hour, minute=t_only.minute, second=0, microsecond=0)
                    break
                except ValueError:
                    continue
        if start_dt and len(parts) > 1:
            for fmt in ("%H:%M", "%I:%M %p", "%I:%M%p"):
                try:
                    t_end = datetime.strptime(parts[1].upper(), fmt)
                    end_dt = ref_dt.replace(hour=t_end.hour, minute=t_end.minute, second=0, microsecond=0)
                    break
                except ValueError:
                    continue
        if start_dt and not end_dt:
            end_dt = start_dt + timedelta(minutes=55)

    return {
        "time": time_str,
        "course": course_str,
        "alias": short_alias,
        "room": room_str,
        "faculty": faculty_str,
        "start_iso": start_dt.isoformat() if start_dt else None,
        "end_iso": end_dt.isoformat() if end_dt else None,
        "_start_dt": start_dt,
        "_end_dt": end_dt,
    }


def _grouped_to_legacy_slot(gc: Dict[str, Any], aliases: Dict[str, str], ref_dt: datetime) -> Dict[str, Any]:
    """Build legacy _parse_class_slot-compatible dict from a grouped class record."""
    st = gc.get("start")
    en = gc.get("end")
    time_str = f"{st} - {en}" if st and en else (st or None)
    code = gc.get("course_code") or ""
    title = gc.get("title") or ""
    course_str = f"{code} - {title}" if code and title and not title.upper().startswith(code.upper()) else (title or code or "Class")
    al = gc.get("alias") or (aliases.get(code) if code else None) or (" ".join(course_str.split()[:2]))
    parsed_times = _parse_class_slot({"time": time_str, "course": course_str, "room": gc.get("room"), "faculty": gc.get("faculty_name")}, aliases, ref_dt)
    parsed_times["alias"] = al
    return parsed_times


def _reconcile_today_schedule(schedule_data: Dict[str, Any], aliases: Dict[str, str], ref_dt: datetime) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Resolve today and tomorrow lectures cleanly even across stale midnight snapshots."""
    today_prefix = ref_dt.strftime("%A, %d")
    tom_dt = ref_dt + timedelta(days=1)
    tom_prefix = tom_dt.strftime("%A, %d")

    snap_today = schedule_data.get("today") or {}
    snap_tom = schedule_data.get("tomorrow") or {}

    if str(snap_today.get("date") or "").startswith(today_prefix[:6]):
        src_today = snap_today
    elif str(snap_tom.get("date") or "").startswith(today_prefix[:6]):
        src_today = snap_tom
    else:
        src_today = snap_today

    if str(snap_tom.get("date") or "").startswith(tom_prefix[:6]):
        src_tom = snap_tom
    else:
        src_tom = {}

    raw_today = src_today.get("grouped_classes") if src_today.get("grouped_classes") is not None else (src_today.get("classes") or [])
    raw_tom = src_tom.get("grouped_classes") if src_tom.get("grouped_classes") is not None else (src_tom.get("classes") or [])

    today_grouped = group_schedule_items(raw_today, aliases)
    tom_grouped = group_schedule_items(raw_tom, aliases)
    today_parsed = [_grouped_to_legacy_slot(gc, aliases, ref_dt) for gc in today_grouped]
    tom_parsed = [_grouped_to_legacy_slot(gc, aliases, tom_dt) for gc in tom_grouped]
    return today_parsed, tom_parsed, today_grouped, tom_grouped


def _parse_schedule_day_date_ist(raw: Optional[str], ref_dt: datetime) -> Optional[datetime]:
    """Parse a schedule day string like 'Monday, 14 Dec 2026' into a naive IST midnight datetime."""
    if not raw:
        return None
    s = str(raw).strip()
    if not s:
        return None
    for fmt in ("%A, %d %b %Y", "%A, %d %B %Y", "%a, %d %b %Y", "%Y-%m-%d", "%d/%m/%Y", "%B %d, %Y", "%d %b %Y"):
        try:
            dt = datetime.strptime(s, fmt)
            return dt.replace(hour=0, minute=0, second=0, microsecond=0)
        except ValueError:
            continue
    for fmt in ("%a %d %b", "%A, %d %b", "%d %b"):
        try:
            dt = datetime.strptime(s, fmt)
            return dt.replace(year=ref_dt.year, hour=0, minute=0, second=0, microsecond=0)
        except ValueError:
            continue
    return None


def _parse_clock_on_day_ist(raw: Optional[str], day_dt: datetime) -> Optional[datetime]:
    if not raw:
        return None
    s = str(raw).strip().upper()
    if not s:
        return None
    for fmt in ("%H:%M", "%I:%M %p", "%I:%M%p"):
        try:
            t_only = datetime.strptime(s, fmt)
            return day_dt.replace(hour=t_only.hour, minute=t_only.minute, second=0, microsecond=0)
        except ValueError:
            continue
    return None


def compute_schedule_clock_state(
    schedule_data: Dict[str, Any],
    aliases: Dict[str, str],
    cur_ist: datetime,
    snapshot_ts: Optional[str] = None,
) -> Dict[str, Any]:
    """Single source of truth for NOW / NEXT / none across Today and Tomorrow in Asia/Kolkata."""
    if cur_ist.tzinfo is not None:
        cur_ist = cur_ist.astimezone(timezone(timedelta(hours=5, minutes=30))).replace(tzinfo=None)

    snap_today = schedule_data.get("today") or {}
    snap_tom = schedule_data.get("tomorrow") or {}

    d_today = _parse_schedule_day_date_ist(snap_today.get("date"), cur_ist) or cur_ist.replace(hour=0, minute=0, second=0, microsecond=0)
    d_tom = _parse_schedule_day_date_ist(snap_tom.get("date"), cur_ist) or (d_today + timedelta(days=1))

    raw_today = snap_today.get("grouped_classes") if snap_today.get("grouped_classes") is not None else (snap_today.get("classes") or [])
    raw_tom = snap_tom.get("grouped_classes") if snap_tom.get("grouped_classes") is not None else (snap_tom.get("classes") or [])

    today_grouped = group_schedule_items(raw_today, aliases)
    tom_grouped = group_schedule_items(raw_tom, aliases)

    merged: List[Dict[str, Any]] = []
    for day_key, day_dt, grp_list in (("today", d_today, today_grouped), ("tomorrow", d_tom, tom_grouped)):
        for idx, gc in enumerate(grp_list):
            st_dt = _parse_clock_on_day_ist(gc.get("start"), day_dt)
            en_dt = _parse_clock_on_day_ist(gc.get("end"), day_dt) if st_dt else None
            if st_dt and not en_dt:
                en_dt = st_dt + timedelta(minutes=55)
            if st_dt and en_dt and en_dt <= st_dt:
                en_dt = en_dt + timedelta(days=1)
            if st_dt:
                gc["start_iso"] = f"{st_dt.strftime('%Y-%m-%dT%H:%M:%S')}+05:30"
                gc["end_iso"] = f"{en_dt.strftime('%Y-%m-%dT%H:%M:%S')}+05:30"
            if st_dt and en_dt and en_dt > st_dt:
                merged.append({
                    "order": len(merged),
                    "day_key": day_key,
                    "day_dt": day_dt,
                    "idx": idx,
                    "gc": gc,
                    "start_dt": st_dt,
                    "end_dt": en_dt,
                })

    merged.sort(key=lambda item: (item["start_dt"], item["order"]))
    cur_day = cur_ist.replace(hour=0, minute=0, second=0, microsecond=0)
    server_now_iso = f"{cur_ist.strftime('%Y-%m-%dT%H:%M:%S')}+05:30"

    def _slot_meta(entry: Dict[str, Any]) -> Dict[str, Any]:
        gc = entry["gc"]
        code = gc.get("course_code") or ""
        title = gc.get("title") or ""
        course_str = f"{code} - {title}" if code and title and not title.upper().startswith(code.upper()) else (title or code or "Class")
        al = gc.get("alias") or (aliases.get(code) if code else None) or (" ".join(course_str.split()[:2]))
        st_s = gc.get("start") or ""
        en_s = gc.get("end") or ""
        time_str = f"{st_s} - {en_s}" if st_s and en_s else (st_s or "Today")
        return {
            "course": course_str,
            "alias": al,
            "time": time_str,
            "room": gc.get("room"),
            "faculty": gc.get("faculty_name"),
            "start_iso": gc.get("start_iso"),
            "end_iso": gc.get("end_iso"),
        }

    # 1. Active class in progress: start <= now < end
    active = next((m for m in merged if m["start_dt"] <= cur_ist < m["end_dt"]), None)
    if active:
        meta = _slot_meta(active)
        total_s = max(1.0, (active["end_dt"] - active["start_dt"]).total_seconds())
        ends_in = max(0.0, (active["end_dt"] - cur_ist).total_seconds())
        progress = max(0.0, min(1.0, (cur_ist - active["start_dt"]).total_seconds() / total_s))
        mins = max(1, math.ceil(ends_in / 60.0))
        hrs, rem_m = divmod(mins, 60)
        cd_str = f"{hrs}h {rem_m}m left" if hrs else f"{rem_m}m left"
        return {
            "tz": "Asia/Kolkata",
            "tz_offset_min": 330,
            "server_now_iso": server_now_iso,
            "state": "in_progress",
            "is_in_progress": True,
            "day_offset": 0,
            "day_key": active["day_key"],
            "when_label": f"Today, {active['start_dt'].strftime('%H:%M')}",
            "ends_in_sec": int(ends_in),
            "progress": round(progress, 4),
            "countdown_str": cd_str,
            "target_iso": meta["end_iso"],
            "today_grouped": today_grouped,
            "tomorrow_grouped": tom_grouped,
            "today_date_iso": d_today.strftime("%Y-%m-%d"),
            "tomorrow_date_iso": d_tom.strftime("%Y-%m-%d"),
            **meta,
        }

    # 2. Earliest upcoming class across Today then Tomorrow
    upcoming = next((m for m in merged if m["end_dt"] > cur_ist), None)
    if upcoming:
        meta = _slot_meta(upcoming)
        starts_in = max(0.0, (upcoming["start_dt"] - cur_ist).total_seconds())
        day_offset = (upcoming["day_dt"] - cur_day).days
        when_day = "Today" if day_offset == 0 else ("Tomorrow" if day_offset == 1 else upcoming["day_dt"].strftime("%A"))
        mins = max(1, math.ceil(starts_in / 60.0))
        hrs, rem_m = divmod(mins, 60)
        cd_str = f"{hrs}h {rem_m}m" if hrs else f"{rem_m}m"
        return {
            "tz": "Asia/Kolkata",
            "tz_offset_min": 330,
            "server_now_iso": server_now_iso,
            "state": "upcoming",
            "is_in_progress": False,
            "day_offset": day_offset,
            "day_key": upcoming["day_key"],
            "when_label": f"{when_day}, {upcoming['start_dt'].strftime('%H:%M')}",
            "starts_in_sec": int(starts_in),
            "progress": 0.0,
            "countdown_str": cd_str,
            "target_iso": meta["start_iso"],
            "today_grouped": today_grouped,
            "tomorrow_grouped": tom_grouped,
            "today_date_iso": d_today.strftime("%Y-%m-%d"),
            "tomorrow_date_iso": d_tom.strftime("%Y-%m-%d"),
            **meta,
        }

    # 3. No remaining classes
    is_stale = False
    if snapshot_ts:
        try:
            ts_dt = datetime.fromisoformat(str(snapshot_ts))
            if ts_dt.tzinfo is not None:
                ts_dt = ts_dt.astimezone(timezone(timedelta(hours=5, minutes=30))).replace(tzinfo=None)
            is_stale = (cur_ist - ts_dt).total_seconds() > 86400
        except Exception:
            pass
    reason = "Snapshot is stale" if is_stale else "No more classes in the last sync"
    return {
        "tz": "Asia/Kolkata",
        "tz_offset_min": 330,
        "server_now_iso": server_now_iso,
        "state": "none",
        "is_in_progress": False,
        "reason": reason,
        "today_grouped": today_grouped,
        "tomorrow_grouped": tom_grouped,
        "today_date_iso": d_today.strftime("%Y-%m-%d"),
        "tomorrow_date_iso": d_tom.strftime("%Y-%m-%d"),
    }


def build_widget_payload(now_ist: Optional[datetime] = None, secret_token: str = "") -> Dict[str, Any]:
    """Assemble clean, flat JSON tailored for Android KWGT widgets and mobile PWA."""
    cur = now_ist or datetime.now(timezone(timedelta(hours=5, minutes=30))).replace(tzinfo=None)
    if cur.tzinfo is not None:
        cur = cur.replace(tzinfo=None)

    data = load_snapshot()
    data = _refresh_cached_exam_state(data, now_ist=cur)
    aliases = data.get("course_aliases") or {}
    raw_courses = data.get("courses") or []
    att_thresh, green_thresh = _get_thresholds(data)

    active_courses: List[Dict[str, Any]] = []
    exempt_courses: List[Dict[str, Any]] = []
    for c in raw_courses:
        code = c.get("course_code", "")
        name = c.get("course_name", code)
        alias = aliases.get(code, name)
        att = int(c.get("attended") or 0)
        tot = int(c.get("total") or 0)
        pct = float(c.get("percentage") or 0.0)
        m_val = c.get("internal_marks")
        m_max = c.get("internal_max")

        if m_val is not None and m_max:
            m_str = f"{int(m_val) if float(m_val).is_integer() else round(float(m_val), 1)}/{int(m_max) if float(m_max).is_integer() else round(float(m_max), 1)}"
        else:
            m_str = "--"

        if tot == 0:
            exempt_courses.append({
                "code": code,
                "alias": alias,
                "name": name,
                "internal_str": m_str,
            })
            continue

        skips = compute_safe_skips(att, tot, att_thresh)
        if pct >= att_thresh:
            skip_label = f"+{skips} safe"
        else:
            t_dec = att_thresh / 100.0
            needed = max(1, math.ceil((t_dec * tot - att) / (1.0 - t_dec))) if t_dec < 1.0 else 1
            skip_label = f"Need {needed}"
            skips = -needed

        color_hex = "#32C738" if pct >= green_thresh else ("#FBBF24" if pct >= att_thresh else "#EF4444")
        active_courses.append({
            "code": code,
            "alias": alias,
            "name": name,
            "attended": att,
            "total": tot,
            "fraction": f"{att}/{tot}",
            "pct": round(pct, 2),
            "pct_str": f"{pct:.2f}%",
            "pct_short": f"{pct:.1f}%",
            "safe_skips": skips,
            "safe_skips_label": skip_label,
            "internal_str": m_str,
            "color_hex": color_hex,
        })

    active_courses.sort(key=lambda x: x["pct"])
    low_courses = [c for c in active_courses if c["pct"] < att_thresh]
    min_course = active_courses[0] if active_courses else None

    today_slots, tom_slots, _, _ = _reconcile_today_schedule(data.get("schedule") or {}, aliases, cur)
    clock_state = compute_schedule_clock_state(
        data.get("schedule") or {},
        aliases,
        cur,
        snapshot_ts=data.get("timestamp"),
    )
    today_grouped = clock_state["today_grouped"]
    tom_grouped = clock_state["tomorrow_grouped"]

    next_period = None
    if clock_state["state"] in ("in_progress", "upcoming"):
        next_period = {
            "course": clock_state["course"],
            "alias": clock_state["alias"],
            "time": clock_state["time"],
            "room": clock_state["room"],
            "faculty": clock_state["faculty"],
            "is_in_progress": clock_state["is_in_progress"],
            "countdown_str": clock_state["countdown_str"],
            "start_iso": clock_state["start_iso"],
            "end_iso": clock_state["end_iso"],
            "day_offset": clock_state["day_offset"],
            "when_label": clock_state["when_label"],
        }

    exams = data.get("exams") or []
    next_exam = data.get("next_exam")
    next_exam_out = None
    if next_exam:
        nx_code = next_exam.get("code", "")
        loc, gate = format_clean_venue(next_exam.get("seating") or "")
        venue_clean = f"{loc} • {gate}" if gate else (loc if loc != "Venue not allocated yet" else "")
        next_exam_out = {
            "code": nx_code,
            "alias": aliases.get(nx_code, nx_code),
            "title": next_exam.get("title", ""),
            "date": next_exam.get("date", ""),
            "time": next_exam.get("time", ""),
            "time_12h": format_time_12h(next_exam.get("time", "")),
            "mode": next_exam.get("mode", "Regular"),
            "days_until": next_exam.get("days_until", 0),
            "status": next_exam.get("status", ""),
            "venue": venue_clean or (next_exam.get("seating") or ""),
        }

    # Priority Cascade matching Mac Menu Bar Widget
    if next_exam_out and next_exam_out["days_until"] == 0:
        hero = {
            "mode": "exam_today",
            "badge": f"EXAM TODAY • {next_exam_out['time_12h'] or next_exam_out['time']}",
            "title": f"{next_exam_out['code']} — {next_exam_out['title']}",
            "subtitle": next_exam_out["venue"],
            "pill": next_exam_out["alias"],
            "pill_value": f"Today {next_exam_out['time_12h']}",
        }
    elif next_period:
        hero = {
            "mode": "period",
            "badge": f"{'CURRENT PERIOD' if next_period['is_in_progress'] else 'NEXT PERIOD'} • {next_period['time']}",
            "title": next_period["course"],
            "subtitle": next_period["room"] or "",
            "pill": next_period["alias"],
            "pill_value": next_period["countdown_str"] or next_period["time"],
        }
    elif next_exam_out and next_exam_out["days_until"] <= 7:
        d = next_exam_out["days_until"]
        hero = {
            "mode": "exam_upcoming",
            "badge": f"NEXT EXAM IN {d}D • {next_exam_out['date']}",
            "title": f"{next_exam_out['code']} — {next_exam_out['title']}",
            "subtitle": next_exam_out["venue"],
            "pill": next_exam_out["alias"],
            "pill_value": f"in {d}d",
        }
    else:
        hero = {
            "mode": "clear",
            "badge": "ALL CLEAR",
            "title": "",
            "subtitle": "",
            "pill": "All Clear",
            "pill_value": min_course["pct_short"] if min_course else "OK",
        }

    clean_today = [{k: v for k, v in s.items() if not k.startswith("_")} for s in today_slots]
    clean_tom = [{k: v for k, v in s.items() if not k.startswith("_")} for s in tom_slots]
    fees = data.get("fees") or {}
    fees_alerts = list(fees.get("alerts") or [])
    fees_has_alert = bool(fees.get("has_alert") or fees_alerts or ("alert" in str(fees.get("status", "")).lower()) or ("due" in str(fees.get("status", "")).lower() and "no fee due" not in str(fees.get("status", "")).lower()))

    # Build dedicated Internal Marks summary & per-course targets across active + exempt courses
    marks_items: List[Dict[str, Any]] = []
    tot_obt = 0.0
    tot_max = 0.0
    for c in raw_courses:
        code = c.get("course_code", "")
        name = c.get("course_name", code)
        alias = aliases.get(code, name)
        m_val = c.get("internal_marks")
        m_max = c.get("internal_max")
        if m_val is not None and m_max and float(m_max) > 0:
            mv = float(m_val)
            mx = float(m_max)
            tot_obt += mv
            tot_max += mx
            m_pct = round((mv / mx) * 100.0, 1)
            mv_s = str(int(mv)) if mv.is_integer() else f"{mv:.1f}"
            mx_s = str(int(mx)) if mx.is_integer() else f"{mx:.1f}"
            ext_max = 100.0 - mx
            targets_list = []
            if ext_max > 0:
                ext_s = str(int(ext_max)) if ext_max.is_integer() else f"{ext_max:.1f}"
                for g, th in [("A+", 90.0), ("A", 80.0), ("B+", 70.0)]:
                    need = th - mv
                    if need <= 0:
                        targets_list.append(f"{g}: Safe")
                    elif need <= ext_max:
                        n_s = str(int(need)) if need.is_integer() else f"{need:.1f}"
                        targets_list.append(f"{g}: {n_s}/{ext_s}")
            col = "#32C738" if m_pct >= 85.0 else ("#FBBF24" if m_pct >= 70.0 else "#EF4444")
            marks_items.append({
                "code": code,
                "alias": alias,
                "name": name,
                "obtained": mv,
                "max": mx,
                "pct": m_pct,
                "score_str": f"{mv_s}/{mx_s}",
                "pct_str": f"{m_pct:.1f}%",
                "color_hex": col,
                "targets_str": " • ".join(targets_list),
            })
        else:
            marks_items.append({
                "code": code,
                "alias": alias,
                "name": name,
                "obtained": None,
                "max": None,
                "pct": -1.0,
                "score_str": "--",
                "pct_str": "Pending",
                "color_hex": "#64748B",
                "targets_str": "",
            })
    marks_items.sort(key=lambda x: x["pct"], reverse=True)
    avg_marks_pct = round((tot_obt / tot_max) * 100.0, 1) if tot_max > 0 else 0.0
    tot_obt_s = str(int(tot_obt)) if tot_obt.is_integer() else f"{tot_obt:.1f}"
    tot_max_s = str(int(tot_max)) if tot_max.is_integer() else f"{tot_max:.1f}"

    # Recent changes banner payload (valid for 24h)
    raw_rc = data.get("recent_changes") or {}
    rc_items = list(raw_rc.get("items") or [])
    rc_ts = raw_rc.get("timestamp")
    rc_active = False
    if rc_items and rc_ts:
        try:
            rc_dt = datetime.fromisoformat(str(rc_ts))
            if rc_dt.tzinfo is None:
                rc_dt = rc_dt.replace(tzinfo=timezone.utc)
            rc_active = (datetime.now(timezone.utc) - rc_dt).total_seconds() < 86400
        except Exception:
            rc_active = True
    elif rc_items:
        rc_active = True

    month_holidays = _extract_month_holidays(data, cur)
    q_sec = f"?secret={urllib.parse.quote(secret_token)}" if secret_token else ""

    return {
        "ok": True,
        "status": "ALERT" if (low_courses or fees_has_alert) else "ALL CLEAR",
        "is_all_clear": len(low_courses) == 0 and not fees_has_alert,
        "freshness": get_cache_freshness(data.get("timestamp")),
        "timestamp": data.get("timestamp"),
        "mac_online": is_mac_online(),
        "mac_status": "Online" if is_mac_online() else "Sleeping",
        "min_pct": min_course["pct"] if min_course else 100.0,
        "min_pct_str": min_course["pct_short"] if min_course else "100%",
        "lowest_course": min_course["alias"] if min_course else "",
        "ok_count": len([c for c in active_courses if c["pct"] >= att_thresh]),
        "active_count": len(active_courses),
        "total_safe_skips": sum(max(0, c["safe_skips"]) for c in active_courses),
        "thresholds": {"attendance": att_thresh, "green": green_thresh},
        "course_aliases": aliases,
        "hero": hero,
        "next_exam": next_exam_out,
        "next_period": next_period,
        "schedule_clock": {
            k: v for k, v in clock_state.items()
            if k not in ("today_grouped", "tomorrow_grouped")
        },
        "courses": active_courses,
        "exempt_courses": exempt_courses,
        "marks_summary": {
            "total_str": f"{tot_obt_s}/{tot_max_s}" if tot_max > 0 else "--",
            "avg_pct": avg_marks_pct,
            "items": marks_items,
        },
        "recent_changes": {
            "has_changes": rc_active and len(rc_items) > 0,
            "timestamp": rc_ts,
            "freshness": get_cache_freshness(rc_ts) if rc_ts else "",
            "items": rc_items if rc_active else [],
        },
        "change_events": (
            list(data.get("change_events") or [])
            if isinstance(data.get("change_events"), list)
            else None
        ),
        "exams": [
            {
                "code": e.get("code", ""),
                "alias": aliases.get(e.get("code", ""), e.get("code", "")),
                "title": e.get("title", ""),
                "date": e.get("date", ""),
                "time": e.get("time", ""),
                "time_12h": format_time_12h(e.get("time", "")),
                "days_until": e.get("days_until", 0),
                "status": e.get("status", ""),
                "mode": e.get("mode", "Regular"),
                "venue": e.get("seating") or "",
            }
            for e in exams
        ],
        "schedule": {
            "today_date": cur.strftime("%A, %d %b %Y"),
            "today_date_iso": clock_state["today_date_iso"],
            "today_classes": clean_today,
            "today_grouped": today_grouped,
            "tomorrow_date": (cur + timedelta(days=1)).strftime("%A, %d %b %Y"),
            "tomorrow_date_iso": clock_state["tomorrow_date_iso"],
            "tomorrow_classes": clean_tom,
            "tomorrow_grouped": tom_grouped,
            "tz": "Asia/Kolkata",
        },
        "holidays": month_holidays,
        "fees": {
            "status": fees.get("status", "No Fee Due ✅"),
            "balance": fees.get("balance", "₹0.00 (All Dues Cleared)"),
            "registration": fees.get("registration", "Active"),
            "has_alert": fees_has_alert,
            "alerts": fees_alerts,
            "last_changed": fees.get("last_changed"),
        },
        "actions": {
            "trigger_quick_path": f"/api/widget/trigger?mode=quick{('&secret=' + urllib.parse.quote(secret_token)) if secret_token else ''}",
            "trigger_full_path": f"/api/widget/trigger?mode=full{('&secret=' + urllib.parse.quote(secret_token)) if secret_token else ''}",
            "widget_url_path": f"/widget{q_sec}",
        },
    }


@app.get("/api/widget")
async def get_android_widget_data(
    secret: Optional[str] = None,
    x_sync_secret: Optional[str] = Header(None),
):
    """JSON payload endpoint for Android KWGT home screen widgets & mobile PWA."""
    provided = _verify_widget_secret(secret, x_sync_secret)
    return build_widget_payload(secret_token=provided)


@app.get("/api/widget/trigger")
@app.post("/api/widget/trigger")
async def trigger_scan_from_widget(
    mode: str = "quick",
    secret: Optional[str] = None,
    x_sync_secret: Optional[str] = Header(None),
):
    """Allows Android KWGT touch actions or PWA buttons to dispatch Quick/Full scans."""
    _verify_widget_secret(secret, x_sync_secret)
    clean_mode = "full" if str(mode).lower() in ("full", "now") else "quick"
    queue_mac_scan(clean_mode, requested_by="widget")
    online = is_mac_online()
    return {
        "ok": True,
        "queued": clean_mode,
        "mac_online": online,
        "message": (
            f"Dispatched {clean_mode} scan to MacBook now (~{'18s' if clean_mode == 'full' else '4s'})."
            if online
            else f"MacBook sleeping — {clean_mode} scan queued for next lid open."
        ),
    }


_WIDGET_ICON_FILES = {
    "icon-192.png",
    "icon-512.png",
    "icon-maskable-512.png",
    "apple-touch-icon.png",
}


@app.get("/widget/manifest.webmanifest")
async def get_widget_manifest(secret: Optional[str] = None):
    """Web App Manifest allowing Android Chrome 'Add to Home screen' installation."""
    start_url = f"/widget?secret={urllib.parse.quote(secret)}" if secret else "/widget"
    return JSONResponse(
        content={
            "id": "/widget",
            "name": "AmizoneAuditor",
            "short_name": "Amizone",
            "start_url": start_url,
            "scope": "/",
            "display": "standalone",
            "background_color": "#0d1017",
            "theme_color": "#0d1017",
            "icons": [
                {"src": "/widget/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
                {"src": "/widget/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
                {"src": "/widget/icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
            ],
        },
        media_type="application/manifest+json",
    )


@app.get("/widget/{icon_name}")
async def get_widget_icon(icon_name: str):
    """Serve high-resolution PNG app icons for Android PWA / Home screen installation."""
    if icon_name not in _WIDGET_ICON_FILES:
        raise HTTPException(status_code=404, detail="Icon not found")
    icon_path = Path(__file__).resolve().parent / "android_widget" / icon_name
    if not icon_path.exists():
        raise HTTPException(status_code=404, detail="Icon asset missing")
    return Response(
        content=icon_path.read_bytes(),
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=86400"},
    )


_ANDROID_PWA_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no" />
  <meta name="theme-color" content="#0d1017" />
  <meta name="mobile-web-app-capable" content="yes" />
  <title>AmizoneAuditor Widget</title>
  <link rel="icon" type="image/png" sizes="192x192" href="/widget/icon-192.png" />
  <link rel="icon" type="image/png" sizes="512x512" href="/widget/icon-512.png" />
  <link rel="apple-touch-icon" sizes="180x180" href="/widget/apple-touch-icon.png" />
  <link rel="manifest" href="__MANIFEST_URL__" />
  <style>
    :root {
      color-scheme: dark light;
      /* Legacy aliases mapped to Study Cockpit tokens */
      --bg: #0b0e14; --card: #131823; --card2: #1b2232;
      --border: rgba(255,255,255,0.08); --text: #f3f6fc; --muted: #7c88a1;
      --green: #34d399; --blue: #38bdf8; --orange: #fbbf24; --red: #f87171;
      /* Study Cockpit Design System Tokens (Dark Default) */
      --c-canvas: #0b0e14; --c-surface: #131823; --c-elevated: #1b2232;
      --c-border: rgba(255,255,255,0.08); --c-border-strong: rgba(255,255,255,0.15);
      --c-text: #f3f6fc; --c-text-sec: #9ba6bd; --c-text-muted: #7c88a1;
      --c-safe: #34d399; --c-safe-text: #6ee7b7; --c-safe-bg: rgba(52,211,153,0.14);
      --c-warn: #fbbf24; --c-warn-text: #fcd34d; --c-warn-bg: rgba(251,191,36,0.14);
      --c-danger: #f87171; --c-danger-text: #fca5a5; --c-danger-bg: rgba(248,113,113,0.15);
      --c-info: #38bdf8; --c-info-text: #7dd3fc; --c-info-bg: rgba(56,189,248,0.14);
      --c-pending: #94a3b8; --c-pending-text: #cbd5e1; --c-pending-bg: rgba(148,163,184,0.13);
      --sp-1: 4px; --sp-2: 8px; --sp-3: 12px; --sp-4: 16px; --sp-6: 24px;
      --r-sm: 8px; --r-md: 12px; --r-lg: 16px; --r-pill: 999px;
      --t-xs: 11px; --t-sm: 12.5px; --t-base: 14px; --t-lg: 16px; --t-hero: 24px;
    }
    @media (prefers-color-scheme: light) {
      :root {
        --bg: #f4f6fa; --card: #ffffff; --card2: #eef2f8;
        --border: rgba(15,23,42,0.09); --text: #0f172a; --muted: #64748b;
        --green: #16a34a; --blue: #0284c7; --orange: #d97706; --red: #dc2626;
        --c-canvas: #f4f6fa; --c-surface: #ffffff; --c-elevated: #eef2f8;
        --c-border: rgba(15,23,42,0.09); --c-border-strong: rgba(15,23,42,0.16);
        --c-text: #0f172a; --c-text-sec: #475569; --c-text-muted: #526075;
        --c-safe: #16a34a; --c-safe-text: #166534; --c-safe-bg: rgba(22,163,74,0.12);
        --c-warn: #d97706; --c-warn-text: #92400e; --c-warn-bg: rgba(217,119,6,0.12);
        --c-danger: #dc2626; --c-danger-text: #b91c1c; --c-danger-bg: rgba(220,38,38,0.11);
        --c-info: #0284c7; --c-info-text: #0369a1; --c-info-bg: rgba(2,132,199,0.11);
        --c-pending: #64748b; --c-pending-text: #475569; --c-pending-bg: rgba(100,116,139,0.12);
      }
    }
    @media (prefers-reduced-motion: reduce) {
      *, *::before, *::after { transition-duration: 0.001ms !important; animation-duration: 0.001ms !important; }
      .hero-glow, .badge-glow, .skel-bar::after, .skel-circle::after, .tl-dot-ring { display: none !important; animation: none !important; }
      .btn-spin svg { animation: none !important; }
    }
    * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
    html, body, button { touch-action: manipulation; }
    body {
      margin: 0;
      min-height: 100dvh;
      background: var(--c-canvas);
      color: var(--c-text);
      font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", Roboto, sans-serif;
      font-size: var(--t-base);
      line-height: 1.45;
      overflow-x: hidden;
      -webkit-font-smoothing: antialiased;
    }
    button { border: none; cursor: pointer; font: inherit; color: inherit; background: transparent; }
    a { color: inherit; text-decoration: none; }
    .num { font-variant-numeric: tabular-nums; }
    .sr-only { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip: rect(0,0,0,0); border: 0; }

    /* Responsive Cockpit Shell */
    .app-frame {
      width: 100%;
      max-width: 540px;
      margin: 0 auto;
      padding: max(12px, env(safe-area-inset-top)) var(--sp-4) calc(84px + env(safe-area-inset-bottom));
      display: flex;
      flex-direction: column;
      gap: var(--sp-3);
    }
    .sidebar { display: none; }
    .desk-header { display: none; }
    .mob-header {
      background: var(--c-surface);
      border: 1px solid var(--c-border);
      border-radius: var(--r-lg);
      padding: var(--sp-3);
      display: flex;
      flex-direction: column;
      gap: var(--sp-3);
    }
    .brand-row { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-2); }
    .brand-id { display: flex; align-items: center; gap: var(--sp-3); min-width: 0; flex: 1; }
    .logo-img {
      width: 38px; height: 38px; border-radius: var(--r-sm); flex-shrink: 0;
      border: 1px solid var(--c-border-strong); object-fit: cover;
    }
    .brand-title { font-size: var(--t-lg); font-weight: 700; letter-spacing: -0.01em; color: var(--c-text); }
    .sync-meta {
      display: flex; align-items: flex-start; gap: 6px; margin-top: 2px;
      font-size: var(--t-xs); color: var(--c-text-sec); min-width: 0; line-height: 1.3;
    }
    .dot { width: 7px; height: 7px; border-radius: 50%; background: var(--c-safe); flex-shrink: 0; margin-top: 4px; }
    .dot.offline { background: var(--c-warn); }
    .pill {
      position: relative;
      display: inline-flex; align-items: center; gap: 5px;
      font-size: var(--t-xs); font-weight: 700; letter-spacing: 0.02em;
      padding: 4px 10px; border-radius: var(--r-pill); white-space: nowrap; flex-shrink: 0;
    }
    .pill svg { width: 12px; height: 12px; flex-shrink: 0; }
    .pill-safe { background: var(--c-safe-bg); color: var(--c-safe-text); }
    .pill-warn { background: var(--c-warn-bg); color: var(--c-warn-text); }
    .pill-danger { background: var(--c-danger-bg); color: var(--c-danger-text); }
    .pill-info { background: var(--c-info-bg); color: var(--c-info-text); }
    .pill-pending { background: var(--c-pending-bg); color: var(--c-pending-text); }
    @keyframes badgeSoftGlow {
      0% { opacity: 0; transform: scale(0.96); }
      35% { opacity: 0.92; transform: scale(1.06); }
      100% { opacity: 0; transform: scale(1.14); }
    }
    .badge-glow {
      position: absolute; inset: -2px; border-radius: var(--r-pill); pointer-events: none;
      border: 1.5px solid var(--c-safe);
      animation: badgeSoftGlow 1.1s cubic-bezier(0.22, 1, 0.36, 1) 2;
      will-change: transform, opacity;
    }

    .action-grid { display: grid; grid-template-columns: 1fr 1fr; gap: var(--sp-2); }
    .action-btn {
      min-height: 44px; padding: 0 var(--sp-3); border-radius: var(--r-md);
      font-size: var(--t-sm); font-weight: 600;
      background: var(--c-elevated); border: 1px solid var(--c-border);
      color: var(--c-text); display: inline-flex; align-items: center; justify-content: center; gap: 7px;
      transition: opacity 180ms ease, transform 180ms ease, border-color 180ms ease;
    }
    .action-btn:hover { border-color: var(--c-border-strong); }
    .action-btn.primary { background: var(--c-info-bg); border-color: rgba(56,189,248,0.28); color: var(--c-info-text); }
    .action-btn.sync-ok { background: var(--c-safe-bg); border-color: rgba(52,211,153,0.40); color: var(--c-safe-text); }
    .action-btn.sync-err { background: var(--c-danger-bg); border-color: rgba(248,113,113,0.45); color: var(--c-danger-text); }
    .action-btn svg { width: 15px; height: 15px; flex-shrink: 0; }
    .action-btn:disabled { opacity: 0.65; cursor: wait; }
    .btn-ico { display: inline-flex; align-items: center; justify-content: center; }
    @keyframes btnSpin { to { transform: rotate(360deg); } }
    .btn-spin svg { animation: btnSpin 0.8s linear infinite; will-change: transform; }
    @keyframes checkPop {
      0% { opacity: 0; transform: scale(0.7); }
      100% { opacity: 1; transform: scale(1); }
    }
    .sync-check-pop svg { animation: checkPop 200ms cubic-bezier(0.22, 1, 0.36, 1); }

    /* Cards & Section Headers */
    .card {
      background: var(--c-surface);
      border: 1px solid var(--c-border);
      border-radius: var(--r-lg);
      padding: var(--sp-4);
    }
    .sec-head {
      display: flex; justify-content: space-between; align-items: center; gap: var(--sp-2);
      font-size: var(--t-xs); font-weight: 700; letter-spacing: 0.06em; text-transform: uppercase;
      color: var(--c-text-muted); margin-bottom: var(--sp-3);
    }
    .sec-link {
      font-size: var(--t-xs); font-weight: 600; text-transform: none; letter-spacing: 0;
      color: var(--c-info-text); display: inline-flex; align-items: center; gap: 4px;
      padding: 4px 8px; border-radius: var(--r-sm);
    }
    .sec-link:hover { background: var(--c-info-bg); }

    /* Status / Stale / Error / Alert Banners */
    .banner {
      border-radius: var(--r-md); padding: var(--sp-3);
      border: 1px solid var(--c-border); display: flex; flex-direction: column; gap: var(--sp-2);
    }
    .banner.warn { background: var(--c-warn-bg); border-color: rgba(251,191,36,0.34); }
    .banner.danger { background: var(--c-danger-bg); border-color: rgba(248,113,113,0.38); }
    .banner.neutral { background: var(--c-surface); border-color: var(--c-border-strong); }
    .banner.neutral .banner-head { color: var(--c-text); }
    .banner-head {
      display: flex; align-items: center; justify-content: space-between; gap: var(--sp-2);
      font-size: var(--t-sm); font-weight: 700;
    }
    .banner.warn .banner-head { color: var(--c-warn-text); }
    .banner.danger .banner-head { color: var(--c-danger-text); }
    .banner-title { display: flex; align-items: center; gap: 7px; }
    .banner-title svg { width: 15px; height: 15px; flex-shrink: 0; }
    .banner-body { font-size: var(--t-sm); color: var(--c-text); line-height: 1.45; }
    .banner-btn {
      min-height: 34px; padding: 0 12px; border-radius: var(--r-sm);
      font-size: var(--t-xs); font-weight: 700;
      background: var(--c-surface); border: 1px solid var(--c-border-strong); color: var(--c-text);
      white-space: nowrap;
    }

    /* Overview Grid */
    .ov-layout { display: flex; flex-direction: column; gap: var(--sp-3); }
    .ov-main { display: flex; flex-direction: column; gap: var(--sp-3); }
    .ov-side { display: flex; flex-direction: column; gap: var(--sp-3); }

    /* Next Exam Hero Card */
    .hero-card {
      position: relative; overflow: hidden;
      border-radius: var(--r-lg); padding: var(--sp-4);
      background: var(--c-surface); border: 1px solid var(--c-border);
      display: flex; flex-direction: column; gap: var(--sp-3);
    }
    .hero-card > :not(.hero-glow) { position: relative; z-index: 1; }
    @keyframes urgentBreathe {
      0%, 100% { opacity: 0.28; transform: scale(0.992); }
      50% { opacity: 0.92; transform: scale(1.008); }
    }
    .hero-glow {
      position: absolute; inset: -1px; border-radius: inherit; pointer-events: none; z-index: 0;
      border: 1.5px solid rgba(248,113,113,0.68);
      background: radial-gradient(ellipse at 50% 0%, rgba(248,113,113,0.20), transparent 68%);
      animation: urgentBreathe 2.5s ease-in-out infinite;
    }
    .hero-card.tone-danger { border-color: rgba(248,113,113,0.42); background: linear-gradient(180deg, var(--c-danger-bg), var(--c-surface) 72%); }
    .hero-card.tone-warn { border-color: rgba(251,191,36,0.38); background: linear-gradient(180deg, var(--c-warn-bg), var(--c-surface) 72%); }
    .hero-card.tone-info { border-color: rgba(56,189,248,0.32); background: linear-gradient(180deg, var(--c-info-bg), var(--c-surface) 72%); }
    .hero-card.tone-safe { border-color: rgba(52,211,153,0.32); background: linear-gradient(180deg, var(--c-safe-bg), var(--c-surface) 72%); }
    .hero-top { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: var(--sp-2); }
    .hero-countdown {
      font-size: var(--t-hero); font-weight: 800; letter-spacing: -0.02em; line-height: 1.1;
      font-variant-numeric: tabular-nums; color: var(--c-text);
    }
    @keyframes cdDigitTick {
      0% { opacity: 0; transform: translateY(5px); }
      100% { opacity: 1; transform: translateY(0); }
    }
    .cd-ch { display: inline-block; white-space: pre; }
    .cd-digit { will-change: transform, opacity; }
    .cd-digit.cd-tick { animation: cdDigitTick 180ms cubic-bezier(0.22, 1, 0.36, 1); }
    .hero-subject {
      font-size: var(--t-lg); font-weight: 700; line-height: 1.32; color: var(--c-text);
      overflow-wrap: anywhere;
    }
    .hero-meta-row {
      display: flex; flex-wrap: wrap; gap: var(--sp-2) var(--sp-4);
      font-size: var(--t-sm); color: var(--c-text-sec);
    }
    .meta-item { display: inline-flex; align-items: center; gap: 6px; }
    .meta-item svg { width: 14px; height: 14px; flex-shrink: 0; opacity: 0.85; }
    .targets-box {
      padding-top: var(--sp-3); border-top: 1px solid var(--c-border);
      display: flex; flex-direction: column; gap: var(--sp-2);
    }
    .targets-label {
      display: flex; justify-content: space-between; align-items: center; gap: var(--sp-2);
      font-size: var(--t-xs); color: var(--c-text-sec); font-weight: 600;
    }
    .chips-row { display: flex; flex-wrap: wrap; gap: var(--sp-2); }
    .target-chip {
      display: inline-flex; align-items: center; gap: 5px;
      padding: 5px 10px; border-radius: var(--r-sm);
      font-size: var(--t-xs); font-weight: 700; font-variant-numeric: tabular-nums;
      background: var(--c-elevated); border: 1px solid var(--c-border); color: var(--c-text-sec);
    }
    .target-chip.nearest {
      background: var(--c-info-bg); border-color: rgba(56,189,248,0.40); color: var(--c-info-text);
    }
    .target-chip.secured {
      background: var(--c-safe-bg); border-color: rgba(52,211,153,0.38); color: var(--c-safe-text);
    }
    .target-chip svg { width: 12px; height: 12px; }

    /* Compact Secondary Strip (Next Period / Quick Snapshot) */
    .sub-strip {
      display: flex; align-items: center; justify-content: space-between; gap: var(--sp-2);
      padding: var(--sp-2) var(--sp-3); border-radius: var(--r-md);
      background: var(--c-elevated); border: 1px solid var(--c-border);
      font-size: var(--t-sm);
    }
    .sub-strip-left { display: flex; align-items: center; gap: 8px; min-width: 0; }
    .sub-strip-left svg { width: 15px; height: 15px; color: var(--c-info-text); flex-shrink: 0; }
    .sub-strip-text { color: var(--c-text); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

    /* Attendance Rows & What-If Controls */
    .att-list { display: flex; flex-direction: column; gap: var(--sp-2); }
    .course-row {
      display: flex; align-items: center; justify-content: space-between; gap: var(--sp-3);
      padding: var(--sp-3); border-radius: var(--r-md);
      background: var(--c-elevated); border: 1px solid var(--c-border);
    }
    .course-row.near-warn { border-color: rgba(251,191,36,0.34); }
    .course-row.near-danger { border-color: rgba(248,113,113,0.38); }
    .course-left { display: flex; align-items: center; gap: var(--sp-3); min-width: 0; flex: 1; }
    .ring-wrap { position: relative; width: 52px; height: 52px; flex-shrink: 0; }
    .ring-wrap svg { transform: rotate(-90deg); width: 52px; height: 52px; }
    .ring-track { fill: none; stroke: var(--c-border-strong); stroke-width: 4.5; }
    .ring-arc {
      fill: none; stroke-width: 4.5; stroke-linecap: round;
      transition: stroke-dashoffset 720ms cubic-bezier(0.22, 1, 0.36, 1);
    }
    .ring-arc.sim-step {
      transition: stroke-dashoffset 240ms cubic-bezier(0.22, 1, 0.36, 1);
    }
    @keyframes pillMorph {
      0% { opacity: 0.45; transform: scale(0.92); }
      100% { opacity: 1; transform: scale(1); }
    }
    .pill-morphing { animation: pillMorph 210ms cubic-bezier(0.22, 1, 0.36, 1); }
    .sim-tag-enter { animation: pillMorph 180ms cubic-bezier(0.22, 1, 0.36, 1); }
    .ring-pct {
      position: absolute; inset: 0; display: grid; place-items: center;
      font-size: 8.8px; font-weight: 800; font-variant-numeric: tabular-nums; color: var(--c-text);
    }
    .c-info { min-width: 0; flex: 1; }
    .c-name {
      font-size: var(--t-base); font-weight: 600; color: var(--c-text);
      display: flex; align-items: center; gap: 6px; flex-wrap: wrap;
    }
    .c-meta {
      font-size: var(--t-xs); color: var(--c-text-sec); font-variant-numeric: tabular-nums; margin-top: 2px;
    }
    .sim-col { display: flex; flex-direction: column; align-items: flex-end; gap: 6px; flex-shrink: 0; }
    .skips-pill {
      display: inline-flex; align-items: center; gap: 4px;
      padding: 3px 9px; border-radius: var(--r-pill);
      font-size: var(--t-xs); font-weight: 700; font-variant-numeric: tabular-nums; white-space: nowrap;
    }
    .skips-pill svg { width: 11px; height: 11px; flex-shrink: 0; }
    .stepper {
      display: inline-flex; align-items: center; height: 40px; min-width: 118px;
      border-radius: var(--r-sm); background: var(--c-surface); border: 1px solid var(--c-border-strong);
      overflow: hidden;
    }
    .stepper button {
      width: 40px; height: 40px; font-weight: 700; font-size: 16px;
      display: grid; place-items: center; transition: background 150ms ease;
    }
    .stepper button:hover { background: var(--c-elevated); }
    .stepper .step-lbl {
      flex: 1; text-align: center; font-size: 10.5px; font-weight: 700;
      color: var(--c-text-sec); padding: 0 4px; white-space: nowrap; font-variant-numeric: tabular-nums;
    }

    /* Collapsibles (Smooth grid height + opacity + transform) */
    .exempt-details {
      margin-top: var(--sp-3); padding-top: var(--sp-2); border-top: 1px solid var(--c-border);
      font-size: var(--t-xs); color: var(--c-text-muted);
    }
    .exempt-details summary {
      cursor: pointer; list-style: none; display: flex; align-items: center; justify-content: space-between;
      padding: 6px 2px; font-weight: 600; color: var(--c-text-sec); user-select: none;
    }
    .exempt-details summary::-webkit-details-marker { display: none; }
    .exempt-details summary svg { width: 14px; height: 14px; transition: transform 220ms cubic-bezier(0.22, 1, 0.36, 1); }
    .exempt-details.col-open summary svg { transform: rotate(180deg); }
    .col-panel {
      display: grid; grid-template-rows: 0fr;
      opacity: 0; transform: translateY(-4px);
      transition: grid-template-rows 240ms cubic-bezier(0.22, 1, 0.36, 1), opacity 190ms ease, transform 220ms cubic-bezier(0.22, 1, 0.36, 1);
    }
    .exempt-details.col-open > .col-panel {
      grid-template-rows: 1fr; opacity: 1; transform: translateY(0);
    }
    .col-inner { overflow: hidden; min-height: 0; }
    .exempt-body { padding: 4px 2px 2px; line-height: 1.5; color: var(--c-text-sec); }

    /* Desktop-only Overview Pulse Cards + Secondary Tabs Shared Helpers */
    .ov-side-only { display: none; }
    .item-box {
      background: var(--c-elevated); border: 1px solid var(--c-border);
      border-radius: var(--r-md); padding: var(--sp-3); margin-bottom: var(--sp-2);
      font-size: var(--t-sm); line-height: 1.45;
    }
    .row { display: flex; align-items: center; gap: var(--sp-2); }
    .mark-bar-bg { height: 6px; width: 100%; border-radius: var(--r-pill); background: var(--c-border-strong); overflow: hidden; margin-top: 8px; }
    .mark-bar-fill {
      height: 100%; border-radius: var(--r-pill);
      transform-origin: left center;
      transition: transform 700ms cubic-bezier(0.22, 1, 0.36, 1);
    }
    .mark-bar-fill.bar-pre { transform: scaleX(0); }

    /* Mobile Footer Utility + Fixed Bottom Tab Bar */
    .mob-footer {
      display: flex; align-items: center; justify-content: space-between; gap: var(--sp-2);
      padding: var(--sp-2) var(--sp-3); border-radius: var(--r-md);
      background: var(--c-surface); border: 1px solid var(--c-border);
      font-size: var(--t-xs); color: var(--c-text-sec);
    }
    .portal-link {
      display: inline-flex; align-items: center; gap: 5px; min-height: 36px; padding: 0 8px;
      color: var(--c-info-text); font-weight: 600; border-radius: var(--r-sm);
    }
    .portal-link svg { width: 13px; height: 13px; }
    .toast { font-size: var(--t-xs); font-weight: 600; color: var(--c-safe-text); display: inline-flex; align-items: center; gap: 5px; }
    .toast:empty { display: none; }

    .bottom-nav {
      position: fixed; left: 0; right: 0; bottom: 0; z-index: 40;
      display: grid; grid-template-columns: repeat(5, 1fr); gap: 2px;
      background: var(--c-surface); border-top: 1px solid var(--c-border);
      padding: 6px 8px max(8px, env(safe-area-inset-bottom));
    }
    .tab-slider {
      position: absolute; top: 6px; left: 0; height: 46px; z-index: 0;
      border-radius: var(--r-sm); background: var(--c-info-bg);
      pointer-events: none;
      transition: transform 220ms cubic-bezier(0.22, 1, 0.36, 1), opacity 180ms ease;
    }
    .bnav-btn {
      position: relative; z-index: 1; min-height: 46px; border-radius: var(--r-sm);
      display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 3px;
      color: var(--c-text-muted); font-size: 10.5px; font-weight: 600;
      transition: opacity 180ms ease;
    }
    .bnav-btn svg { width: 18px; height: 18px; }
    .bnav-btn.active { color: var(--c-info-text); background: transparent; }

    /* Step 3: Directional Tab Crossfade & 40ms Staggered Cards (transform + opacity only) */
    #content {
      transition: transform 210ms cubic-bezier(0.22, 1, 0.36, 1), opacity 190ms ease-out;
    }
    #content.tab-pre-fwd { opacity: 0; transform: translateX(12px); transition: none; }
    #content.tab-pre-back { opacity: 0; transform: translateX(-12px); transition: none; }
    .stagger-card {
      transition: transform 230ms cubic-bezier(0.22, 1, 0.36, 1), opacity 210ms ease-out;
      transition-delay: calc(var(--stagger-i, 0) * 40ms);
    }
    .stagger-card.stagger-pre {
      opacity: 0; transform: translateY(8px); transition: none;
    }
    .nav-dot {
      position: absolute; top: 6px; right: calc(50% - 14px);
      width: 7px; height: 7px; border-radius: 50%; background: var(--c-danger);
    }

    /* Skeleton Loader (translateX shimmer sweep only) */
    @keyframes skelShimmer {
      0% { transform: translateX(-100%); }
      100% { transform: translateX(100%); }
    }
    .skel-bar, .skel-circle { position: relative; overflow: hidden; background: var(--c-elevated); }
    .skel-bar { height: 14px; border-radius: 6px; }
    .skel-circle { width: 52px; height: 52px; border-radius: 50%; flex-shrink: 0; }
    .skel-bar::after, .skel-circle::after {
      content: ""; position: absolute; inset: 0;
      background: linear-gradient(90deg, transparent 0%, rgba(255,255,255,0.09) 50%, transparent 100%);
      transform: translateX(-100%);
      animation: skelShimmer 1.3s ease-in-out infinite;
      will-change: transform;
    }
    @media (prefers-color-scheme: light) {
      .skel-bar::after, .skel-circle::after {
        background: linear-gradient(90deg, transparent 0%, rgba(15,23,42,0.08) 50%, transparent 100%);
      }
    }

    /* Small Phone Tweaks (no overflow, >=44px touch targets) */
    @media (max-width: 767px) {
      .course-row { flex-direction: column; align-items: stretch; gap: var(--sp-2); }
      .sim-col { flex-direction: row; align-items: center; justify-content: space-between; width: 100%; }
      .stepper { height: 44px; min-width: 132px; }
      .stepper button { width: 44px; height: 44px; }
    }

    /* Secondary Tabs: Marks Distribution, Timetable Timeline, Exams & Fees */
    .dist-bar { display: flex; height: 8px; width: 100%; border-radius: var(--r-pill); overflow: hidden; background: var(--c-elevated); gap: 2px; margin: var(--sp-2) 0; }
    .dist-seg { height: 100%; border-radius: 3px; }
    .dist-legend { display: flex; flex-wrap: wrap; gap: var(--sp-2) var(--sp-4); font-size: var(--t-xs); color: var(--c-text-sec); }
    .legend-item { display: inline-flex; align-items: center; gap: 5px; font-variant-numeric: tabular-nums; }
    .legend-swatch { width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0; }
    .marks-grid, .ex-grid, .tt-grid { display: flex; flex-direction: column; gap: var(--sp-3); }
    .mark-card {
      background: var(--c-surface); border: 1px solid var(--c-border);
      border-radius: var(--r-lg); padding: var(--sp-4);
      display: flex; flex-direction: column; gap: var(--sp-2);
    }
    .mark-card.pending {
      border-style: dashed; border-color: var(--c-border-strong); background: var(--c-elevated);
    }
    .tl-list { display: flex; flex-direction: column; gap: 0; }
    .tl-row { display: grid; grid-template-columns: 78px 16px minmax(0, 1fr); gap: var(--sp-2); align-items: stretch; }
    .tl-time { font-size: var(--t-xs); font-weight: 700; color: var(--c-info-text); font-variant-numeric: tabular-nums; padding-top: 2px; line-height: 1.3; }
    .tl-rail { display: flex; flex-direction: column; align-items: center; }
    .tl-dot-wrap { position: relative; width: 10px; height: 10px; margin-top: 4px; display: grid; place-items: center; flex-shrink: 0; }
    .tl-dot { width: 9px; height: 9px; border-radius: 50%; background: var(--c-info); border: 2px solid var(--c-surface); position: relative; z-index: 1; }
    @keyframes nowMarkerPulse {
      0%, 100% { transform: scale(1); opacity: 0.72; }
      65% { transform: scale(2.0); opacity: 0; }
    }
    .tl-dot-ring {
      position: absolute; inset: -1px; border-radius: 50%;
      border: 1.5px solid var(--c-safe); pointer-events: none;
      animation: nowMarkerPulse 1.8s ease-out infinite;
      will-change: transform, opacity;
    }
    .tl-row.tl-now .tl-dot { background: var(--c-safe); }
    .tl-row.tl-next .tl-dot { background: var(--c-info); }
    .tl-row.tl-next .tl-dot-ring { border-color: var(--c-info); }
    .tl-line { width: 2px; flex: 1; background: var(--c-border-strong); margin: 3px 0; }
    .tl-row:last-child .tl-line { display: none; }
    .tl-body { padding-bottom: var(--sp-3); min-width: 0; }
    .tl-row:last-child .tl-body { padding-bottom: 0; }
    .tl-course { font-size: var(--t-base); font-weight: 600; color: var(--c-text); line-height: 1.3; display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
    .tl-sub { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: 4px; font-size: var(--t-xs); color: var(--c-text-sec); }
    .tl-prog-track {
      height: 3px; width: 100%; border-radius: var(--r-pill);
      background: var(--c-border-strong); overflow: hidden; margin-top: 7px;
    }
    .tl-prog-fill {
      height: 100%; width: 100%; border-radius: var(--r-pill);
      background: var(--c-safe); transform-origin: left center;
      transition: transform 300ms cubic-bezier(0.22, 1, 0.36, 1);
      will-change: transform;
    }
    .tt-scroll-outer { position: relative; }
    .tt-scroll-wrap {
      max-height: min(68vh, 620px);
      overflow-y: auto;
      overscroll-behavior: contain;
      padding-right: 2px;
      scrollbar-width: thin;
    }
    .tt-sticky-head {
      position: sticky;
      top: 0;
      z-index: 6;
      background: var(--c-surface);
      padding: 6px 0 8px 0;
      margin: -4px 0 8px 0;
      border-bottom: 1px solid var(--c-border);
    }
    .tt-card-done { opacity: 0.60; }
    .tt-jump-btn {
      position: absolute;
      right: 12px;
      bottom: 12px;
      z-index: 12;
      display: none;
      align-items: center;
      gap: 6px;
      padding: 7px 12px;
      border-radius: var(--r-pill);
      background: var(--c-surface);
      border: 1px solid var(--c-border-strong);
      color: var(--c-info-text);
      font-size: var(--t-xs);
      font-weight: 700;
      box-shadow: 0 6px 18px rgba(0, 0, 0, 0.35);
      cursor: pointer;
    }
    .tt-jump-btn[data-visible="1"] { display: inline-flex; }
    .tl-prog-fill.tl-prog-pre { transform: scaleX(0) !important; }

    /* Step 6: Desktop Hover Lift (only devices with true hover + fine pointer) */
    @media (hover: hover) and (pointer: fine) {
      .hero-card, .card, .course-row, .mark-card, .ex-card, .empty-state {
        transition: transform 180ms cubic-bezier(0.22, 1, 0.36, 1), border-color 180ms ease;
      }
      .stagger-card:not(.stagger-pre):hover {
        transition-delay: 0ms;
      }
      .hero-card:hover, .card:hover, .course-row:hover, .mark-card:hover, .ex-card:hover, .empty-state:hover {
        transform: translateY(-2px);
        border-color: var(--c-border-strong);
      }
    }
    .ex-card {
      background: var(--c-surface); border: 1px solid var(--c-border);
      border-radius: var(--r-lg); padding: var(--sp-4);
      display: flex; flex-direction: column; gap: var(--sp-2);
    }
    .ex-card.urgent { border-color: rgba(248,113,113,0.42); background: linear-gradient(180deg, var(--c-danger-bg), var(--c-surface) 70%); }
    .ex-card.soon { border-color: rgba(251,191,36,0.38); background: linear-gradient(180deg, var(--c-warn-bg), var(--c-surface) 70%); }
    .ex-done-row {
      display: flex; align-items: center; justify-content: space-between; gap: var(--sp-3);
      padding: var(--sp-2) var(--sp-3); border-radius: var(--r-md);
      background: var(--c-elevated); opacity: 0.72; font-size: var(--t-sm);
    }
    .empty-state {
      display: flex; flex-direction: column; align-items: flex-start; gap: var(--sp-2);
      padding: var(--sp-4); border-radius: var(--r-lg);
      background: var(--c-surface); border: 1px solid var(--c-border);
    }

    /* Desktop Cockpit Window (>= 900px) */
    @media (min-width: 900px) {
      .app-frame {
        max-width: 1240px; padding: var(--sp-6);
        display: grid; grid-template-columns: 244px minmax(0, 1fr); gap: var(--sp-6); align-items: start;
      }
      .mob-header, .bottom-nav, .mob-footer { display: none; }
      .sidebar {
        display: flex; flex-direction: column; gap: var(--sp-4);
        position: sticky; top: var(--sp-6);
        background: var(--c-surface); border: 1px solid var(--c-border);
        border-radius: var(--r-lg); padding: var(--sp-4);
      }
      .nav-list { display: flex; flex-direction: column; gap: 4px; position: relative; }
      .desk-slider {
        position: absolute; top: 0; left: 0; right: 0; height: 40px; z-index: 0;
        border-radius: var(--r-sm); background: var(--c-info-bg);
        pointer-events: none;
        transition: transform 220ms cubic-bezier(0.22, 1, 0.36, 1);
      }
      .snav-btn {
        position: relative; z-index: 1; width: 100%; min-height: 40px; padding: 0 var(--sp-3);
        border-radius: var(--r-sm); display: flex; align-items: center; gap: 10px;
        font-size: var(--t-sm); font-weight: 600; color: var(--c-text-sec);
        transition: opacity 180ms ease;
      }
      .snav-btn:hover { color: var(--c-text); }
      .snav-btn.active { background: transparent; color: var(--c-info-text); }
      .snav-btn svg { width: 17px; height: 17px; flex-shrink: 0; }
      .snav-btn .nav-dot { position: static; margin-left: auto; }
      .desk-header {
        display: flex; align-items: center; justify-content: space-between; gap: var(--sp-4);
        margin-bottom: var(--sp-4); padding-bottom: var(--sp-3); border-bottom: 1px solid var(--c-border);
      }
      .desk-title { font-size: 20px; font-weight: 700; letter-spacing: -0.015em; margin: 0; }
      .desk-sub { font-size: var(--t-xs); color: var(--c-text-sec); margin-top: 2px; display: flex; align-items: center; gap: 6px; }
      .ov-layout { display: grid; grid-template-columns: minmax(0, 1.4fr) minmax(300px, 0.95fr); gap: var(--sp-4); align-items: start; }
      .ov-side-only { display: flex; flex-direction: column; gap: var(--sp-3); }
      .marks-grid, .ex-grid, .tt-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--sp-3); }
    }
  </style>
</head>
<body>
  <div class="app-frame">
    <!-- Desktop Sidebar (hidden on mobile) -->
    <aside class="sidebar" aria-label="Primary navigation">
      <div class="brand-id">
        <img class="logo-img" src="/widget/icon-192.png" alt="AmizoneAuditor" />
        <div style="min-width:0;">
          <div class="brand-title">AmizoneAuditor</div>
          <div class="sync-meta"><span id="deskMacDot" class="dot"></span><span id="deskFreshness">Connecting...</span></div>
        </div>
      </div>

      <nav class="nav-list">
        <span id="deskTabPill" class="desk-slider" aria-hidden="true"></span>
        <button class="snav-btn active" data-tab="overview" onclick="setTab('overview')" aria-current="page">
          <span class="nav-ico" data-ico="overview"></span><span>Overview</span>
        </button>
        <button class="snav-btn" data-tab="timetable" onclick="setTab('timetable')">
          <span class="nav-ico" data-ico="calendar"></span><span>Timetable</span>
        </button>
        <button class="snav-btn" data-tab="marks" onclick="setTab('marks')">
          <span class="nav-ico" data-ico="chart"></span><span>Marks</span>
        </button>
        <button class="snav-btn" data-tab="exams" onclick="setTab('exams')">
          <span class="nav-ico" data-ico="exam"></span><span>Exams</span>
        </button>
        <button class="snav-btn" data-tab="fees" onclick="setTab('fees')">
          <span class="nav-ico" data-ico="receipt"></span><span>Fees</span>
          <span id="deskFeeDot" class="nav-dot" style="display:none" aria-label="Fee alert"></span>
        </button>
      </nav>

      <div style="display:flex;flex-direction:column;gap:8px;padding-top:12px;border-top:1px solid var(--c-border);">
        <button class="action-btn" id="deskQuickBtn" onclick="triggerScan('quick')" aria-label="Quick Scan">
          <span class="btn-ico" data-ico="bolt"></span><span>Quick Scan</span>
        </button>
        <button class="action-btn primary" id="deskFullBtn" onclick="triggerScan('full')" aria-label="Full Audit">
          <span class="btn-ico" data-ico="refresh"></span><span>Full Audit</span>
        </button>
        <a class="portal-link" href="https://s.amizone.net/" target="_blank" rel="noopener noreferrer" style="justify-content:center;">
          <span>Amizone Portal</span><span class="btn-ico" data-ico="external"></span>
        </a>
      </div>
    </aside>

    <!-- Main Workspace -->
    <div style="min-width:0;display:flex;flex-direction:column;gap:var(--sp-3);">
      <!-- Mobile Header (hidden on desktop) -->
      <header class="mob-header">
        <div class="brand-row">
          <div class="brand-id">
            <img class="logo-img" src="/widget/icon-192.png" alt="AmizoneAuditor" />
            <div style="min-width:0;">
              <div class="brand-title">AmizoneAuditor</div>
              <div class="sync-meta"><span id="mobMacDot" class="dot"></span><span id="mobFreshness">Connecting...</span></div>
            </div>
          </div>
          <span id="mobStatusBadge" class="pill pill-safe">ALL CLEAR</span>
        </div>
        <div class="action-grid">
          <button class="action-btn" id="mobQuickBtn" onclick="triggerScan('quick')" aria-label="Run quick home scan">
            <span class="btn-ico" data-ico="bolt"></span><span>Quick Scan</span>
          </button>
          <button class="action-btn primary" id="mobFullBtn" onclick="triggerScan('full')" aria-label="Run full portal audit">
            <span class="btn-ico" data-ico="refresh"></span><span>Full Audit</span>
          </button>
        </div>
      </header>

      <!-- Desktop Top Bar (hidden on mobile) -->
      <header class="desk-header">
        <div>
          <h1 class="desk-title" id="deskViewTitle">Overview</h1>
          <div class="desk-sub" id="deskViewSub">Academic status &amp; next priorities</div>
        </div>
        <div style="display:flex;align-items:center;gap:12px;">
          <span id="deskToast" class="toast"></span>
          <span id="deskStatusBadge" class="pill pill-safe">ALL CLEAR</span>
        </div>
      </header>

      <main id="content" aria-live="polite"></main>

      <!-- Mobile Footer Bar (hidden on desktop) -->
      <div class="mob-footer">
        <span id="mobToast" class="toast"></span>
        <span id="mobFooterAge" style="color:var(--c-text-muted);">Cloud memory</span>
        <a class="portal-link" href="https://s.amizone.net/" target="_blank" rel="noopener noreferrer">
          <span>Amizone Portal</span><span class="btn-ico" data-ico="external"></span>
        </a>
      </div>
    </div>
  </div>

  <!-- Mobile Fixed Bottom Navigation (hidden on desktop) -->
  <nav class="bottom-nav" aria-label="Bottom navigation">
    <span id="mobTabPill" class="tab-slider" aria-hidden="true"></span>
    <button class="bnav-btn active" data-tab="overview" onclick="setTab('overview')" aria-current="page">
      <span class="nav-ico" data-ico="overview"></span><span>Overview</span>
    </button>
    <button class="bnav-btn" data-tab="timetable" onclick="setTab('timetable')">
      <span class="nav-ico" data-ico="calendar"></span><span>Timetable</span>
    </button>
    <button class="bnav-btn" data-tab="marks" onclick="setTab('marks')">
      <span class="nav-ico" data-ico="chart"></span><span>Marks</span>
    </button>
    <button class="bnav-btn" data-tab="exams" onclick="setTab('exams')">
      <span class="nav-ico" data-ico="exam"></span><span>Exams</span>
    </button>
    <button class="bnav-btn" data-tab="fees" onclick="setTab('fees')">
      <span class="nav-ico" data-ico="receipt"></span><span>Fees</span>
      <span id="mobFeeDot" class="nav-dot" style="display:none" aria-label="Fee alert"></span>
    </button>
  </nav>

  <script>
    const SECRET = __WIDGET_SECRET__;
    const qs = SECRET ? ("?secret=" + encodeURIComponent(SECRET)) : "";
    let state = null;
    let fetchError = null;
    let isLoadingInitial = true;
    let isScanning = false;
    let activeTab = "overview";
    const simOffsets = {};
    const enteredTabs = { overview: false, marks: false };
    const TAB_ORDER = { overview: 0, timetable: 1, marks: 2, exams: 3, fees: 4 };
    let pendingTabDir = 1;
    let pendingTabAnim = false;
    let initialStaggerDone = false;
    let prevOverviewSig = "";
    let prevMarksSig = "";
    let countAnimRaf = null;
    const DEMO_URGENT = new URLSearchParams(window.location.search).get("demo_urgent") === "1";
    const DEMO_SYNC = (new URLSearchParams(window.location.search).get("demo_sync") || "").toLowerCase();
    const DEMO_NOW = new URLSearchParams(window.location.search).get("demo_now") === "1";
    let urgentPulseEpoch = null;
    let enteredTimetable = false;
    let syncPhase = "idle";
    let syncMode = null;
    let lastSyncMode = "quick";
    let syncErrorMsg = "";
    let clearGlowActive = false;
    let syncResetTimer = null;
    let demoSyncStarted = false;
    const openCollapsibles = {};
    const isReducedMotion = () => window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    const TAB_META = {
      overview:  { title: "Overview",  sub: "Next exam priority, attendance buffer & daily pulse" },
      timetable: { title: "Timetable", sub: "Today, tomorrow & scheduled campus holidays" },
      marks:     { title: "Internal Marks", sub: "Assessment scores & final exam grade targets" },
      exams:     { title: "Examinations", sub: "Datesheet countdown, reporting time & venue" },
      fees:      { title: "Fees & Alerts", sub: "Registration standing & portal change log" }
    };

    /* Unified SVG Vector Icon Set (zero emoji in UI) */
    const ICONS = {
      overview: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>',
      calendar: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/></svg>',
      chart:    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 3v18h18"/><path d="M7 16v-4M12 16V8M17 16v-6"/></svg>',
      exam:     '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 5H7a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2h-2"/><rect x="9" y="3" width="6" height="4" rx="1"/><path d="M9 12h6M9 16h4"/></svg>',
      receipt:  '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 2v20l3-2 3 2 2-2 2 2 3-2 3 2V2H4z"/><path d="M8 7h8M8 11h8M8 15h5"/></svg>',
      bolt:     '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg>',
      refresh:  '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a9 9 0 1 1-3-6.7L21 8"/><path d="M21 3v5h-5"/></svg>',
      spinner:  '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M12 3a9 9 0 1 1-6.36 2.64"/></svg>',
      external: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>',
      check:    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="m9 12 2 2 4-4"/></svg>',
      warn:     '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m10.29 3.86-8.6 14.9A1.7 1.7 0 0 0 3.16 21h17.68a1.7 1.7 0 0 0 1.47-2.24l-8.6-14.9a1.7 1.7 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>',
      clock:    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><polyline points="12 7 12 12 15 14"/></svg>',
      pin:      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"/><circle cx="12" cy="10" r="3"/></svg>',
      chevron:  '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="6 9 12 15 18 9"/></svg>',
      undo:     '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7v6h6"/><path d="M21 17a9 9 0 0 0-9-9 9 9 0 0 0-6 2.3L3 13"/></svg>',
      bell:     '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.73 21a2 2 0 0 1-3.46 0"/></svg>'
    };

    document.querySelectorAll("[data-ico]").forEach(el => {
      el.innerHTML = ICONS[el.dataset.ico] || "";
    });

    function esc(s) {
      return String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
    }

    const IST_OFFSET_MS = 330 * 60 * 1000;
    let lastClockKey = "";
    let lastFetchMs = 0;

    function getIstParts(nowMs = Date.now()) {
      const d = new Date(nowMs + IST_OFFSET_MS);
      return {
        year: d.getUTCFullYear(),
        month: d.getUTCMonth(),
        day: d.getUTCDate(),
        hour: d.getUTCHours(),
        min: d.getUTCMinutes(),
        sec: d.getUTCSeconds(),
        dayEpoch: Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate())
      };
    }

    function parseTimeOnIstDayMs(timeStr, dayIsoStr, fallbackDayOffset = 0, nowMs = Date.now()) {
      if (!timeStr) return null;
      const m = String(timeStr).trim().match(/^(\\d{1,2}):(\\d{2})\\s*(AM|PM)?$/i);
      if (!m) return null;
      let h = Number(m[1]), mn = Number(m[2]);
      const ap = (m[3] || "").toUpperCase();
      if (ap === "PM" && h < 12) h += 12;
      if (ap === "AM" && h === 12) h = 0;
      let yr, mo, dy;
      const isoM = dayIsoStr ? String(dayIsoStr).match(/^(\\d{4})-(\\d{2})-(\\d{2})/) : null;
      if (isoM) {
        yr = Number(isoM[1]); mo = Number(isoM[2]) - 1; dy = Number(isoM[3]);
      } else {
        const p = getIstParts(nowMs + fallbackDayOffset * 86400000);
        yr = p.year; mo = p.month; dy = p.day;
      }
      return Date.UTC(yr, mo, dy, h, mn, 0) - IST_OFFSET_MS;
    }

    function istSlotRangeMs(slot, fallbackDayIso, fallbackDayOffset, nowMs = Date.now()) {
      if (slot.start_iso) {
        const sMs = Date.parse(slot.start_iso);
        if (!Number.isNaN(sMs)) {
          let eMs = slot.end_iso ? Date.parse(slot.end_iso) : NaN;
          if (Number.isNaN(eMs)) eMs = sMs + 55 * 60000;
          if (eMs <= sMs) eMs += 86400000;
          return { startMs: sMs, endMs: eMs };
        }
      }
      const tStr = (slot.start && slot.end) ? `${slot.start} - ${slot.end}` : (slot._timeStr || slot.time || "");
      const parts = String(tStr).split(/\\s*[-–to]+\\s*/i).filter(Boolean);
      if (!parts.length) return null;
      const sMs = parseTimeOnIstDayMs(parts[0], fallbackDayIso, fallbackDayOffset, nowMs);
      if (sMs === null) return null;
      let eMs = parts.length > 1 ? parseTimeOnIstDayMs(parts[1], fallbackDayIso, fallbackDayOffset, nowMs) : null;
      if (eMs === null) eMs = sMs + 55 * 60000;
      if (eMs <= sMs) eMs += 86400000;
      return { startMs: sMs, endMs: eMs };
    }

    function fmtClockDurationLive(secTotal, isInProgress) {
      const s = Math.max(1, Math.ceil(secTotal));
      const days = Math.floor(s / 86400);
      const hrs = Math.floor((s % 86400) / 3600);
      const mins = Math.floor((s % 3600) / 60);
      const secs = s % 60;
      const pad = (n) => String(n).padStart(2, "0");
      const suf = isInProgress ? " left" : "";
      if (days > 0) return `${days}d ${pad(hrs)}h ${pad(mins)}m ${pad(secs)}s${suf}`;
      if (hrs > 0) return `${hrs}h ${pad(mins)}m ${pad(secs)}s${suf}`;
      return `${pad(mins)}m ${pad(secs)}s${suf}`;
    }

    function fmtClockDurationShort(secTotal) {
      const m = Math.max(1, Math.ceil(secTotal / 60));
      const h = Math.floor(m / 60), r = m % 60;
      return h > 0 ? (r > 0 ? `${h} h ${r} m` : `${h} h`) : `${r} m`;
    }

    function computeScheduleClockJS(st, nowMs = Date.now()) {
      const sc = st?.schedule || {};
      const todayCls = (sc.today_grouped && sc.today_grouped.length) ? sc.today_grouped : groupFlatClassesJS(sc.today_classes || []);
      const tomCls = (sc.tomorrow_grouped && sc.tomorrow_grouped.length) ? sc.tomorrow_grouped : groupFlatClassesJS(sc.tomorrow_classes || []);
      const merged = [];
      todayCls.forEach((slot, idx) => {
        const rng = istSlotRangeMs(slot, sc.today_date_iso, 0, nowMs);
        if (rng) merged.push({ order: merged.length, dayKey: "today", idx, slot, startMs: rng.startMs, endMs: rng.endMs });
      });
      tomCls.forEach((slot, idx) => {
        const rng = istSlotRangeMs(slot, sc.tomorrow_date_iso, 1, nowMs);
        if (rng) merged.push({ order: merged.length, dayKey: "tomorrow", idx, slot, startMs: rng.startMs, endMs: rng.endMs });
      });
      merged.sort((a, b) => a.startMs !== b.startMs ? a.startMs - b.startMs : a.order - b.order);

      const nowIstDay = getIstParts(nowMs).dayEpoch;
      const active = merged.find(m => m.startMs <= nowMs && nowMs < m.endMs);
      if (active) {
        const total = Math.max(1, active.endMs - active.startMs);
        const endsInSec = Math.max(0, (active.endMs - nowMs) / 1000);
        const progress = Math.max(0, Math.min(1, (nowMs - active.startMs) / total));
        const stLbl = active.slot.start || "";
        return {
          state: "in_progress",
          key: `now:${active.dayKey}:${active.idx}`,
          dayKey: active.dayKey,
          idx: active.idx,
          slot: active.slot,
          startMs: active.startMs,
          endMs: active.endMs,
          remainingSec: endsInSec,
          progress,
          dayOffset: 0,
          whenLabel: `Today${stLbl ? ", " + stLbl : ""}`
        };
      }
      const upcoming = merged.find(m => m.endMs > nowMs);
      if (upcoming) {
        const startsInSec = Math.max(0, (upcoming.startMs - nowMs) / 1000);
        const clsIstDay = getIstParts(upcoming.startMs).dayEpoch;
        const dayOffset = Math.round((clsIstDay - nowIstDay) / 86400000);
        const stLbl = upcoming.slot.start || "";
        const dayPrefix = dayOffset <= 0 ? "Today" : (dayOffset === 1 ? "Tomorrow" : "Upcoming");
        return {
          state: "upcoming",
          key: `next:${upcoming.dayKey}:${upcoming.idx}`,
          dayKey: upcoming.dayKey,
          idx: upcoming.idx,
          slot: upcoming.slot,
          startMs: upcoming.startMs,
          endMs: upcoming.endMs,
          remainingSec: startsInSec,
          progress: 0,
          dayOffset,
          whenLabel: `${dayPrefix}${stLbl ? ", " + stLbl : ""}`
        };
      }
      const reason = st?.schedule_clock?.reason || "No more classes in the last sync";
      return { state: "none", key: "none", reason };
    }

    function formatHolidayDate(dStr) {
      if (!dStr) return "";
      const m = String(dStr).trim().match(/^(\\d{1,2})\\/(\\d{1,2})\\/(\\d{4})$/);
      if (!m) return String(dStr);
      const dt = new Date(Number(m[3]), Number(m[2]) - 1, Number(m[1]));
      if (isNaN(dt.getTime())) return String(dStr);
      return dt.toLocaleDateString("en-US", { weekday: "short", day: "numeric", month: "short" });
    }
    function renderAlertRow(raw) {
      const txt = cleanLabel(raw || "");
      const m = txt.match(/^([^:]{2,28}):\\s*(.+)$/);
      if (m) {
        return `<div class="sub-strip" style="align-items:flex-start;gap:8px;"><span class="pill" style="flex-shrink:0;font-size:10px;padding:2px 7px;background:var(--c-elevated);color:var(--c-text-sec);border:1px solid var(--c-border);">${esc(m[1].trim())}</span><span style="flex:1;min-width:0;line-height:1.4;">${esc(m[2].trim())}</span></div>`;
      }
      return `<div class="sub-strip"><div class="sub-strip-left">${ICONS.bell}<span style="line-height:1.4;">${esc(txt)}</span></div></div>`;
    }
    function formatDetectedTime(ts) {
      if (!ts) return "";
      const dt = new Date(ts);
      if (isNaN(dt.getTime())) return "";
      return dt.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
    }
    function hashChangeSet(rc) {
      const s = String(rc?.timestamp || "") + "|" + (rc?.items || []).join("||");
      let h = 2166136261;
      for (let i = 0; i < s.length; i++) {
        h ^= s.charCodeAt(i);
        h = Math.imul(h, 16777619);
      }
      return String(h >>> 0);
    }
    function parseChangeBadge(detail) {
      const low = String(detail || "").toLowerCase();
      if (/\\b(removed|cancelled|dropped)\\b/.test(low)) return { tag: "REMOVED", cls: "pill-danger" };
      if (/\\b(added|new)\\b/.test(low) || low.includes("selected")) return { tag: "NEW", cls: "pill-safe" };
      return { tag: "UPDATED", cls: "pill-warn" };
    }
    function formatPlainSentence(detail) {
      const s = String(detail || "").trim();
      const m = s.match(/^([A-Z]{2,6}\\d{2,4}[A-Z]?)\\s*-\\s*(.+)$/);
      if (m) return `Updated ${m[1]} — ${m[2]}`;
      return s;
    }
    function groupChangesByTab(items) {
      const map = new Map();
      (items || []).forEach(raw => {
        const txt = cleanLabel(raw || "");
        const m = txt.match(/^([^:]{2,28}):\\s*(.+)$/);
        let tab = m ? m[1].trim() : "Portal";
        if (tab.toLowerCase() === "home / dashboard") tab = "Home";
        const detail = m ? m[2].trim() : txt;
        if (!map.has(tab)) map.set(tab, []);
        const list = map.get(tab);
        if (!list.includes(detail)) list.push(detail);
      });
      return Array.from(map.entries()).map(([tab, list]) => ({ tab, items: list }));
    }
    function hashChangeEvents(evs) {
      const sig = (evs || []).map(e => String(e.id || "")).join("|");
      let h = 2166136261;
      for (let i = 0; i < sig.length; i++) {
        h ^= sig.charCodeAt(i);
        h = Math.imul(h, 16777619);
      }
      return "ev_" + (h >>> 0).toString(16);
    }
    function renderChangeEventsHtml(events, colKey = "banner_ev") {
      const attn = (events || []).filter(e => e.severity === "attention");
      const info = (events || []).filter(e => e.severity === "info");
      const minor = (events || []).filter(e => e.severity === "minor");
      const visibleAll = attn.concat(info);
      const showAll = Boolean(openCollapsibles[colKey + "_all"]);
      const shown = showAll ? visibleAll : visibleAll.slice(0, 3);
      const hiddenCount = Math.max(0, visibleAll.length - 3);
      const kindMeta = (k) => {
        if (k === "attendance") return { ico: ICONS.chart, tone: "pill-info" };
        if (k === "marks") return { ico: ICONS.chart, tone: "pill-safe" };
        if (k === "exam" || k === "result") return { ico: ICONS.exam, tone: "pill-warn" };
        if (k === "fee") return { ico: ICONS.warn, tone: "pill-danger" };
        if (k === "timetable" || k === "holiday") return { ico: ICONS.calendar, tone: "pill-info" };
        return { ico: ICONS.bell, tone: "pill-pending" };
      };
      const chgBadge = (c) => {
        const u = String(c || "updated").toUpperCase();
        if (u === "REMOVED") return { txt: "REMOVED", cls: "pill-danger" };
        if (u === "NEW") return { txt: "NEW", cls: "pill-safe" };
        return { txt: "UPDATED", cls: "pill-warn" };
      };
      const rowsHtml = shown.map(ev => {
        const km = kindMeta(ev.kind);
        const cb = chgBadge(ev.change);
        const det = formatDetectedTime(ev.detected_at);
        const hasBA = Boolean(ev.before || ev.after);
        const baTxt = hasBA ? `${ev.before || "—"} → ${ev.after || "—"}` : "";
        const target = esc(ev.target_tab || "overview");
        return `<div style="background:var(--c-elevated);border:1px solid var(--c-border);border-radius:var(--r-md);padding:9px 10px;display:flex;align-items:flex-start;gap:9px;">
          <span class="pill ${km.tone}" style="padding:5px;border-radius:var(--r-sm);flex-shrink:0;margin-top:2px;">${km.ico}</span>
          <div style="flex:1;min-width:0;display:flex;flex-direction:column;gap:3px;">
            <div style="display:flex;align-items:center;justify-content:space-between;gap:6px;">
              <span style="font-size:var(--t-sm);font-weight:700;color:var(--c-text);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${esc(ev.title || "Update")}</span>
              <span class="pill ${cb.cls}" style="font-size:9.5px;padding:1px 6px;flex-shrink:0;">${cb.txt}</span>
            </div>
            <div style="font-size:var(--t-xs);color:var(--c-text-sec);line-height:1.35;">${esc(ev.detail || "")}</div>
            <div style="display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap;margin-top:2px;">
              <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                ${baTxt ? `<span class="pill pill-pending num" style="font-size:10px;padding:1px 7px;">${esc(baTxt)}</span>` : ""}
                ${det ? `<span style="font-size:10.5px;color:var(--c-text-muted);">${esc(det)}</span>` : ""}
              </div>
              <button type="button" class="banner-btn" style="min-height:24px;padding:0 8px;font-size:10.5px;" onclick="setTab('${target}')">View ›</button>
            </div>
          </div>
        </div>`;
      }).join("");
      const moreBtn = hiddenCount > 0
        ? `<button type="button" class="banner-btn" style="align-self:flex-start;min-height:28px;margin-top:2px;" onclick="openCollapsibles['${colKey}_all']=!openCollapsibles['${colKey}_all'];render();">${showAll ? "Show fewer" : "Show " + hiddenCount + " more"}</button>`
        : "";
      const minorOpen = Boolean(openCollapsibles[colKey + "_minor"]);
      const minorHtml = minor.length
        ? `<details class="exempt-details${minorOpen ? " col-open" : ""}" data-col-key="${colKey}_minor" ${minorOpen ? "open" : ""} style="border-top:none;margin-top:4px;padding-top:0;">
            <summary onclick="return toggleCollapsible(this, event)" style="padding:4px 0;font-size:11px;color:var(--c-text-muted);"><span>Minor page changes (${minor.length})</span>${ICONS.chevron}</summary>
            <div class="col-panel"><div class="col-inner" style="display:flex;flex-direction:column;gap:4px;padding-top:4px;">
              ${minor.map(m => `<div style="font-size:11px;color:var(--c-text-sec);">${esc(m.tab || "Portal")}: ${esc(m.detail || "")}</div>`).join("")}
            </div></div>
          </details>`
        : "";
      return `<div style="display:flex;flex-direction:column;gap:6px;margin-top:6px;">${rowsHtml}${moreBtn}${minorHtml}</div>`;
    }
    function renderGroupedAlertsHtml(items, ts, colKey) {
      const groups = groupChangesByTab(items);
      const detTime = formatDetectedTime(ts);
      const isOpen = Boolean(openCollapsibles[colKey]);
      return `<div style="display:flex;flex-direction:column;gap:6px;margin-top:6px;">${groups.map((g, gi) => {
        const k = `${colKey}_${gi}`;
        const gOpen = openCollapsibles[k] !== undefined ? Boolean(openCollapsibles[k]) : isOpen;
        const cntLabel = `${g.items.length} update${g.items.length === 1 ? "" : "s"}`;
        return `<details class="exempt-details${gOpen ? " col-open" : ""}" data-col-key="${esc(k)}" ${gOpen ? "open" : ""} style="border-top:none;margin-top:0;padding-top:0;">
          <summary onclick="return toggleCollapsible(this, event)" style="background:var(--c-surface);border:1px solid var(--c-border);border-radius:var(--r-md);padding:8px 10px;">
            <span style="display:flex;align-items:center;gap:8px;min-width:0;">
              <span class="pill" style="background:var(--c-elevated);color:var(--c-text);border:1px solid var(--c-border);font-size:10.5px;">${esc(g.tab)} · ${esc(cntLabel)}</span>
              ${detTime ? `<span style="font-size:10.5px;color:var(--c-text-muted);">detected ${esc(detTime)}</span>` : ""}
            </span>
            ${ICONS.chevron}
          </summary>
          <div class="col-panel"><div class="col-inner"><div style="display:flex;flex-direction:column;gap:5px;padding-top:6px;">
            ${g.items.map(it => {
              const b = parseChangeBadge(it);
              return `<div class="sub-strip" style="align-items:flex-start;gap:8px;"><span class="pill ${b.cls}" style="flex-shrink:0;font-size:9.5px;padding:2px 6px;">${b.tag}</span><span style="flex:1;min-width:0;line-height:1.4;">${esc(formatPlainSentence(it))}</span></div>`;
            }).join("")}
          </div></div></div>
        </details>`;
      }).join("")}</div>`;
    }
    function groupFlatClassesJS(entries) {
      if (!Array.isArray(entries) || !entries.length) return [];
      const first = entries[0];
      if (first && typeof first === "object" && ("start" in first || "course_code" in first || "title" in first)) {
        return entries;
      }
      const out = [];
      let cur = null;
      const trRe = /^\\s*(\\d{1,2}:\\d{2}(?:\\s*(?:AM|PM))?)\\s*[-–to]+\\s*(\\d{1,2}:\\d{2}(?:\\s*(?:AM|PM))?)(?:\\s+(.*))?$/i;
      const grpRe = /^\\s*(?:Group\\s*\\/\\s*Sec|Group)\\s*[-:]\\s*(.+)$/i;
      const facIdRe = /^\\s*(?:Faculty\\s*[:\\-]\\s*)?(.+?)\\s*\\((\\d{3,})\\)\\s*$/i;
      const roomRe = /^\\s*(?:Room(?:\\s*No)?\\s*[:\\-]?\\s*[A-Za-z0-9\\-]+|[A-Z]{1,3}\\d{0,2}\\s*-\\s*[A-Za-z0-9\\-]+|(?:Lab|LT|Hall|Block)\\s*[-:]?\\s*[A-Za-z0-9\\-]+)\\s*$/i;
      const codeSplitRe = /^\\s*([A-Z]{2,6}\\d{2,4}[A-Z]?)\\s*[-–:]\\s*(.+)$/;
      entries.forEach(raw => {
        if (raw && typeof raw === "object") {
          out.push({ start: null, end: null, course_code: null, title: raw.course || "Class", alias: raw.alias || null, faculty_name: raw.faculty || null, room: raw.room || null, group: raw.group || null, extra: [], _timeStr: raw.time || "" });
          return;
        }
        const ln = String(raw || "").trim();
        if (!ln) return;
        const tm = ln.match(trRe);
        if (tm) {
          let rest = (tm[3] || "").trim().replace(/\\s+/g, " ");
          let code = null, title = rest;
          const cm = rest.match(codeSplitRe);
          if (cm) { code = cm[1].toUpperCase(); title = cm[2].trim(); }
          cur = { start: tm[1].trim(), end: tm[2].trim(), course_code: code, title: title || "Class", alias: (code && state?.course_aliases?.[code]) || null, faculty_name: null, faculty_id: null, group: null, room: null, extra: [] };
          out.push(cur);
          return;
        }
        if (cur) {
          const gm = ln.match(grpRe);
          if (gm && !cur.group) { cur.group = gm[1].trim(); return; }
          const fm = ln.match(facIdRe);
          if (fm && !cur.faculty_name) { cur.faculty_name = fm[1].trim(); cur.faculty_id = fm[2].trim(); return; }
          if (roomRe.test(ln) && !cur.room) { cur.room = ln; return; }
          cur.extra.push(ln);
          return;
        }
        cur = { start: null, end: null, course_code: null, title: ln, alias: null, faculty_name: null, group: null, room: null, extra: [] };
        out.push(cur);
      });
      return out;
    }
    function cleanLabel(s) {
      return Array.from(String(s ?? "")).filter(ch => {
        const cp = ch.codePointAt(0) || 0;
        return cp < 0x2600 || (cp >= 0x2000 && cp <= 0x20FF);
      }).join("").replace(/\\s+/g, " ").trim();
    }

    function setToast(msg) {
      ["mobToast", "deskToast"].forEach(id => {
        const node = document.getElementById(id);
        if (node) node.textContent = msg || "";
      });
      const fa = document.getElementById("mobFooterAge");
      if (fa) fa.style.display = msg ? "none" : "inline";
    }

    function positionTabPill(skipAnim = false) {
      const mobPill = document.getElementById("mobTabPill");
      const mobBtn = document.querySelector(`.bnav-btn[data-tab="${activeTab}"]`);
      if (mobPill && mobBtn && mobBtn.offsetWidth > 0) {
        if (skipAnim) mobPill.style.transition = "none";
        mobPill.style.width = mobBtn.offsetWidth + "px";
        mobPill.style.transform = `translateX(${mobBtn.offsetLeft}px)`;
        if (skipAnim) { void mobPill.offsetWidth; mobPill.style.transition = ""; }
      }
      const deskPill = document.getElementById("deskTabPill");
      const deskBtn = document.querySelector(`.snav-btn[data-tab="${activeTab}"]`);
      if (deskPill && deskBtn && deskBtn.offsetHeight > 0) {
        if (skipAnim) deskPill.style.transition = "none";
        deskPill.style.transform = `translateY(${deskBtn.offsetTop}px)`;
        if (skipAnim) { void deskPill.offsetWidth; deskPill.style.transition = ""; }
      }
    }

    function setTab(t) {
      const changed = activeTab !== t;
      if (changed) {
        pendingTabDir = (TAB_ORDER[t] ?? 0) >= (TAB_ORDER[activeTab] ?? 0) ? 1 : -1;
        pendingTabAnim = true;
      }
      activeTab = t;
      if (changed && (t === "overview" || t === "marks")) {
        enteredTabs[t] = false;
      }
      if (changed && t === "timetable") {
        enteredTimetable = false;
      }
      document.querySelectorAll("[data-tab]").forEach(b => {
        const on = b.dataset.tab === t;
        b.classList.toggle("active", on);
        if (on) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current");
      });
      positionTabPill(false);
      const meta = TAB_META[t] || TAB_META.overview;
      const dt = document.getElementById("deskViewTitle");
      const ds = document.getElementById("deskViewSub");
      if (dt) dt.textContent = meta.title;
      if (ds) ds.textContent = meta.sub;
      render();
    }

    const simPctRafs = {};

    function tweenPctText(pctEl, code, fromPct, toPct, finalText) {
      if (simPctRafs[code]) { cancelAnimationFrame(simPctRafs[code]); delete simPctRafs[code]; }
      if (isReducedMotion() || Math.abs(toPct - fromPct) < 0.01) {
        pctEl.textContent = finalText;
        return;
      }
      const start = performance.now();
      const dur = 220;
      const step = (now) => {
        const p = Math.min(1, (now - start) / dur);
        const eased = 1 - Math.pow(1 - p, 3);
        if (p >= 1) {
          pctEl.textContent = finalText;
          delete simPctRafs[code];
        } else {
          pctEl.textContent = (fromPct + (toPct - fromPct) * eased).toFixed(2) + "%";
          simPctRafs[code] = requestAnimationFrame(step);
        }
      };
      simPctRafs[code] = requestAnimationFrame(step);
    }

    function updateCourseSimUI(code) {
      const c = (state?.courses || []).find(item => item.code === code);
      const row = Array.from(document.querySelectorAll(".course-row[data-course]")).find(el => el.dataset.course === code);
      if (!c || !row) { render(); return; }

      const attThresh = state?.thresholds?.attendance ?? 78;
      const greenThresh = state?.thresholds?.green ?? 85;
      const st = calcStats(c);
      const isDanger = st.pct < attThresh;
      const isWarn = !isDanger && st.pct < greenThresh;
      const strokeCol = isDanger ? "var(--c-danger)" : (isWarn ? "var(--c-warn)" : "var(--c-safe)");
      const pillCls = isDanger ? "pill-danger" : (isWarn ? "pill-warn" : "pill-safe");
      const pillIco = isDanger || isWarn ? ICONS.warn : ICONS.check;

      row.classList.toggle("near-danger", isDanger);
      row.classList.toggle("near-warn", isWarn);

      const arc = row.querySelector(".ring-arc");
      if (arc) {
        const r = 21, circ = 2 * Math.PI * r;
        const ratio = Math.max(0, Math.min(1, st.pct / 100));
        const targetOffset = circ * (1 - ratio);
        if (!isReducedMotion()) arc.classList.add("sim-step");
        arc.setAttribute("stroke", strokeCol);
        arc.style.strokeDashoffset = targetOffset.toFixed(2);
      }

      const pctEl = row.querySelector(".ring-pct");
      if (pctEl) {
        const fromPct = parseFloat(pctEl.textContent);
        const finalPctStr = st.pct.toFixed(2) + "%";
        pctEl.removeAttribute("data-count-target");
        tweenPctText(pctEl, code, isNaN(fromPct) ? st.pct : fromPct, st.pct, finalPctStr);
      }

      const simSlot = row.querySelector(".sim-pill-slot");
      if (simSlot) {
        const hadSim = simSlot.children.length > 0;
        if (st.off !== 0 && !hadSim) {
          simSlot.innerHTML = `<span class="pill pill-warn sim-tag-enter" style="padding:2px 6px;font-size:10px;">SIM</span>`;
        } else if (st.off === 0 && hadSim) {
          simSlot.innerHTML = "";
        }
      }

      const metaEl = row.querySelector(".c-meta");
      if (metaEl) metaEl.textContent = `${c.code} • ${st.att}/${st.tot} lectures`;

      const pillEl = row.querySelector(".skips-pill");
      if (pillEl) {
        const nextCls = `skips-pill ${pillCls}`;
        const nextHtml = `${pillIco}<span>${esc(st.skips)}</span>`;
        const changed = pillEl.className.replace(" pill-morphing", "") !== nextCls || pillEl.textContent !== st.skips;
        pillEl.className = nextCls;
        pillEl.innerHTML = nextHtml;
        if (changed && !isReducedMotion()) {
          void pillEl.offsetWidth;
          pillEl.classList.add("pill-morphing");
        }
      }

      const lblEl = row.querySelector(".step-lbl");
      if (lblEl) {
        lblEl.textContent = st.off < 0 ? `Miss ${-st.off}` : (st.off > 0 ? `+${st.off} Att` : "What-If");
      }

      const headSlot = document.getElementById("attHeadAction");
      if (headSlot) {
        const simActive = Object.keys(simOffsets).length > 0;
        headSlot.innerHTML = simActive
          ? `<button class="pill pill-warn sim-tag-enter" onclick="resetSim()" aria-label="Reset attendance simulation">${ICONS.undo}<span>Reset</span></button>`
          : `<span class="num">${esc(state.ok_count || 0)}/${esc(state.active_count || 0)} ≥ ${attThresh}%</span>`;
      }
      prevOverviewSig = [...(state.courses || [])].sort((a, b) => ((a.safe_skips ?? 0) - (b.safe_skips ?? 0)) || ((a.pct ?? 0) - (b.pct ?? 0)))
        .map(item => `${item.code}:${calcStats(item).pct.toFixed(2)}`).join("|") + "|" + (state.marks_summary?.total_str || "");
    }

    function adj(code, delta) {
      try {
        if (typeof navigator !== "undefined" && typeof navigator.vibrate === "function") {
          navigator.vibrate(10);
        }
      } catch {}
      const cur = simOffsets[code] || 0;
      const nxt = Math.max(-25, Math.min(25, cur + delta));
      if (nxt === 0) delete simOffsets[code]; else simOffsets[code] = nxt;
      if (activeTab === "overview") updateCourseSimUI(code);
      else render();
    }

    function resetSim() {
      const touched = Object.keys(simOffsets);
      touched.forEach(k => delete simOffsets[k]);
      if (activeTab === "overview") touched.forEach(code => updateCourseSimUI(code));
      else render();
    }

    function calcStats(c) {
      const off = simOffsets[c.code] || 0;
      if (off === 0) return { att: c.attended, tot: c.total, pct: c.pct, skips: c.safe_skips_label, rawSkips: c.safe_skips, off: 0 };
      const attThresh = state?.thresholds?.attendance ?? 78;
      const t = attThresh / 100;
      const att = off < 0 ? c.attended : c.attended + off;
      const tot = c.total + Math.abs(off);
      const pct = tot > 0 ? (att / tot) * 100 : 0;
      let skips, rawSkips;
      if (pct >= attThresh) {
        rawSkips = Math.floor((att - t * tot) / t);
        skips = "+" + rawSkips + " safe";
      } else {
        const need = Math.max(1, Math.ceil((t * tot - att) / (1 - t)));
        rawSkips = -need;
        skips = "Need " + need;
      }
      return { att, tot, pct, skips, rawSkips, off };
    }

    function countdownTo(dateStr, timeStr) {
      if (!dateStr) return "";
      const [d, m, y] = dateStr.split("/").map(Number);
      const [hh, mm] = (timeStr || "09:00").split(":").map(Number);
      const target = new Date(y, m - 1, d, hh || 9, mm || 0, 0);
      const sec = Math.floor((target - new Date()) / 1000);
      if (sec <= 0) return sec > -10800 ? "LIVE NOW" : "DONE";
      const days = Math.floor(sec / 86400);
      const h = Math.floor((sec % 86400) / 3600);
      const min = Math.floor((sec % 3600) / 60);
      const s = sec % 60;
      const pad = n => String(n).padStart(2, "0");
      return days > 0 ? `${days}d ${pad(h)}h ${pad(min)}m ${pad(s)}s` : `${pad(h)}h ${pad(min)}m ${pad(s)}s`;
    }

    function parseTargetChips(targetsStr) {
      if (!targetsStr) return [];
      const rawParts = targetsStr.split(" • ").map(tok => {
        const [grade, rest] = tok.split(":").map(x => x.trim());
        const isSecured = rest === "Safe";
        const num = isSecured ? 0 : parseFloat(rest);
        return { grade, text: rest, isSecured, need: isNaN(num) ? 999 : num };
      });
      const positive = rawParts.filter(p => !p.isSecured && p.need < 999);
      const minNeed = positive.length ? Math.min(...positive.map(p => p.need)) : null;
      return rawParts.map(p => ({ ...p, isNearest: !p.isSecured && minNeed !== null && p.need === minNeed }));
    }

    function parseTargetsForExam(code) {
      const m = (state?.marks_summary?.items || []).find(it => it.code === code);
      if (!m || !m.targets_str) return null;
      const chips = parseTargetChips(m.targets_str);
      return chips.length ? { scoreStr: m.score_str, pctStr: m.pct_str, chips } : null;
    }

    function dismissSyncError() {
      syncErrorMsg = "";
      if (syncPhase === "error") syncPhase = "idle";
      updateSyncUI();
      render();
    }

    function updateSyncUI() {
      const specs = [
        { id: "mobQuickBtn", mode: "quick", defLabel: "Quick Scan", defIco: ICONS.bolt, prim: false },
        { id: "deskQuickBtn", mode: "quick", defLabel: "Quick Scan", defIco: ICONS.bolt, prim: false },
        { id: "mobFullBtn", mode: "full", defLabel: "Full Audit", defIco: ICONS.refresh, prim: true },
        { id: "deskFullBtn", mode: "full", defLabel: "Full Audit", defIco: ICONS.refresh, prim: true }
      ];
      for (const s of specs) {
        const b = document.getElementById(s.id);
        if (!b) continue;
        const isTarget = syncMode === s.mode;
        b.disabled = isScanning;
        let cls = "action-btn" + (s.prim ? " primary" : "");
        let icoHtml = s.defIco;
        let icoCls = "btn-ico";
        let label = s.defLabel;
        if (isTarget && syncPhase === "loading") {
          icoHtml = ICONS.spinner;
          icoCls = "btn-ico btn-spin";
          label = "Syncing...";
        } else if (isTarget && syncPhase === "success") {
          cls += " sync-ok";
          icoHtml = ICONS.check;
          icoCls = "btn-ico sync-check-pop";
          label = "Synced";
        } else if (isTarget && syncPhase === "error") {
          cls += " sync-err";
          icoHtml = ICONS.warn;
          label = "Retry";
        }
        b.className = cls;
        b.innerHTML = `<span class="${icoCls}">${icoHtml}</span><span>${label}</span>`;
      }
      if (state) {
        const rc = state.recent_changes || {};
        const dismissedTs = localStorage.getItem("amizone_dismissed_alert") || "";
        const showChangeAlert = rc.has_changes && rc.items?.length && rc.timestamp !== dismissedTs;
        const feeAlert = Boolean(state.fees?.has_alert);
        const isAlertState = !state.is_all_clear || feeAlert;
        let dataAgeHours = 0;
        if (state.timestamp) {
          const parsed = new Date(state.timestamp);
          if (!isNaN(parsed.getTime())) dataAgeHours = (Date.now() - parsed.getTime()) / 3600000;
        }
        const isStale = dataAgeHours >= 24;
        const statusText = feeAlert ? "FEE ALERT" : (!state.is_all_clear ? "ACTION NEEDED" : (showChangeAlert ? "UPDATED" : "ALL CLEAR"));
        const statusCls = isAlertState ? "pill pill-danger" : (isStale ? "pill pill-warn" : "pill pill-safe");
        const statusIcon = isAlertState ? ICONS.warn : ICONS.check;
        const showGlow = clearGlowActive && statusText === "ALL CLEAR" && !isReducedMotion();
        ["mobStatusBadge", "deskStatusBadge"].forEach(id => {
          const node = document.getElementById(id);
          if (node) {
            node.className = statusCls;
            node.innerHTML = statusIcon + "<span>" + esc(statusText) + "</span>" + (showGlow ? '<span class="badge-glow" aria-hidden="true"></span>' : "");
          }
        });
      }
    }

    function applySyncSuccess(mode) {
      if (syncResetTimer) { clearTimeout(syncResetTimer); syncResetTimer = null; }
      isScanning = false;
      syncPhase = "success";
      syncMode = mode;
      syncErrorMsg = "";
      clearGlowActive = true;
      setToast("Snapshot updated");
      updateSyncUI();
      syncResetTimer = setTimeout(() => {
        if (syncPhase === "success") {
          syncPhase = "idle";
          syncMode = null;
          clearGlowActive = false;
          updateSyncUI();
        }
      }, 2400);
      setTimeout(() => { if (!isScanning) setToast(""); }, 3500);
    }

    function applySyncError(mode, msg) {
      if (syncResetTimer) { clearTimeout(syncResetTimer); syncResetTimer = null; }
      isScanning = false;
      syncPhase = "error";
      syncMode = mode;
      lastSyncMode = mode;
      syncErrorMsg = msg || "Unable to complete portal sync.";
      clearGlowActive = false;
      setToast("");
      updateSyncUI();
      render();
    }

    let pollTimer = null;

    function startPostTriggerPoll(prevTs, mode) {
      if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
      let attempts = 0;
      pollTimer = setInterval(async () => {
        attempts += 1;
        await refreshData();
        if (state?.timestamp && state.timestamp !== prevTs) {
          clearInterval(pollTimer);
          pollTimer = null;
          render();
          applySyncSuccess(mode);
          return;
        }
        if (attempts >= 12) {
          clearInterval(pollTimer);
          pollTimer = null;
          applySyncError(mode, "Portal sync timed out waiting for snapshot update. Retry when Mac is awake.");
        }
      }, 3000);
    }

    async function triggerScan(mode) {
      if (DEMO_SYNC) {
        if (syncResetTimer) { clearTimeout(syncResetTimer); syncResetTimer = null; }
        syncPhase = "loading";
        syncMode = mode;
        lastSyncMode = mode;
        isScanning = true;
        syncErrorMsg = "";
        clearGlowActive = false;
        setToast("Simulating " + mode + " sync...");
        updateSyncUI();
        if (DEMO_SYNC === "loading") return;
        syncResetTimer = setTimeout(() => {
          if (DEMO_SYNC === "error") {
            applySyncError(mode, "Simulated sync error — Mac unreachable or portal timeout.");
          } else {
            applySyncSuccess(mode);
          }
        }, isReducedMotion() ? 60 : 320);
        return;
      }
      const prevTs = state?.timestamp || null;
      if (syncResetTimer) { clearTimeout(syncResetTimer); syncResetTimer = null; }
      isScanning = true;
      syncPhase = "loading";
      syncMode = mode;
      lastSyncMode = mode;
      syncErrorMsg = "";
      clearGlowActive = false;
      setToast("Dispatching " + mode + " scan...");
      updateSyncUI();
      try {
        const sep = qs ? "&" : "?";
        const r = await fetch(`/api/widget/trigger${qs}${sep}mode=${mode}`);
        if (!r.ok) throw new Error("HTTP " + r.status);
        const d = await r.json();
        if (d.mac_online) {
          setToast("Scanning Mac (~" + (mode === "full" ? "18s" : "4s") + ")");
          startPostTriggerPoll(prevTs, mode);
        } else {
          applySyncError(mode, "Mac is offline or sleeping — wake your Mac and tap Retry.");
        }
      } catch (e) {
        applySyncError(mode, "Unable to reach cloud bridge (" + (e?.message || "network error") + ").");
      }
    }

    function toggleCollapsible(summaryEl, e) {
      if (e) e.preventDefault();
      const details = summaryEl && summaryEl.closest ? summaryEl.closest("details") : null;
      if (!details) return false;
      const key = details.dataset.colKey || "";
      if (details._colCloseTimer) { clearTimeout(details._colCloseTimer); details._colCloseTimer = null; }
      const isCurrentlyOpen = details.open && details.classList.contains("col-open");
      if (!isCurrentlyOpen) {
        if (key) openCollapsibles[key] = true;
        details.open = true;
        if (isReducedMotion()) {
          details.classList.add("col-open");
        } else {
          details.classList.remove("col-open");
          requestAnimationFrame(() => requestAnimationFrame(() => details.classList.add("col-open")));
        }
      } else {
        if (key) openCollapsibles[key] = false;
        details.classList.remove("col-open");
        if (isReducedMotion()) {
          details.open = false;
        } else {
          const panel = details.querySelector(".col-panel");
          let settled = false;
          const finish = () => {
            if (settled) return;
            settled = true;
            if (details._colCloseTimer) { clearTimeout(details._colCloseTimer); details._colCloseTimer = null; }
            if (!details.classList.contains("col-open")) details.open = false;
          };
          if (panel) {
            panel.addEventListener("transitionend", ev => {
              if (ev.target === panel && ev.propertyName === "grid-template-rows") finish();
            }, { once: true });
          }
          details._colCloseTimer = setTimeout(finish, 280);
        }
      }
      return false;
    }

    function dismissAlert(hashVal) {
      if (hashVal) localStorage.setItem("amizone_dismissed_hash", hashVal);
      render();
    }

    function renderSkeleton() {
      return `<div class="ov-layout">
        <div class="ov-main">
          <div class="card" style="display:flex;flex-direction:column;gap:12px;">
            <div class="skel-bar" style="width:42%;height:12px;"></div>
            <div class="skel-bar" style="width:55%;height:26px;"></div>
            <div class="skel-bar" style="width:88%;height:16px;"></div>
          </div>
          <div class="card" style="display:flex;flex-direction:column;gap:12px;">
            <div class="skel-bar" style="width:32%;height:12px;"></div>
            ${[1, 2, 3].map(() => `<div style="display:flex;align-items:center;gap:12px;"><div class="skel-circle"></div><div style="flex:1;display:flex;flex-direction:column;gap:8px;"><div class="skel-bar" style="width:50%;"></div><div class="skel-bar" style="width:72%;height:11px;"></div></div></div>`).join("")}
          </div>
        </div>
        <div class="ov-side-only">
          <div class="card" style="display:flex;flex-direction:column;gap:10px;"><div class="skel-bar" style="width:45%;"></div><div class="skel-bar" style="width:85%;"></div></div>
          <div class="card" style="display:flex;flex-direction:column;gap:10px;"><div class="skel-bar" style="width:40%;"></div><div class="skel-bar" style="width:90%;"></div><div class="skel-bar" style="width:75%;"></div></div>
        </div>
      </div>`;
    }

    function render() {
      const el = document.getElementById("content");
      if (!state) {
        if (isLoadingInitial && !fetchError) {
          el.innerHTML = renderSkeleton();
          updateSyncUI();
          return;
        }
        el.innerHTML = `<div class="banner danger">
          <div class="banner-head">
            <span class="banner-title">${ICONS.warn}<span>Unable to load portal snapshot</span></span>
            <button class="banner-btn" onclick="refreshData(true)">Retry</button>
          </div>
          <div class="banner-body">${esc(fetchError || "Check your connection or cloud sync token, then retry.")}</div>
        </div>`;
        return;
      }

      const rc = state.recent_changes || {};
      const hasTypedEvents = Array.isArray(state.change_events);
      const typedEvents = hasTypedEvents ? state.change_events : [];
      const typedAttn = typedEvents.filter(e => e.severity === "attention");
      const typedInfo = typedEvents.filter(e => e.severity === "info");
      const typedPrimary = typedAttn.concat(typedInfo);
      const evHash = hashChangeEvents(typedPrimary);
      const rcHash = hasTypedEvents ? evHash : hashChangeSet(rc);
      const dismissedHash = localStorage.getItem("amizone_dismissed_hash") || "";
      const showChangeAlert = hasTypedEvents
        ? (typedPrimary.length > 0 && evHash !== dismissedHash)
        : (rc.has_changes && rc.items?.length && rcHash !== dismissedHash);
      const feeAlert = Boolean(state.fees?.has_alert);
      const isAlertState = !state.is_all_clear || feeAlert || (showChangeAlert && hasTypedEvents && typedAttn.length > 0);
      const bannerTone = feeAlert ? "danger" : (hasTypedEvents ? (typedAttn.length > 0 ? "warn" : "neutral") : "warn");
      const changesSummary = hasTypedEvents
        ? (typedAttn.length > 0 ? `${typedAttn.length} need attention` : `${typedInfo.length} update${typedInfo.length === 1 ? "" : "s"}`)
        : (rc.freshness || "");

      let dataAgeHours = 0;
      if (state.timestamp) {
        const parsed = new Date(state.timestamp);
        if (!isNaN(parsed.getTime())) dataAgeHours = (Date.now() - parsed.getTime()) / 3600000;
      }
      const isStale = dataAgeHours >= 24;

      const statusText = feeAlert ? "FEE ALERT" : (!state.is_all_clear ? "ACTION NEEDED" : (showChangeAlert ? "UPDATED" : "ALL CLEAR"));
      const statusCls = isAlertState ? "pill pill-danger" : (isStale ? "pill pill-warn" : "pill pill-safe");
      const statusIcon = isAlertState ? ICONS.warn : ICONS.check;

      ["mobStatusBadge", "deskStatusBadge"].forEach(id => {
        const node = document.getElementById(id);
        if (node) {
          node.className = statusCls;
          node.innerHTML = statusIcon + "<span>" + esc(statusText) + "</span>";
        }
      });
      ["mobMacDot", "deskMacDot"].forEach(id => {
        const node = document.getElementById(id);
        if (node) node.className = "dot" + (state.mac_online ? "" : " offline");
      });
      const freshLabel = "Synced " + (state.freshness || "recently") + " • Mac " + (state.mac_status || "Unknown");
      ["mobFreshness", "deskFreshness"].forEach(id => {
        const node = document.getElementById(id);
        if (node) node.textContent = freshLabel;
      });
      ["mobFeeDot", "deskFeeDot"].forEach(id => {
        const node = document.getElementById(id);
        if (node) node.style.display = feeAlert ? "inline-block" : "none";
      });
      updateSyncUI();

      const bannersHtml = [
        syncErrorMsg ? `<div class="banner danger">
          <div class="banner-head">
            <span class="banner-title">${ICONS.warn}<span>Sync failed</span></span>
            <div style="display:flex;gap:6px;">
              <button class="banner-btn" onclick="triggerScan('${esc(lastSyncMode || "quick")}')">Retry</button>
              <button class="banner-btn" onclick="dismissSyncError()">Dismiss</button>
            </div>
          </div>
          <div class="banner-body">${esc(syncErrorMsg)}</div>
        </div>` : "",
        fetchError ? `<div class="banner danger">
          <div class="banner-head">
            <span class="banner-title">${ICONS.warn}<span>Refresh failed — showing cached data (${esc(state.freshness || "unknown age")})</span></span>
            <button class="banner-btn" onclick="refreshData(true)">Retry</button>
          </div>
          <div class="banner-body">${esc(fetchError)}</div>
        </div>` : "",
        (!fetchError && isStale) ? `<div class="banner warn">
          <div class="banner-head">
            <span class="banner-title">${ICONS.clock}<span>Snapshot is ${esc(state.freshness || Math.floor(dataAgeHours) + "h old")}</span></span>
            <button class="banner-btn" onclick="triggerScan('quick')">Sync Now</button>
          </div>
          <div class="banner-body">Displaying last synced portal state. Run Quick Scan when your Mac is awake for live data.</div>
        </div>` : "",
        (showChangeAlert || feeAlert) ? `<div class="banner ${bannerTone}">
          <div class="banner-head">
            <span class="banner-title">${feeAlert ? ICONS.warn : ICONS.bell}<span>${feeAlert ? "Portal & Fee Alert" : "Changes detected"} ${changesSummary ? "· " + esc(changesSummary) : ""}</span></span>
            ${showChangeAlert ? `<button class="banner-btn" onclick="dismissAlert('${esc(rcHash)}')">Dismiss</button>` : ""}
          </div>
          <div class="banner-body">${(feeAlert && (state.fees?.alerts || []).length)
            ? `<div style="display:flex;flex-direction:column;gap:6px;margin-top:6px;">${state.fees.alerts.slice(0, 4).map(renderAlertRow).join("")}</div>`
            : (hasTypedEvents ? renderChangeEventsHtml(typedEvents, "banner_ev") : renderGroupedAlertsHtml(rc.items || [], rc.timestamp, "banner_alerts"))}</div>
        </div>` : ""
      ].filter(Boolean).join("");

      if (activeTab === "overview") {
        // 1. Hero Card — Next Exam always primary when present, escalating color + full wrapping title + What You Need targets
        let heroHtml = "";
        const clockJS = computeScheduleClockJS(state);
        lastClockKey = clockJS.key;
        if (state.next_exam) {
          const ex = state.next_exam;
          const d = Number(ex.days_until ?? 0);
          const isUrgent = d <= 1 || DEMO_URGENT;
          if (isUrgent && !isReducedMotion()) {
            if (urgentPulseEpoch === null) urgentPulseEpoch = performance.now();
          } else {
            urgentPulseEpoch = null;
          }
          const pulseDelay = (isUrgent && urgentPulseEpoch !== null)
            ? `animation-delay:-${Math.floor((performance.now() - urgentPulseEpoch) % 2500)}ms;`
            : "";
          const tone = isUrgent ? "tone-danger" : (d <= 7 ? "tone-warn" : "tone-info");
          const pillCls = isUrgent ? "pill-danger" : (d <= 7 ? "pill-warn" : "pill-info");
          const urgencyTxt = d === 0 ? "EXAM TODAY" : (d === 1 ? "EXAM TOMORROW" : `NEXT EXAM IN ${d} DAYS`);
          const cd = countdownTo(ex.date, ex.time);
          const tgt = parseTargetsForExam(ex.code);
          const targetsHtml = tgt ? `<div class="targets-box">
            <div class="targets-label">
              <span>What you need in final theory</span>
              <span class="num">Internal ${esc(tgt.scoreStr)} (${esc(tgt.pctStr)})</span>
            </div>
            <div class="chips-row">${tgt.chips.map(ch =>
              `<span class="target-chip ${ch.isSecured ? "secured" : (ch.isNearest ? "nearest" : "")}">${ch.isSecured ? ICONS.check : ""}<span>${esc(ch.grade)}</span><span>${ch.isSecured ? "Secured" : esc(ch.text)}</span></span>`
            ).join("")}</div>
          </div>` : "";
          let npStrip = "";
          if (clockJS.state === "in_progress" || clockJS.state === "upcoming") {
            const isLive = clockJS.state === "in_progress";
            const s = clockJS.slot;
            const cCode = s.course_code || "";
            const cTitle = (cCode && state?.course_aliases?.[cCode]) || s.alias || s.title || s.course || "Class";
            const cTime = (s.start && s.end) ? `${s.start} - ${s.end}` : (s.time || clockJS.whenLabel);
            const cRoom = s.room ? ` (${s.room})` : "";
            const cdTxt = fmtClockDurationShort(clockJS.remainingSec) + (isLive ? " left" : "");
            npStrip = `<div class="sub-strip" id="ovSubPeriod">
              <div class="sub-strip-left">${ICONS.clock}<span class="sub-strip-text"><b>${isLive ? "In class" : ("Next (" + esc(clockJS.whenLabel) + ")")}:</b> ${esc(cTitle)} • ${esc(cTime)}${esc(cRoom)}</span></div>
              <span class="pill ${isLive ? "pill-safe" : "pill-info"} num" id="ovSubPeriodCd">${esc(cdTxt)}</span>
            </div>`;
          }
          heroHtml = `<section class="hero-card ${tone}${isUrgent ? " urgent-pulse" : ""}" aria-label="Next exam countdown">
            ${(isUrgent && !isReducedMotion()) ? `<span class="hero-glow" style="${pulseDelay}" aria-hidden="true"></span>` : ""}
            <div class="hero-top">
              <span class="pill ${pillCls}">${isUrgent ? ICONS.warn : ICONS.exam}<span>${urgencyTxt}</span></span>
              ${ex.mode ? `<span class="pill pill-pending">${esc(ex.mode)}</span>` : ""}
            </div>
            ${cd ? `<div class="hero-countdown" id="ovHeroCountdown" data-cd-prev="${esc(cd)}">${renderCountdownHtml(cd)}</div>` : ""}
            <div class="hero-subject">${esc(ex.code)}${ex.title ? " — " + esc(ex.title) : ""}</div>
            <div class="hero-meta-row">
              <span class="meta-item">${ICONS.calendar}<span class="num">${esc(ex.date)}${ex.time_12h || ex.time ? " • " + esc(ex.time_12h || ex.time) : ""}</span></span>
              ${ex.venue ? `<span class="meta-item">${ICONS.pin}<span>${esc(ex.venue)}</span></span>` : ""}
            </div>
            ${targetsHtml}
            ${npStrip}
          </section>`;
        } else if (clockJS.state === "in_progress" || clockJS.state === "upcoming") {
          const isLive = clockJS.state === "in_progress";
          const s = clockJS.slot;
          const cCode = s.course_code || "";
          const cTitle = (cCode && state?.course_aliases?.[cCode]) || s.alias || s.title || s.course || "Class";
          const cTime = (s.start && s.end) ? `${s.start} - ${s.end}` : (s.time || clockJS.whenLabel);
          const cdTxt = fmtClockDurationLive(clockJS.remainingSec, isLive);
          heroHtml = `<section class="hero-card ${isLive ? "tone-safe" : "tone-info"}" aria-label="${isLive ? "Current scheduled class" : "Next scheduled class"}">
            <div class="hero-top">
              <span class="pill ${isLive ? "pill-safe" : "pill-info"}">${ICONS.clock}<span>${isLive ? "NOW" : ("NEXT · " + esc(clockJS.whenLabel))}</span></span>
              ${s.room ? `<span class="pill pill-pending">${esc(s.room)}</span>` : ""}
            </div>
            <div class="hero-countdown num" id="ovHeroPeriodCd">${esc(cdTxt)}</div>
            <div class="hero-subject">${esc(cTitle)}</div>
            <div class="hero-meta-row">
              <span class="meta-item">${ICONS.calendar}<span>${esc(cTime)}</span></span>
              ${s.faculty_name ? `<span class="meta-item"><span>${esc(s.faculty_name)}</span></span>` : ""}
            </div>
            ${isLive ? `<div class="tl-prog-track" style="margin-top:4px;"><div class="tl-prog-fill" id="ovHeroPeriodProg" style="transform:scaleX(${Math.max(0.08, clockJS.progress).toFixed(3)})"></div></div>` : ""}
          </section>`;
        } else {
          heroHtml = `<section class="hero-card tone-safe" aria-label="Academic standing">
            <div class="hero-top">
              <span class="pill pill-safe">${ICONS.check}<span>NO UPCOMING EXAMS</span></span>
              <span class="pill pill-pending num">${esc(state.ok_count || 0)}/${esc(state.active_count || 0)} Safe</span>
            </div>
            <div class="hero-subject">All clear — ${esc(state.total_safe_skips || 0)} total safe lecture skips across semester</div>
            <div class="hero-meta-row"><span>${esc(clockJS.reason || "No more classes in the last sync")}</span></div>
          </section>`;
        }

        // 2. Attendance Section (Sorted Lowest Margin First + Larger Stepper + Collapsible Exempt)
        const simActive = Object.keys(simOffsets).length > 0;
        const attThresh = state?.thresholds?.attendance ?? 78;
        const greenThresh = state?.thresholds?.green ?? 85;
        const r = 21, circ = 2 * Math.PI * r;
        const sortedCourses = [...(state.courses || [])].sort((a, b) => ((a.safe_skips ?? 0) - (b.safe_skips ?? 0)) || ((a.pct ?? 0) - (b.pct ?? 0)));
        const ovSig = sortedCourses.map(c => {
          const s = calcStats(c);
          return `${c.code}:${s.pct.toFixed(2)}`;
        }).join("|") + "|" + (state.marks_summary?.total_str || "");
        const shouldAnimOv = !isReducedMotion() && (!enteredTabs.overview || ovSig !== prevOverviewSig);
        prevOverviewSig = ovSig;
        enteredTabs.overview = true;

        const courseRows = sortedCourses.length ? sortedCourses.map(c => {
          const st = calcStats(c);
          const isDanger = st.pct < attThresh;
          const isWarn = !isDanger && st.pct < greenThresh;
          const strokeCol = isDanger ? "var(--c-danger)" : (isWarn ? "var(--c-warn)" : "var(--c-safe)");
          const pillCls = isDanger ? "pill-danger" : (isWarn ? "pill-warn" : "pill-safe");
          const pillIco = isDanger || isWarn ? ICONS.warn : ICONS.check;
          const rowCls = isDanger ? "near-danger" : (isWarn ? "near-warn" : "");
          const ratio = Math.max(0, Math.min(1, st.pct / 100));
          const targetOffset = circ * (1 - ratio);
          const startOffset = shouldAnimOv ? circ : targetOffset;
          const lbl = st.off < 0 ? `Miss ${-st.off}` : (st.off > 0 ? `+${st.off} Att` : "What-If");
          return `<div class="course-row ${rowCls}" data-course="${esc(c.code)}">
            <div class="course-left">
              <div class="ring-wrap" role="img" aria-label="${esc(c.alias)} attendance ${st.pct.toFixed(2)} percent">
                <svg viewBox="0 0 50 50">
                  <circle class="ring-track" cx="25" cy="25" r="${r}"/>
                  <circle class="ring-arc" cx="25" cy="25" r="${r}" stroke="${strokeCol}" stroke-dasharray="${circ.toFixed(2)}" stroke-dashoffset="${startOffset.toFixed(2)}" data-target-offset="${targetOffset.toFixed(2)}"/>
                </svg>
                <div class="ring-pct" ${shouldAnimOv ? `data-count-target="${st.pct.toFixed(2)}" data-count-dec="2" data-count-suffix="%" data-final-text="${st.pct.toFixed(2)}%"` : ""}>${shouldAnimOv ? "0.00%" : st.pct.toFixed(2) + "%"}</div>
              </div>
              <div class="c-info">
                <div class="c-name">
                  <span>${esc(c.alias)}</span>
                  <span class="sim-pill-slot">${st.off ? `<span class="pill pill-warn" style="padding:2px 6px;font-size:10px;">SIM</span>` : ""}</span>
                </div>
                <div class="c-meta">${esc(c.code)} • ${st.att}/${st.tot} lectures</div>
              </div>
            </div>
            <div class="sim-col">
              <span class="skips-pill ${pillCls}">${pillIco}<span>${esc(st.skips)}</span></span>
              <div class="stepper" role="group" aria-label="Simulate attendance for ${esc(c.alias)}">
                <button style="color:var(--c-danger-text)" onclick="adj('${esc(c.code)}',-1)" aria-label="Simulate missing 1 class in ${esc(c.alias)}">−</button>
                <span class="step-lbl">${lbl}</span>
                <button style="color:var(--c-safe-text)" onclick="adj('${esc(c.code)}',1)" aria-label="Simulate attending 1 class in ${esc(c.alias)}">+</button>
              </div>
            </div>
          </div>`;
        }).join("") : `<div style="font-size:var(--t-sm);color:var(--c-text-sec);padding:var(--sp-3) 0;">No active attendance courses found in snapshot.</div>`;

        const exemptList = state.exempt_courses || [];
        const exOpen = Boolean(openCollapsibles.exempt);
        const exemptHtml = exemptList.length ? `<details class="exempt-details${exOpen ? " col-open" : ""}" data-col-key="exempt" ${exOpen ? "open" : ""}>
          <summary onclick="return toggleCollapsible(this, event)">
            <span>Exempt subjects (${exemptList.length})</span>
            ${ICONS.chevron}
          </summary>
          <div class="col-panel"><div class="col-inner"><div class="exempt-body">${exemptList.map(e => `${esc(e.alias)} (${esc(e.code)}${e.internal_str && e.internal_str !== "--" ? " • " + esc(e.internal_str) + " int" : " • 0/0"})`).join(" • ")}</div></div></div>
        </details>` : "";

        const attHtml = `<section class="card" aria-label="Attendance buffer">
          <div class="sec-head">
            <span>Attendance • Lowest Margin First</span>
            <div id="attHeadAction" style="display:flex;align-items:center;gap:8px;">
              ${simActive ? `<button class="pill pill-warn" onclick="resetSim()" aria-label="Reset attendance simulation">${ICONS.undo}<span>Reset</span></button>` : `<span class="num">${esc(state.ok_count || 0)}/${esc(state.active_count || 0)} ≥ ${attThresh}%</span>`}
            </div>
          </div>
          <div class="att-list">${courseRows}</div>
          ${exemptHtml}
        </section>`;

        // 3. Desktop Right-Column Cockpit (Marks + Today's Schedule visible together with Next Exam & Attendance)
        const ms = state.marks_summary || {};
        const topMarks = (ms.items || []).slice(0, 5);
        const sideTotalRaw = String(ms.total_str || "--");
        const sideTotalParts = sideTotalRaw.includes("/") ? sideTotalRaw.split("/") : null;
        const sideTotalAttr = (shouldAnimOv && sideTotalParts && !isNaN(parseFloat(sideTotalParts[0])))
          ? `data-count-target="${parseFloat(sideTotalParts[0])}" data-count-dec="${sideTotalParts[0].includes(".") ? 1 : 0}" data-count-suffix="/${esc(sideTotalParts[1])}" data-final-text="${esc(sideTotalRaw)}"`
          : "";
        const sideAvgRaw = `Avg ${esc(ms.avg_pct || 0)}%`;
        const sideAvgAttr = (shouldAnimOv && ms.avg_pct > 0)
          ? `data-count-prefix="Avg " data-count-target="${Number(ms.avg_pct)}" data-count-dec="${String(ms.avg_pct).includes(".") ? 1 : 0}" data-count-suffix="%" data-final-text="${sideAvgRaw}"`
          : "";
        const sideMarksHtml = `<section class="card" aria-label="Internal marks pulse">
          <div class="sec-head">
            <span>Internal Marks Snapshot</span>
            <button class="sec-link" onclick="setTab('marks')">Open Marks →</button>
          </div>
          <div style="display:flex;align-items:baseline;justify-content:space-between;margin-bottom:var(--sp-3);">
            <span class="hero-countdown" style="font-size:20px;" ${sideTotalAttr}>${sideTotalAttr ? esc("0/" + sideTotalParts[1]) : esc(sideTotalRaw)}</span>
            <span class="pill pill-info num" ${sideAvgAttr}>${sideAvgAttr ? "Avg 0%" : sideAvgRaw}</span>
          </div>
          <div style="display:flex;flex-direction:column;gap:8px;">
            ${topMarks.length ? topMarks.map(m => {
              const w = m.pct >= 0 ? Math.min(100, Math.max(0, m.pct)) : 0;
              const barCol = m.pct < 0 ? "var(--c-pending)" : (m.pct >= 85 ? "var(--c-safe)" : (m.pct >= 70 ? "var(--c-warn)" : "var(--c-danger)"));
              return `<div>
                <div style="display:flex;justify-content:space-between;font-size:var(--t-xs);margin-bottom:4px;">
                  <span style="font-weight:600;color:var(--c-text);">${esc(m.alias)}</span>
                  <span class="num" style="color:var(--c-text-sec);">${esc(m.score_str)} (${esc(m.pct_str)})</span>
                </div>
                <div class="mark-bar-bg" style="margin-top:0;"><div class="mark-bar-fill ${shouldAnimOv ? "bar-pre" : ""}" style="width:${w}%;background:${barCol};"></div></div>
              </div>`;
            }).join("") : `<div style="font-size:var(--t-sm);color:var(--c-text-sec);">Pending internal scores.</div>`}
          </div>
        </section>`;

        const todayList = state.schedule?.today_classes || [];
        const sideSchedHtml = `<section class="card" aria-label="Today schedule snapshot">
          <div class="sec-head">
            <span>Today's Schedule</span>
            <button class="sec-link" onclick="setTab('timetable')">Open Timetable →</button>
          </div>
          ${todayList.length ? todayList.slice(0, 4).map(s => `<div class="item-box" style="margin-bottom:6px;">
            <div style="font-weight:700;font-size:var(--t-xs);color:var(--c-info-text);">${esc(s.time || "")}</div>
            <div style="font-weight:600;color:var(--c-text);">${esc(s.course)}${s.room ? ` <span style="color:var(--c-text-sec);font-weight:500;">(${esc(s.room)})</span>` : ""}</div>
          </div>`).join("") : `<div style="font-size:var(--t-sm);color:var(--c-text-sec);">No regular lectures scheduled today.</div>`}
        </section>`;

        el.innerHTML = (bannersHtml ? `<div style="margin-bottom:var(--sp-3);display:flex;flex-direction:column;gap:var(--sp-2);">${bannersHtml}</div>` : "") +
          `<div class="ov-layout">
            <div class="ov-main">${heroHtml}${attHtml}</div>
            <div class="ov-side-only">${sideMarksHtml}${sideSchedHtml}</div>
          </div>`;
      } else if (activeTab === "timetable") {
        const sc = state.schedule || {};
        const todayCls = (sc.today_grouped && sc.today_grouped.length) ? sc.today_grouped : groupFlatClassesJS(sc.today_classes || []);
        const tomCls = (sc.tomorrow_grouped && sc.tomorrow_grouped.length) ? sc.tomorrow_grouped : groupFlatClassesJS(sc.tomorrow_classes || []);
        const allEx = state.exams || [];
        const todayEx = allEx.filter(e => Number(e.days_until) === 0);
        const tomEx = allEx.filter(e => Number(e.days_until) === 1);
        const hols = state.holidays || {};
        const holItems = hols.items || [];
        const shouldAnimTt = !isReducedMotion() && !enteredTimetable;
        enteredTimetable = true;

        const nowMs = Date.now();
        const clockJS = computeScheduleClockJS(state, nowMs);
        lastClockKey = clockJS.key;

        const renderTimelineSlots = (slots, dayKey = "today", prefixKey = "tt") => {
          const isTodayCard = dayKey === "today";
          const fallbackIso = isTodayCard ? sc.today_date_iso : sc.tomorrow_date_iso;
          const fallbackOff = isTodayCard ? 0 : 1;
          return `<div style="display:flex;flex-direction:column;gap:8px;">${slots.map((s, idx) => {
            const demoNowMatch = isTodayCard && typeof s._demoProgress === "number";
            const isNow = demoNowMatch || (clockJS.state === "in_progress" && clockJS.dayKey === dayKey && clockJS.idx === idx);
            const isNext = !isNow && (clockJS.state === "upcoming" && clockJS.dayKey === dayKey && clockJS.idx === idx);
            const rng = istSlotRangeMs(s, fallbackIso, fallbackOff, nowMs);
            const isDone = isTodayCard && !isNow && !isNext && rng && nowMs >= rng.endMs;
            const cdTxt = isNow
              ? (demoNowMatch ? "ends in 32 m" : `ends in ${fmtClockDurationShort(clockJS.remainingSec)}`)
              : (isNext ? `in ${fmtClockDurationShort(clockJS.remainingSec)}` : "");
            const progFrac = demoNowMatch ? s._demoProgress : (isNow ? Math.max(0.08, clockJS.progress) : 0);

            const code = s.course_code || "";
            const dispTitle = (code && state?.course_aliases?.[code]) || s.alias || s.title || s.course || "Lecture";
            const fac = s.faculty_name || (s.faculty ? String(s.faculty).replace(/\\s*\\(\\d+\\)\\s*$/, "") : "");
            const room = s.room || "";
            const grp = s.group || "";
            const extraList = Array.isArray(s.extra) ? s.extra : [];
            const hasTime = Boolean(s.start || s.end || s._timeStr || s.time);
            const startLbl = s.start || (s._timeStr || s.time || "").split(/\\s*[-–]\\s*/)[0] || "";
            const endLbl = s.end || (s._timeStr || s.time || "").split(/\\s*[-–]\\s*/)[1] || "";
            const dKey = `${prefixKey}_grp_${idx}`;
            const hasDetail = Boolean(grp || extraList.length);
            const isOpen = Boolean(openCollapsibles[dKey]);
            return `<div class="${isDone ? "tt-card-done" : ""}" ${(isNow || isNext) ? 'data-tt-active="1"' : ""} style="background:var(--c-elevated);border:1px solid ${isNow ? "rgba(52,211,153,0.45)" : (isNext ? "rgba(56,189,248,0.40)" : "var(--c-border)")};border-radius:var(--r-md);padding:10px 12px;display:flex;gap:10px;align-items:flex-start;">
              ${hasTime ? `<div style="min-width:56px;display:flex;flex-direction:column;font-variant-numeric:tabular-nums;line-height:1.25;padding-top:1px;">
                <span style="font-size:var(--t-xs);font-weight:700;color:${isNow ? "var(--c-safe-text)" : (isDone ? "var(--c-text-muted)" : "var(--c-info-text)")};">${esc(startLbl)}</span>
                ${endLbl ? `<span style="font-size:10.5px;color:var(--c-text-muted);">${esc(endLbl)}</span>` : ""}
              </div>` : ""}
              <div style="flex:1;min-width:0;display:flex;flex-direction:column;gap:4px;">
                <div style="display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap;">
                  <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;min-width:0;">
                    ${code ? `<span class="pill" style="background:var(--c-surface);border:1px solid var(--c-border);color:var(--c-text-sec);font-size:10px;padding:1px 6px;">${esc(code)}</span>` : ""}
                    ${isNow ? `<span class="pill pill-safe" id="ttActiveCd" style="font-size:10px;padding:2px 7px;">NOW · ${esc(cdTxt)}</span>` : (isNext ? `<span class="pill pill-info" id="ttActiveCd" style="font-size:10px;padding:2px 7px;">NEXT · ${esc(cdTxt)}</span>` : (isDone ? `<span class="pill pill-pending" style="font-size:10px;padding:2px 7px;">Done</span>` : ""))}
                  </div>
                </div>
                <div style="font-size:var(--t-sm);font-weight:600;color:var(--c-text);line-height:1.3;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;">${esc(dispTitle)}</div>
                ${(fac || room) ? `<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-size:11.5px;color:var(--c-text-sec);">${fac ? `<span>${esc(fac)}</span>` : ""}${room ? `<span class="pill pill-pending" style="font-size:10px;padding:1px 7px;">${esc(room)}</span>` : ""}</div>` : ""}
                ${isNow ? `<div class="tl-prog-track" style="margin-top:3px;"><div class="tl-prog-fill${shouldAnimTt ? " tl-prog-pre" : ""}" id="ttActiveProg" style="transform:scaleX(${progFrac.toFixed(3)})"></div></div>` : ""}
                ${hasDetail ? `<details class="exempt-details${isOpen ? " col-open" : ""}" data-col-key="${esc(dKey)}" ${isOpen ? "open" : ""} style="border-top:none;margin-top:2px;padding-top:0;">
                  <summary onclick="return toggleCollapsible(this, event)" style="padding:2px 0;font-size:11px;color:var(--c-text-muted);"><span>Details${grp ? " · " + esc(grp) : ""}</span>${ICONS.chevron}</summary>
                  <div class="col-panel"><div class="col-inner" style="font-size:11px;color:var(--c-text-sec);padding-top:3px;">
                    ${grp ? `<div>Group/Sec: <b>${esc(grp)}</b></div>` : ""}
                    ${extraList.map(ex => `<div>${esc(ex)}</div>`).join("")}
                  </div></div>
                </details>` : ""}
              </div>
            </div>`;
          }).join("")}</div>`;
        };

          const displayTodayCls = (todayCls.length === 0 && DEMO_NOW)
            ? [
                { start: "11:00", end: "11:55", course_code: "DEMO101", title: "Object Oriented Programming (Demo)", room: "DEMO", faculty_name: "Demo Preview", _demoProgress: 0.58 },
                { start: "12:00", end: "12:55", course_code: "DEMO102", title: "Next Scheduled Slot (Preview)", room: "DEMO", faculty_name: "Display-only marker check" }
              ]
            : todayCls;

        const renderExamCallout = (exs) => exs.map(ex => `<div class="sub-strip" style="margin-bottom:var(--sp-3);border-color:rgba(251,191,36,0.35);background:var(--c-warn-bg);">
          <div class="sub-strip-left">${ICONS.exam}<span class="sub-strip-text"><b>Exam:</b> ${esc(ex.code)} — ${esc(ex.title)} (${esc(ex.time_12h || ex.time || "")})</span></div>
        </div>`).join("");

        let ttContent = "";
        if (!displayTodayCls.length && !todayEx.length) {
          // Friendly unified off-day card showing the next day with classes (or next scheduled exam) instead of 3 empty cards
          const nextClassDayHtml = tomCls.length
            ? `<div style="width:100%;margin-top:var(--sp-2);padding-top:var(--sp-3);border-top:1px solid var(--c-border);">
                <div class="sec-head tt-sticky-head" style="margin-bottom:var(--sp-2);"><span>Next day with classes</span><span class="pill pill-info">${esc(sc.tomorrow_date || "Tomorrow")}</span></div>
                ${renderTimelineSlots(tomCls, "tomorrow", "tom")}
              </div>`
            : (tomEx.length
              ? `<div style="width:100%;margin-top:var(--sp-2);padding-top:var(--sp-3);border-top:1px solid var(--c-border);">${renderExamCallout(tomEx)}</div>`
              : `<div style="width:100%;margin-top:var(--sp-2);padding-top:var(--sp-3);border-top:1px solid var(--c-border);font-size:var(--t-sm);color:var(--c-text-sec);">
                  ${state.next_exam
                    ? `No regular lectures today or tomorrow. Next academic milestone: <b>${esc(state.next_exam.alias || state.next_exam.code)}</b> exam on <span class="num">${esc(state.next_exam.date)}</span>.`
                    : `No regular lectures scheduled today or tomorrow (${esc(sc.tomorrow_date || "Tomorrow")}).`}
                </div>`);

          ttContent = `<section class="empty-state" aria-label="Off day schedule">
            <div style="display:flex;align-items:center;justify-content:space-between;width:100%;gap:8px;flex-wrap:wrap;">
              <span class="pill pill-safe">${ICONS.check}<span>Off Day • No Classes Today</span></span>
              <span style="font-size:var(--t-xs);color:var(--c-text-muted);">${esc(sc.today_date || "")}</span>
            </div>
            <div style="font-size:var(--t-base);font-weight:600;color:var(--c-text);">Your lecture timetable is clear today.</div>
            ${nextClassDayHtml}
            ${!holItems.length ? `<div style="font-size:var(--t-xs);color:var(--c-text-muted);padding-top:4px;">Campus calendar: no holidays listed for ${esc(hols.month || "this month")}.</div>` : ""}
          </section>`;
        } else {
          const countLabel = (n) => n === 0 ? "No classes" : (n === 1 ? "1 class" : `${n} classes`);
          const todayCard = `<section class="card" aria-label="Today's classes">
            <div class="sec-head tt-sticky-head"><span>Today · ${esc(sc.today_date || "")}${DEMO_NOW && !todayCls.length ? " • Demo" : ""}</span><span class="pill pill-info num">${countLabel(displayTodayCls.length)}</span></div>
            ${todayEx.length ? renderExamCallout(todayEx) : ""}
            ${displayTodayCls.length ? renderTimelineSlots(displayTodayCls, "today", "today") : `<div style="font-size:var(--t-sm);color:var(--c-text-sec);">Exam day — no regular lectures.</div>`}
          </section>`;

          const tomOpen = Boolean(openCollapsibles.tt_tomorrow);
          const firstTomStart = tomCls.length ? (tomCls[0].start || "") : "";
          const tomSumTxt = tomCls.length ? `${countLabel(tomCls.length)}${firstTomStart ? " · first at " + firstTomStart : ""}` : "Exam day";
          const tomCard = (tomCls.length || tomEx.length)
            ? `<section class="card" aria-label="Tomorrow's classes">
                <details class="exempt-details${tomOpen ? " col-open" : ""}" data-col-key="tt_tomorrow" ${tomOpen ? "open" : ""} style="border-top:none;margin-top:0;padding-top:0;">
                  <summary class="tt-sticky-head" onclick="return toggleCollapsible(this, event)" style="padding:4px 0;">
                    <span style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                      <span class="sec-head" style="margin:0;"><span>Tomorrow · ${esc(sc.tomorrow_date || "")}</span></span>
                      <span class="pill pill-pending num">${esc(tomSumTxt)}</span>
                    </span>
                    ${ICONS.chevron}
                  </summary>
                  <div class="col-panel"><div class="col-inner" style="padding-top:var(--sp-3);">
                    ${tomEx.length ? renderExamCallout(tomEx) : ""}
                    ${tomCls.length ? renderTimelineSlots(tomCls, "tomorrow", "tom") : `<div style="font-size:var(--t-sm);color:var(--c-text-sec);">Exam day — no regular lectures.</div>`}
                  </div></div>
                </details>
              </section>`
            : `<section class="empty-state" style="justify-content:center;" aria-label="Tomorrow overview">
                <span class="pill pill-pending">${ICONS.calendar}<span>Tomorrow Clear</span></span>
                <div style="font-size:var(--t-sm);color:var(--c-text-sec);">No classes scheduled for ${esc(sc.tomorrow_date || "tomorrow")}.</div>
              </section>`;

          ttContent = `<div class="tt-grid">${todayCard}${tomCard}</div>`;
        }

        const holCard = holItems.length
          ? `<section class="card" style="margin-top:var(--sp-3);" aria-label="Holidays this month">
              <div class="sec-head"><span>Campus Holidays — ${esc(hols.month || "This Month")}</span><span class="pill pill-safe num">${holItems.length}</span></div>
              <div style="display:flex;flex-direction:column;gap:8px;">${holItems.map(h => `<div class="sub-strip"><span><b>${esc(h.name)}</b></span><span class="pill pill-safe num">${esc(formatHolidayDate(h.date))}</span></div>`).join("")}</div>
            </section>`
          : (todayCls.length || todayEx.length ? `<div style="font-size:var(--t-xs);color:var(--c-text-muted);margin-top:var(--sp-3);padding:0 4px;">Campus calendar: no holidays listed for ${esc(hols.month || "this month")}.</div>` : "");

        el.innerHTML = bannersHtml + `<div class="tt-scroll-outer">
          <div class="tt-scroll-wrap" id="ttScrollWrap">${ttContent}${holCard}</div>
          <button type="button" class="tt-jump-btn" id="ttJumpNowBtn" data-visible="0" onclick="jumpToActiveClass()">Jump to now</button>
        </div>`;
        const ttWrap = document.getElementById("ttScrollWrap");
        if (ttWrap) {
          ttWrap.addEventListener("scroll", updateJumpToNowVisibility, { passive: true });
          requestAnimationFrame(updateJumpToNowVisibility);
        }
      } else if (activeTab === "marks") {
        const ms = state.marks_summary || {};
        const items = ms.items || [];
        const safeN = items.filter(m => m.pct >= 85).length;
        const warnN = items.filter(m => m.pct >= 70 && m.pct < 85).length;
        const dangerN = items.filter(m => m.pct >= 0 && m.pct < 70).length;
        const pendN = items.filter(m => m.pct < 0).length;
        const totalN = Math.max(1, items.length);

        const distBar = items.length ? `<div class="dist-bar" role="img" aria-label="Score distribution: ${safeN} safe, ${warnN} on track, ${dangerN} low, ${pendN} pending">
          ${safeN ? `<div class="dist-seg" style="width:${(safeN / totalN * 100).toFixed(1)}%;background:var(--c-safe);"></div>` : ""}
          ${warnN ? `<div class="dist-seg" style="width:${(warnN / totalN * 100).toFixed(1)}%;background:var(--c-warn);"></div>` : ""}
          ${dangerN ? `<div class="dist-seg" style="width:${(dangerN / totalN * 100).toFixed(1)}%;background:var(--c-danger);"></div>` : ""}
          ${pendN ? `<div class="dist-seg" style="width:${(pendN / totalN * 100).toFixed(1)}%;background:var(--c-pending);"></div>` : ""}
        </div>
        <div class="dist-legend">
          ${safeN ? `<span class="legend-item"><span class="legend-swatch" style="background:var(--c-safe);"></span><span>${safeN} ≥85%</span></span>` : ""}
          ${warnN ? `<span class="legend-item"><span class="legend-swatch" style="background:var(--c-warn);"></span><span>${warnN} 70–84%</span></span>` : ""}
          ${dangerN ? `<span class="legend-item"><span class="legend-swatch" style="background:var(--c-danger);"></span><span>${dangerN} &lt;70%</span></span>` : ""}
          ${pendN ? `<span class="legend-item"><span class="legend-swatch" style="background:var(--c-pending);"></span><span>${pendN} Pending</span></span>` : ""}
        </div>` : "";

        const marksSig = `${ms.total_str || ""}|${ms.avg_pct || 0}|` + items.map(m => `${m.code}:${m.pct}`).join("|");
        const shouldAnimMarks = !isReducedMotion() && (!enteredTabs.marks || marksSig !== prevMarksSig);
        prevMarksSig = marksSig;
        enteredTabs.marks = true;

        const mTotalRaw = String(ms.total_str || "--");
        const mTotalParts = mTotalRaw.includes("/") ? mTotalRaw.split("/") : null;
        const mTotalAttr = (shouldAnimMarks && mTotalParts && !isNaN(parseFloat(mTotalParts[0])))
          ? `data-count-target="${parseFloat(mTotalParts[0])}" data-count-dec="${mTotalParts[0].includes(".") ? 1 : 0}" data-count-suffix="/${esc(mTotalParts[1])}" data-final-text="${esc(mTotalRaw)}"`
          : "";
        const mAvgRaw = `Average ${esc(ms.avg_pct || 0)}%`;
        const mAvgAttr = (shouldAnimMarks && ms.avg_pct > 0)
          ? `data-count-prefix="Average " data-count-target="${Number(ms.avg_pct)}" data-count-dec="${String(ms.avg_pct).includes(".") ? 1 : 0}" data-count-suffix="%" data-final-text="${mAvgRaw}"`
          : "";

        const headerCard = `<section class="card" style="margin-bottom:var(--sp-3);" aria-label="Internal marks summary">
          <div class="sec-head"><span>Internal Assessment Summary</span><span class="pill pill-info num">${items.length} subjects</span></div>
          <div style="display:flex;align-items:baseline;justify-content:space-between;gap:12px;flex-wrap:wrap;">
            <span class="hero-countdown" ${mTotalAttr}>${mTotalAttr ? esc("0/" + mTotalParts[1]) : esc(mTotalRaw)}</span>
            <span class="pill pill-safe num" ${mAvgAttr}>${mAvgAttr ? "Average 0%" : mAvgRaw}</span>
          </div>
          ${distBar}
        </section>`;

        const cards = items.length ? `<div class="marks-grid">${items.map(m => {
          const isPend = m.pct < 0;
          if (isPend) {
            return `<article class="mark-card pending">
              <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;">
                <div style="min-width:0;">
                  <div style="font-weight:700;font-size:var(--t-base);color:var(--c-text);line-height:1.3;">${esc(m.alias)}</div>
                  <div style="font-size:var(--t-xs);color:var(--c-text-muted);margin-top:2px;">${esc(m.code)}${m.name && m.name !== m.alias ? " • " + esc(m.name) : ""}</div>
                </div>
                <span class="pill pill-pending">${ICONS.clock}<span>Pending</span></span>
              </div>
              <div style="font-size:var(--t-xs);color:var(--c-text-muted);">Awaiting internal assessment scores from portal.</div>
            </article>`;
          }
          const pctW = Math.min(100, Math.max(0, m.pct));
          const isSafe = m.pct >= 85;
          const isWarn = m.pct >= 70 && m.pct < 85;
          const pillCls = isSafe ? "pill-safe" : (isWarn ? "pill-warn" : "pill-danger");
          const barCol = isSafe ? "var(--c-safe)" : (isWarn ? "var(--c-warn)" : "var(--c-danger)");
          const chips = parseTargetChips(m.targets_str);
          return `<article class="mark-card">
            <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;">
              <div style="min-width:0;">
                <div style="font-weight:700;font-size:var(--t-base);color:var(--c-text);line-height:1.3;">${esc(m.alias)}</div>
                <div style="font-size:var(--t-xs);color:var(--c-text-sec);margin-top:2px;">${esc(m.code)}${m.name && m.name !== m.alias ? " • " + esc(m.name) : ""}</div>
              </div>
              <div style="display:flex;flex-direction:column;align-items:flex-end;gap:4px;flex-shrink:0;">
                <span class="pill ${pillCls} num">${esc(m.pct_str)}</span>
                <span class="num" style="font-size:var(--t-xs);font-weight:700;color:var(--c-text-sec);">${esc(m.score_str)}</span>
              </div>
            </div>
            <div class="mark-bar-bg" style="margin-top:2px;"><div class="mark-bar-fill ${shouldAnimMarks ? "bar-pre" : ""}" style="width:${pctW}%;background:${barCol}"></div></div>
            ${chips.length ? `<div class="chips-row" style="margin-top:4px;">${chips.map(ch =>
              `<span class="target-chip ${ch.isSecured ? "secured" : (ch.isNearest ? "nearest" : "")}">${ch.isSecured ? ICONS.check : ""}<span>${esc(ch.grade)}</span><span>${ch.isSecured ? "Secured" : esc(ch.text)}</span></span>`
            ).join("")}</div>` : ""}
          </article>`;
        }).join("")}</div>` : `<section class="empty-state"><span class="pill pill-pending">${ICONS.chart}<span>No Marks Yet</span></span><div style="font-size:var(--t-sm);color:var(--c-text-sec);">Internal assessment records will appear here once published.</div></section>`;

        el.innerHTML = bannersHtml + headerCard + cards;
      } else if (activeTab === "exams") {
        const allEx = state.exams || [];
        const upcoming = allEx.filter(e => Number(e.days_until ?? 0) >= 0).sort((a, b) => Number(a.days_until ?? 0) - Number(b.days_until ?? 0));

        const upHtml = upcoming.length ? `<div class="sec-head" style="margin-bottom:var(--sp-2);"><span>Upcoming Examinations</span><span class="pill pill-info num">${upcoming.length} scheduled</span></div>
          <div class="ex-grid">${upcoming.map((e, i) => {
            const d = Number(e.days_until ?? 0);
            const cardCls = d <= 1 ? "urgent" : (d <= 7 ? "soon" : "");
            const pillCls = d <= 1 ? "pill-danger" : (d <= 7 ? "pill-warn" : "pill-info");
            const badgeTxt = d === 0 ? "TODAY" : (d === 1 ? "TOMORROW" : `IN ${d} DAYS`);
            const liveCd = i === 0 ? countdownTo(e.date, e.time) : "";
            const tgt = parseTargetsForExam(e.code);
            return `<article class="ex-card ${cardCls}">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
                <span class="pill ${pillCls}">${d <= 1 ? ICONS.warn : ICONS.exam}<span>${badgeTxt}</span></span>
                ${liveCd ? `<span class="pill pill-info num">${ICONS.clock}<span id="examsNextCd" data-cd-prev="${esc(liveCd)}">${renderCountdownHtml(liveCd)}</span></span>` : (e.mode ? `<span class="pill pill-pending">${esc(e.mode)}</span>` : "")}
              </div>
              <div class="hero-subject" style="font-size:var(--t-base);">${esc(e.code)} — ${esc(e.title || e.alias)}</div>
              <div class="hero-meta-row">
                <span class="meta-item">${ICONS.calendar}<span class="num">${esc(e.date)}${e.time_12h || e.time ? " • " + esc(e.time_12h || e.time) : ""}</span></span>
                ${e.venue ? `<span class="meta-item">${ICONS.pin}<span>${esc(e.venue)}</span></span>` : ""}
              </div>
              ${tgt ? `<div class="chips-row" style="padding-top:6px;border-top:1px solid var(--c-border);">${tgt.chips.map(ch =>
                `<span class="target-chip ${ch.isSecured ? "secured" : (ch.isNearest ? "nearest" : "")}">${ch.isSecured ? ICONS.check : ""}<span>${esc(ch.grade)}</span><span>${ch.isSecured ? "Secured" : esc(ch.text)}</span></span>`
              ).join("")}</div>` : ""}
            </article>`;
          }).join("")}</div>` : `<section class="empty-state"><span class="pill pill-safe">${ICONS.check}<span>All Upcoming Exams Done</span></span><div style="font-size:var(--t-sm);color:var(--c-text-sec);">No upcoming exams on the current datesheet.</div></section>`;

        el.innerHTML = bannersHtml + (allEx.length ? upHtml : `<section class="empty-state"><span class="pill pill-pending">${ICONS.exam}<span>No Exams Published</span></span><div style="font-size:var(--t-sm);color:var(--c-text-sec);">Examination datesheet has not been published yet.</div></section>`);
      } else {
        const f = state.fees || {};
        const fAlerts = f.alerts || [];
        const hasDue = Boolean(f.has_alert || fAlerts.length);
        const cleanStat = cleanLabel(f.status || "No Fee Due");

        let feeCardHtml = "";
        if (hasDue) {
          feeCardHtml = `<section class="card" style="border-color:rgba(248,113,113,0.42);" aria-label="Fee balance due">
            <div class="sec-head"><span>Fees &amp; Registration</span><span class="pill pill-danger">${ICONS.warn}<span>${esc(cleanStat)}</span></span></div>
            <div style="display:flex;flex-direction:column;gap:8px;">
              <div class="sub-strip"><span style="color:var(--c-text-sec);">Outstanding Balance</span><b class="num" style="color:var(--c-danger-text);">${esc(f.balance || "Check Portal")}</b></div>
              <div class="sub-strip"><span style="color:var(--c-text-sec);">Registration Status</span><b>${esc(f.registration || "Pending check")}</b></div>
              <div class="sub-strip"><span style="color:var(--c-text-sec);">Action Required</span><span>Review Fee Bill on Amizone</span></div>
            </div>
            <a class="action-btn primary" href="https://s.amizone.net/" target="_blank" rel="noopener noreferrer" style="width:100%;margin-top:var(--sp-3);">
              <span>Open Amizone Fee Portal</span>${ICONS.external}
            </a>
          </section>`;
        } else {
          feeCardHtml = `<section class="card" aria-label="Fees clear status">
            <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;">
              <div style="display:flex;align-items:center;gap:12px;min-width:0;">
                <span class="pill pill-safe" style="padding:8px;">${ICONS.check}</span>
                <div style="min-width:0;">
                  <div style="font-size:var(--t-base);font-weight:700;color:var(--c-text);">${esc(cleanStat || "No Fee Due")}</div>
                  <div style="font-size:var(--t-xs);color:var(--c-text-sec);">${esc(f.balance || "₹0.00")} • ${esc(cleanLabel(f.registration || "Registration Active"))}</div>
                </div>
              </div>
              <span class="pill pill-safe">${ICONS.check}<span>Cleared</span></span>
            </div>
            <details class="exempt-details${openCollapsibles.fee_details ? " col-open" : ""}" data-col-key="fee_details" ${openCollapsibles.fee_details ? "open" : ""}>
              <summary onclick="return toggleCollapsible(this, event)"><span>Registration &amp; audit verification details</span>${ICONS.chevron}</summary>
              <div class="col-panel"><div class="col-inner"><div style="display:flex;flex-direction:column;gap:6px;margin-top:var(--sp-2);">
                <div class="sub-strip"><span style="color:var(--c-text-sec);">Outstanding Balance</span><b class="num">${esc(f.balance || "₹0.00 (All Dues Cleared)")}</b></div>
                <div class="sub-strip"><span style="color:var(--c-text-sec);">Registration</span><b>${esc(f.registration || "Active")}</b></div>
                <div class="sub-strip"><span style="color:var(--c-text-sec);">Verification</span><span>Verified on last portal audit</span></div>
              </div></div></div>
            </details>
          </section>`;
        }

        const rcHtml = hasTypedEvents
          ? (typedPrimary.length > 0
              ? `<section class="card" style="margin-top:var(--sp-3);" aria-label="Recent portal alerts">
                  <div class="sec-head"><span>Recent Portal Activity</span><span class="num">${esc(changesSummary)}</span></div>
                  ${renderChangeEventsHtml(typedEvents, "fees_ev")}
                </section>`
              : "")
          : ((rc.has_changes && rc.items?.length)
              ? `<section class="card" style="margin-top:var(--sp-3);" aria-label="Recent portal alerts">
                  <div class="sec-head"><span>Recent Portal Activity</span><span class="num">${esc(rc.freshness || "")}</span></div>
                  ${renderGroupedAlertsHtml(rc.items || [], rc.timestamp, "fees_alerts")}
                </section>`
              : "");

        el.innerHTML = bannersHtml + feeCardHtml + rcHtml;
      }

      const doCrossfade = !isReducedMotion() && pendingTabAnim;
      const doStagger = !isReducedMotion() && (pendingTabAnim || !initialStaggerDone);
      const dir = pendingTabDir;
      pendingTabAnim = false;
      initialStaggerDone = true;

      if (doCrossfade) {
        el.classList.remove("tab-pre-fwd", "tab-pre-back");
        el.classList.add(dir >= 0 ? "tab-pre-fwd" : "tab-pre-back");
      }

      let staggerEls = [];
      if (doStagger) {
        const selector = ".hero-card, .course-row, .ov-layout > .ov-side-only > .card, .marks-grid > .mark-card, .ex-grid > .ex-card, .tt-grid > section, .empty-state, details.card, section[aria-label='Internal marks summary'], section[aria-label='Holidays this month'], section[aria-label='Fees clear status'], section[aria-label='Fee balance due'], section[aria-label='Recent portal alerts']";
        staggerEls = Array.from(el.querySelectorAll(selector));
        staggerEls.forEach((card, i) => {
          card.style.setProperty("--stagger-i", String(Math.min(i, 8)));
          card.classList.add("stagger-card", "stagger-pre");
        });
      }

      if (doCrossfade || doStagger) {
        requestAnimationFrame(() => {
          requestAnimationFrame(() => {
            el.classList.remove("tab-pre-fwd", "tab-pre-back");
            staggerEls.forEach(card => card.classList.remove("stagger-pre"));
          });
        });
      }

      runStep1Motion();
    }

    function runStep1Motion() {
      if (countAnimRaf) { cancelAnimationFrame(countAnimRaf); countAnimRaf = null; }
      const rings = Array.from(document.querySelectorAll(".ring-arc[data-target-offset]"));
      const bars = Array.from(document.querySelectorAll(".mark-bar-fill.bar-pre"));
      const tlBars = Array.from(document.querySelectorAll(".tl-prog-fill.tl-prog-pre"));
      const nums = Array.from(document.querySelectorAll("[data-count-target]"));

      if (isReducedMotion()) {
        rings.forEach(r => { r.style.strokeDashoffset = r.dataset.targetOffset; r.removeAttribute("data-target-offset"); });
        bars.forEach(b => b.classList.remove("bar-pre"));
        tlBars.forEach(b => b.classList.remove("tl-prog-pre"));
        nums.forEach(n => { n.textContent = n.dataset.finalText || n.textContent; n.removeAttribute("data-count-target"); });
        return;
      }

      if (rings.length || bars.length || tlBars.length) {
        requestAnimationFrame(() => {
          requestAnimationFrame(() => {
            rings.forEach(r => {
              r.style.strokeDashoffset = r.dataset.targetOffset;
              r.removeAttribute("data-target-offset");
            });
            bars.forEach(b => b.classList.remove("bar-pre"));
            tlBars.forEach(b => b.classList.remove("tl-prog-pre"));
          });
        });
      }

      if (!nums.length) return;
      const items = nums.map(node => ({
        node,
        prefix: node.dataset.countPrefix || "",
        suffix: node.dataset.countSuffix || "",
        dec: Number(node.dataset.countDec || 0),
        target: Number(node.dataset.countTarget || 0),
        finalText: node.dataset.finalText || ""
      }));
      const start = performance.now();
      const dur = 720;
      const step = (now) => {
        const p = Math.min(1, (now - start) / dur);
        const eased = 1 - Math.pow(1 - p, 3);
        for (const it of items) {
          if (p >= 1) {
            it.node.textContent = it.finalText;
            it.node.removeAttribute("data-count-target");
          } else {
            const val = (it.target * eased).toFixed(it.dec);
            it.node.textContent = it.prefix + val + it.suffix;
          }
        }
        if (p < 1) {
          countAnimRaf = requestAnimationFrame(step);
        } else {
          countAnimRaf = null;
        }
      };
      countAnimRaf = requestAnimationFrame(step);
    }

    function renderCountdownHtml(text) {
      return Array.from(String(text || "")).map(ch => {
        const isDigit = ch >= "0" && ch <= "9";
        return `<span class="cd-ch${isDigit ? " cd-digit" : ""}">${esc(ch)}</span>`;
      }).join("");
    }

    function updateCountdownNode(node, nextText, animateDiffs) {
      if (!node || !nextText) return;
      const oldText = node.dataset.cdPrev ?? node.textContent ?? "";
      if (oldText === nextText && node.children.length === nextText.length) {
        node.dataset.cdPrev = nextText;
        return;
      }
      const nextChars = Array.from(nextText);
      const oldChars = Array.from(oldText);
      const allowAnim = animateDiffs && !isReducedMotion() && oldText.length > 0;
      const offsetDelta = oldChars.length - nextChars.length;
      if (node.children.length === nextChars.length) {
        const children = Array.from(node.children);
        for (let i = 0; i < nextChars.length; i++) {
          const ch = nextChars[i];
          const span = children[i];
          const prevCh = oldChars[i + offsetDelta];
          const isDigit = ch >= "0" && ch <= "9";
          const changed = allowAnim && prevCh !== ch && (isDigit || prevCh === undefined || (prevCh >= "0" && prevCh <= "9"));
          if (span.textContent !== ch) span.textContent = ch;
          span.className = "cd-ch" + (isDigit ? " cd-digit" : "");
          if (changed) {
            void span.offsetWidth;
            span.classList.add("cd-tick");
          }
        }
      } else {
        node.innerHTML = nextChars.map((ch, i) => {
          const prevCh = oldChars[i + offsetDelta];
          const isDigit = ch >= "0" && ch <= "9";
          const changed = allowAnim && isDigit && prevCh !== ch;
          return `<span class="cd-ch${isDigit ? " cd-digit" : ""}${changed ? " cd-tick" : ""}">${esc(ch)}</span>`;
        }).join("");
      }
      node.dataset.cdPrev = nextText;
    }

    function updateJumpToNowVisibility() {
      const wrap = document.getElementById("ttScrollWrap");
      const btn = document.getElementById("ttJumpNowBtn");
      const activeEl = wrap ? wrap.querySelector('[data-tt-active="1"]') : null;
      if (!wrap || !btn || !activeEl) {
        if (btn) btn.setAttribute("data-visible", "0");
        return;
      }
      const wRect = wrap.getBoundingClientRect();
      const aRect = activeEl.getBoundingClientRect();
      const offscreen = (aRect.bottom < wRect.top + 8) || (aRect.top > wRect.bottom - 8);
      btn.setAttribute("data-visible", offscreen ? "1" : "0");
    }

    function jumpToActiveClass() {
      const wrap = document.getElementById("ttScrollWrap");
      const activeEl = wrap ? wrap.querySelector('[data-tt-active="1"]') : null;
      if (!activeEl) return;
      activeEl.scrollIntoView({ behavior: isReducedMotion() ? "auto" : "smooth", block: "center" });
    }

    function tickCountdowns() {
      if (!state || document.visibilityState !== "visible") return;
      const nowMs = Date.now();
      const clockJS = computeScheduleClockJS(state, nowMs);

      if (activeTab === "overview") {
        if (clockJS.key !== lastClockKey) {
          render();
          return;
        }
        if (state.next_exam) {
          const node = document.getElementById("ovHeroCountdown");
          if (node) updateCountdownNode(node, countdownTo(state.next_exam.date, state.next_exam.time), true);
          const subCd = document.getElementById("ovSubPeriodCd");
          if (subCd && (clockJS.state === "in_progress" || clockJS.state === "upcoming")) {
            subCd.textContent = fmtClockDurationShort(clockJS.remainingSec) + (clockJS.state === "in_progress" ? " left" : "");
          }
        } else if (clockJS.state === "in_progress" || clockJS.state === "upcoming") {
          const cdNode = document.getElementById("ovHeroPeriodCd");
          if (cdNode) cdNode.textContent = fmtClockDurationLive(clockJS.remainingSec, clockJS.state === "in_progress");
          const progNode = document.getElementById("ovHeroPeriodProg");
          if (progNode && clockJS.state === "in_progress") {
            progNode.style.transform = `scaleX(${Math.max(0.08, clockJS.progress).toFixed(3)})`;
          }
        }
      } else if (activeTab === "timetable") {
        if (clockJS.key !== lastClockKey) {
          const wrap = document.getElementById("ttScrollWrap");
          const prevScroll = wrap ? wrap.scrollTop : 0;
          render();
          const newWrap = document.getElementById("ttScrollWrap");
          if (newWrap && prevScroll > 0) newWrap.scrollTop = prevScroll;
          return;
        }
        const ttCd = document.getElementById("ttActiveCd");
        if (ttCd && (clockJS.state === "in_progress" || clockJS.state === "upcoming")) {
          const isLive = clockJS.state === "in_progress";
          ttCd.textContent = isLive
            ? `NOW · ends in ${fmtClockDurationShort(clockJS.remainingSec)}`
            : `NEXT · in ${fmtClockDurationShort(clockJS.remainingSec)}`;
        }
        const ttProg = document.getElementById("ttActiveProg");
        if (ttProg && clockJS.state === "in_progress") {
          ttProg.style.transform = `scaleX(${Math.max(0.08, clockJS.progress).toFixed(3)})`;
        }
      } else if (activeTab === "exams") {
        const upcoming = (state.exams || []).filter(e => Number(e.days_until ?? 0) >= 0).sort((a, b) => Number(a.days_until ?? 0) - Number(b.days_until ?? 0));
        if (upcoming.length) {
          const node = document.getElementById("examsNextCd");
          if (node) updateCountdownNode(node, countdownTo(upcoming[0].date, upcoming[0].time), true);
        }
      }
    }

    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible") {
        tickCountdowns();
        if (Date.now() - lastFetchMs > 30000) {
          refreshData(false);
        }
      }
    });

    function maybeRunDemoSync() {
      if (!DEMO_SYNC || demoSyncStarted) return;
      demoSyncStarted = true;
      if (DEMO_SYNC === "loading") {
        syncPhase = "loading";
        syncMode = "quick";
        lastSyncMode = "quick";
        isScanning = true;
        updateSyncUI();
        return;
      }
      if (DEMO_SYNC === "error") {
        applySyncError("quick", "Simulated sync error — Mac unreachable or portal timeout.");
        return;
      }
      if (DEMO_SYNC === "success") {
        syncPhase = "loading";
        syncMode = "quick";
        lastSyncMode = "quick";
        isScanning = true;
        updateSyncUI();
        syncResetTimer = setTimeout(() => applySyncSuccess("quick"), isReducedMotion() ? 60 : 320);
      }
    }

    async function refreshData(manual = false) {
      if (DEMO_SYNC === "loading") return;
      if (manual) setToast("Refreshing...");
      try {
        const r = await fetch("/api/widget" + qs);
        if (!r.ok) throw new Error("Server returned HTTP " + r.status);
        state = await r.json();
        lastFetchMs = Date.now();
        fetchError = null;
        isLoadingInitial = false;
        localStorage.setItem("amizone_widget_cache", JSON.stringify(state));
        if (manual) { setToast("Updated"); setTimeout(() => setToast(""), 2000); }
        render();
        maybeRunDemoSync();
      } catch (e) {
        isLoadingInitial = false;
        fetchError = e?.message || "Network connection failed";
        if (manual) setToast("");
        render();
      }
    }

    if (DEMO_SYNC === "loading") {
      state = null;
      isLoadingInitial = true;
      render();
      maybeRunDemoSync();
    } else {
      const cached = localStorage.getItem("amizone_widget_cache");
      if (cached) { try { state = JSON.parse(cached); isLoadingInitial = false; render(); } catch {} }
      render();
      refreshData(false);
    }
    positionTabPill(true);
    window.addEventListener("resize", () => positionTabPill(true));
    setInterval(tickCountdowns, 1000);
    setInterval(() => refreshData(false), 60000);
  </script>
</body>
</html>"""


@app.get("/widget", response_class=HTMLResponse)
async def get_android_pwa_widget(
    secret: Optional[str] = None,
    x_sync_secret: Optional[str] = Header(None),
):
    """Installable dark-mode Android PWA mirroring the Mac Menu Bar circular rings & tabs."""
    provided = _verify_widget_secret(secret, x_sync_secret)
    manifest_url = f"/widget/manifest.webmanifest?secret={urllib.parse.quote(provided)}" if provided else "/widget/manifest.webmanifest"
    rendered = (
        _ANDROID_PWA_HTML
        .replace("__MANIFEST_URL__", manifest_url)
        .replace("__WIDGET_SECRET__", json.dumps(provided))
    )
    return HTMLResponse(
        content=rendered,
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
    )


@app.post("/api/mac/scan-result")
async def mac_scan_result(request: Request, x_sync_secret: Optional[str] = Header(None)):
    """Receives execution outcome from local Mac agent after crawl completion."""
    if SYNC_SECRET and x_sync_secret != SYNC_SECRET:
        raise HTTPException(status_code=403, detail="Invalid sync secret")

    try:
        payload = await request.json()
    except Exception:
        payload = {}

    status = payload.get("status", "success")
    elapsed = float(payload.get("elapsed", 0.0))
    error_msg = payload.get("error_msg")
    deltas = payload.get("deltas", [])
    mode = payload.get("mode") or MAC_STATE.get("scan_mode", "full")

    MAC_STATE["last_scan_result"] = {
        "status": status,
        "elapsed": elapsed,
        "time": time.time(),
        "deltas": deltas,
        "mode": mode,
    }
    MAC_STATE["scan_status"] = "idle"

    origin = MAC_STATE.get("scan_requested_by")
    MAC_STATE["scan_requested_by"] = None

    if origin == "telegram" and TELEGRAM_BOT_TOKEN:
        if status == "success":
            delta_summary = f"• {len(deltas)} changes recorded" if deltas else "• 0 changes (All attendance verified)"
            if mode == "quick":
                text = (
                    f"⚡ <b>QUICK SCAN COMPLETED ({elapsed:.1f}s)</b>\n\n"
                    f"🟢 <b>Home Dashboard Scanned!</b>\n"
                    f"Fresh attendance counters & timetable synced to cloud memory."
                )
            else:
                text = (
                    f"✅ <b>FULL AUDIT COMPLETED ({elapsed:.1f}s)</b>\n\n"
                    f"{delta_summary}\n"
                    f"All 10 priority portal tabs deep-scanned & synced to cloud memory."
                )
            buttons = {
                "inline_keyboard": [
                    [{"text": "📊 View Status", "callback_data": "cmd_status"}, {"text": "📝 View Exams", "callback_data": "cmd_exam"}]
                ]
            }
            send_telegram(text, reply_markup=buttons)
        else:
            clean_err = html.escape(str(error_msg or "Unknown crawl error")[:200])
            send_telegram(f"⚠️ <b>Scan Failed ({elapsed:.1f}s)</b>:\n<code>{clean_err}</code>")

    discord_followup = MAC_STATE.get("discord_followup")
    MAC_STATE["discord_followup"] = None

    if status != "success" and origin not in ("telegram", "discord") and TELEGRAM_BOT_TOKEN:
        clean_err = html.escape(str(error_msg or "Unknown crawl error")[:200])
        send_telegram(f"🚨 <b>WATCHDOG: Crawl Failed ({elapsed:.1f}s)</b>\n<code>{clean_err}</code>")

    if origin == "discord" and discord_followup:
        app_id = discord_followup.get("app_id")
        token = discord_followup.get("token")
        if app_id and token:
            followup_url = f"https://discord.com/api/v10/webhooks/{app_id}/{token}"
            if status == "success":
                data = load_snapshot()
                courses = data.get("courses", [])
                att_thresh, _ = _get_thresholds(data)
                courses_good = [c for c in courses if (c.get("percentage") or 0.0) >= att_thresh]
                delta_summary = f"• {len(deltas)} changes recorded" if deltas else "• 0 changes (All attendance verified)"
                if mode == "quick":
                    title = f"⚡ Quick Home Scan Completed ({elapsed:.1f}s)"
                    desc = (
                        f"🟢 **Amizone Home Dashboard Scanned!**\n\n"
                        f"📊 **Attendance Standing:** {len(courses_good)}/{len(courses)} courses ≥ {att_thresh:g}%\n"
                        f"Schedule & attendance counters refreshed from live portal."
                    )
                else:
                    title = f"✅ Full Portal Audit Completed ({elapsed:.1f}s)"
                    desc = (
                        f"{delta_summary}\n\n"
                        f"📊 **Attendance Standing:** {len(courses_good)}/{len(courses)} courses ≥ {att_thresh:g}%\n"
                        f"All 10 priority portal tabs audited & verified."
                    )
                followup_embed = {
                    "title": title,
                    "description": desc,
                    "color": 0x22C55E,
                    "footer": {"text": f"AmizoneAuditor Cloud Bridge • Synced {get_cache_freshness(data.get('timestamp'))}"},
                }
                followup_payload: Dict[str, Any] = {
                    "embeds": [followup_embed],
                    "components": _discord_nav_components("sync"),
                }
            else:
                clean_err = str(error_msg or "Unknown crawl error")[:200]
                followup_embed = {
                    "title": f"⚠️ Scan Failed ({elapsed:.1f}s)",
                    "description": f"```{clean_err}```",
                    "color": 0xEF4444,
                    "footer": {"text": "AmizoneAuditor Cloud Bridge"},
                }
                followup_payload = {
                    "embeds": [followup_embed],
                    "components": _discord_nav_components("health"),
                }

            try:
                f_req = urllib.request.Request(
                    followup_url,
                    data=json.dumps(followup_payload).encode("utf-8"),
                    headers={
                        "Content-Type": "application/json",
                        "User-Agent": "AmizoneCloudBot/3.0",
                    },
                    method="POST",
                )
                with urllib.request.urlopen(f_req, timeout=10) as f_resp:
                    logger.info(f"Dispatched Discord follow-up: {f_resp.status}")
            except Exception as e:
                logger.error(f"Failed to post Discord follow-up: {e}")

    return {"ok": True}


@app.post("/telegram")
async def telegram_webhook(request: Request):
    """Processes incoming Telegram messages and inline callbacks."""
    try:
        update = await request.json()
    except Exception:
        return {"ok": True}

    callback_query = update.get("callback_query")
    if callback_query:
        cb_id = str(callback_query.get("id"))
        cb_data = str(callback_query.get("data", ""))
        from_user = callback_query.get("from", {})
        sender_id = str(from_user.get("id", ""))

        if TELEGRAM_CHAT_ID and sender_id != TELEGRAM_CHAT_ID:
            logger.warning(f"Unauthorized callback from user: {sender_id}")
            return {"ok": True}

        answer_callback(cb_id)
        cb_msg = callback_query.get("message", {})
        cb_msg_id = cb_msg.get("message_id")

        if cb_data == "cmd_sync":
            handle_sync(cb_msg_id)
        elif cb_data == "refresh_sync" and cb_msg_id:
            handle_sync(edit_msg_id=cb_msg_id)
        elif cb_data == "cmd_health":
            handle_health(cb_msg_id)
        elif cb_data == "refresh_health" and cb_msg_id:
            handle_health(edit_msg_id=cb_msg_id)
        elif cb_data == "cmd_status":
            handle_status(cb_msg_id)
        elif cb_data == "refresh_status" and cb_msg_id:
            handle_status(edit_msg_id=cb_msg_id)
        elif cb_data == "cmd_schedule":
            handle_schedule(cb_msg_id)
        elif cb_data == "refresh_schedule" and cb_msg_id:
            handle_schedule(edit_msg_id=cb_msg_id)
        elif cb_data == "cmd_exam":
            handle_exam(cb_msg_id)
        elif cb_data == "refresh_exam" and cb_msg_id:
            handle_exam(edit_msg_id=cb_msg_id)
        elif cb_data == "cmd_targets":
            handle_targets(cb_msg_id)
        elif cb_data == "cmd_fees":
            handle_fees(cb_msg_id)
        elif cb_data == "cmd_help":
            handle_help(cb_msg_id)
        elif cb_data == "cmd_predict":
            handle_predict([], msg_id=cb_msg_id)
        elif cb_data.startswith("pred:") and cb_msg_id:
            parts = cb_data.split(":", 2)
            if len(parts) == 3:
                handle_predict([parts[1], parts[2]], edit_msg_id=cb_msg_id)
        elif cb_data in ("cmd_quick", "cmd_home"):
            handle_quick(cb_msg_id)
        elif cb_data in ("cmd_now", "cmd_full"):
            handle_now(cb_msg_id)
        return {"ok": True}

    message = update.get("message")
    if not message:
        return {"ok": True}

    sender_id = str(message.get("chat", {}).get("id", ""))
    if TELEGRAM_CHAT_ID and sender_id != TELEGRAM_CHAT_ID:
        logger.warning(f"Unauthorized message from chat: {sender_id}")
        return {"ok": True}

    text = (message.get("text") or "").strip()
    msg_id = message.get("message_id")
    if not text:
        return {"ok": True}

    parts = text.split()
    raw_cmd = parts[0].lower().lstrip("/").split("@")[0]
    args = parts[1:]

    if raw_cmd in ("sync", "start"):
        handle_sync(msg_id)
    elif raw_cmd in ("health", "watchdog", "checkup", "ping"):
        handle_health(msg_id)
    elif raw_cmd in ("help", "commands", "menu"):
        handle_help(msg_id)
    elif raw_cmd in ("status", "courses"):
        handle_status(msg_id)
    elif raw_cmd in ("predict", "sim", "skip"):
        handle_predict(args, msg_id=msg_id)
    elif raw_cmd in ("schedule", "timetable", "today", "tomorrow", "classes"):
        handle_schedule(msg_id)
    elif raw_cmd in ("exam", "exams", "datesheet", "venue", "seating"):
        handle_exam(msg_id)
    elif raw_cmd in ("targets", "target", "marks", "grade", "grades"):
        handle_targets(msg_id)
    elif raw_cmd in ("fees", "fee", "dues", "bill"):
        handle_fees(msg_id)
    elif raw_cmd in ("quick", "home", "fast"):
        handle_quick(msg_id)
    elif raw_cmd in ("now", "crawl", "full"):
        handle_now(msg_id)
    elif text.startswith("/"):
        send_telegram(
            "❓ Unknown command. Tap below to view available commands or check status.",
            reply_to_message_id=msg_id,
            reply_markup={"inline_keyboard": [[{"text": "📖 Help", "callback_data": "cmd_help"}, {"text": "📊 Status", "callback_data": "cmd_status"}]]},
        )
    else:
        handle_predict(parts, msg_id=msg_id)

    return {"ok": True}


# =========================================================================
# DISCORD HTTP INTERACTIONS & SLASH COMMANDS (24/7 CLOUD BOT)
# =========================================================================

def verify_discord_signature(public_key: str, signature: str, timestamp: str, body: bytes) -> bool:
    """Verify Ed25519 signature sent by Discord."""
    message = timestamp.encode("utf-8") + body
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key))
        key.verify(bytes.fromhex(signature), message)
        return True
    except Exception:
        pass
    try:
        from nacl.signing import VerifyKey
        key = VerifyKey(bytes.fromhex(public_key))
        key.verify(message, bytes.fromhex(signature))
        return True
    except Exception:
        pass
    return False


def _discord_nav_components(active: str = "") -> List[Dict[str, Any]]:
    """Build reusable 2-row Discord interactive button bar (max 5 buttons per row)."""
    def _btn(label: str, cid: str, default_style: int = 2) -> Dict[str, Any]:
        return {
            "type": 2,
            "style": 1 if active == cid.removeprefix("dc_") else default_style,
            "label": label,
            "custom_id": cid,
        }

    return [
        {
            "type": 1,
            "components": [
                _btn("📊 Status", "dc_status"),
                _btn("📅 Schedule", "dc_schedule"),
                _btn("📝 Exams", "dc_exam"),
                _btn("🎯 Targets", "dc_targets"),
                _btn("🔮 Predict", "dc_predict"),
            ],
        },
        {
            "type": 1,
            "components": [
                _btn("💳 Fees", "dc_fees"),
                _btn("🔄 Sync", "dc_sync"),
                _btn("🩺 Health", "dc_health"),
                {"type": 2, "style": 3, "label": "⚡ Quick Scan", "custom_id": "dc_quick"},
                {"type": 2, "style": 1, "label": "🚀 Full Audit", "custom_id": "dc_now"},
            ],
        },
    ]


def build_discord_sync_embed(data: Dict[str, Any]) -> Dict[str, Any]:
    ts = data.get("timestamp")
    freshness = get_cache_freshness(ts)
    courses = data.get("courses", [])
    aliases = data.get("course_aliases", {})
    att_thresh, _ = _get_thresholds(data)
    total_courses = len(courses)
    courses_good = [c for c in courses if (c.get("percentage") or 0.0) >= att_thresh]
    total_skips = sum(compute_safe_skips(c.get("attended", 0), c.get("total", 0), att_thresh) for c in courses)
    next_exam = data.get("next_exam")

    last_ping = float(HEALTH_STATE.get("last_external_ping") or 0.0)
    ping_txt = (
        f"🟢 {_format_duration_short(time.time() - last_ping)} ago ({HEALTH_STATE.get('last_ping_ua') or 'External'})"
        if last_ping > 0
        else "None since server start"
    )

    desc_lines = [
        f"⏱️ **Last Synced:** {freshness}",
        f"💻 **MacBook Bridge:** {'🟢 **Online** (Ready for /now)' if is_mac_online() else '💤 **Asleep / Offline**'}",
        f"📡 **Cron/Uptime Ping:** {ping_txt}",
        f"📊 **Attendance Standing:** {len(courses_good)}/{total_courses} courses ≥ {att_thresh:g}%",
        f"🛡️ **Total Safe Skips:** `{total_skips}` lectures across semester",
    ]
    recent_items = (data.get("recent_changes") or {}).get("items") or []
    if recent_items:
        desc_lines.append("\n🆕 **Recent Changes:**")
        for item in recent_items[:3]:
            desc_lines.append(f"• {str(item)[:110]}")
    if next_exam:
        alias = aliases.get(next_exam.get("code"), next_exam.get("code"))
        loc, gate = format_clean_venue(next_exam.get("seating", ""))
        time_12h = format_time_12h(next_exam.get("time", ""))
        desc_lines.append(f"\n👉 **Next Exam:** 📝 **{alias} ({next_exam.get('code')})**")
        desc_lines.append(f"🗓️ {next_exam.get('date')} at **{time_12h}**")
        if loc and loc != "Venue not allocated yet":
            gate_str = f" • {gate}" if gate else ""
            desc_lines.append(f"📍 {loc}{gate_str}")

    return {
        "title": "🔄 Amizone Sync Memory",
        "description": "\n".join(desc_lines)[:4000],
        "color": 0x22C55E if len(courses_good) == total_courses else 0xEF4444,
        "footer": {"text": "AmizoneAuditor 24/7 Cloud Assistant • Zero Mac Dependence"},
    }


def build_discord_status_embed(data: Dict[str, Any]) -> Dict[str, Any]:
    courses = data.get("courses", [])
    aliases = data.get("course_aliases", {})
    att_thresh, _ = _get_thresholds(data)
    if not courses:
        return {
            "title": "📊 Amizone Attendance Overview",
            "description": "*No attendance snapshots stored in memory yet.*",
            "color": 0x3B82F6,
            "footer": {"text": "24/7 Cloud Assistant"},
        }

    att_rows = []
    for c in courses:
        code = c.get("course_code", "")
        alias = aliases.get(code, code)[:8]
        attended = c.get("attended", 0)
        total = c.get("total", 0)
        pct = c.get("percentage", 0.0)
        if total == 0:
            pct_str = " N/A "
            frac_str = "0/0"
            skips_str = "  --"
        else:
            pct_str = f"{pct:>4.1f}%" if pct < 100 else "100%"
            frac_str = f"{attended}/{total}"
            skips = compute_safe_skips(attended, total, att_thresh)
            if skips > 0:
                skips_str = f"+{skips}"
            elif pct < att_thresh:
                skips_str = f"!{compute_needed_to_recover(attended, total, att_thresh)}"
            else:
                skips_str = " 0"
        att_rows.append(f"{alias:<8} {pct_str:>5} {frac_str:>5} {skips_str:>4}")

    fields = [
        {
            "name": "Course Attendance",
            "value": ("```\nCOURSE   ATT%   CLASSES SKIPS\n" + "\n".join(att_rows))[:1010] + "\n```",
            "inline": False,
        }
    ]

    int_rows = []
    for c in courses:
        code = c.get("course_code", "")
        alias = aliases.get(code, code)[:8]
        m = c.get("internal_marks")
        m_max = c.get("internal_max") or 1.0
        if m is not None:
            pct = (m / m_max) * 100
            max_int = int(m_max) if float(m_max).is_integer() else f"{m_max:.1f}"
            int_rows.append(f"{alias:<8} {m:>5.1f}/{max_int:<2} {pct:>5.1f}%")
    if int_rows:
        fields.append({
            "name": "🎯 Internal Marks",
            "value": ("```\n" + "\n".join(int_rows))[:1010] + "\n```",
            "inline": False,
        })

    return {
        "title": "📊 Amizone Attendance Overview",
        "description": f"*Target Safety Buffer: {att_thresh:g}% • 75.0% Debarment Floor*",
        "color": 0x3B82F6,
        "fields": fields,
        "footer": {"text": f"Synced {get_cache_freshness(data.get('timestamp'))} • 24/7 Cloud Assistant"},
    }


def build_discord_predict_embed(data: Dict[str, Any], args: List[str]) -> tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
    """Build Discord embed + skip-count buttons for /predict."""
    pred = compute_prediction(data, args)
    if not pred:
        embed = {
            "title": "🔮 Attendance Simulator",
            "description": "*No course data available yet. Trigger `/quick` or `/now` first.*",
            "color": 0xF59E0B,
            "footer": {"text": "24/7 Cloud Assistant"},
        }
        return embed, None

    code = pred["code"]
    skips = pred["skips"]
    thresh = pred["att_thresh"]
    curr_note = f"+{pred['curr_skips']} safe" if pred["curr_skips"] > 0 else (f"need {pred['curr_need']}" if pred["curr_need"] > 0 else "on edge")
    new_note = f"+{pred['new_skips']} safe" if pred["new_skips"] > 0 else (f"need {pred['new_need']} to hit {thresh:g}%" if pred["new_need"] > 0 else "exact threshold")

    desc = (
        f"**Current Standing:** `{pred['curr_pct']:.1f}% ({pred['att']}/{pred['tot']})` • {curr_note}\n"
        f"**After Skipping {skips} Class(es):** `{pred['new_pct']:.1f}% ({pred['att']}/{pred['new_tot']})` • {new_note}\n\n"
        f"{pred['emoji']} **Status:** {pred['label']}"
    )
    if not pred["matched_explicit"]:
        desc += "\n\n*Showing lowest-buffer course. Use `/predict course:Java skips:2` to pick any subject.*"

    color = 0x22C55E if pred["new_pct"] >= thresh else (0xF59E0B if pred["new_pct"] >= 75.0 else 0xEF4444)
    embed = {
        "title": f"🔮 Attendance Simulation: {pred['alias']} ({code})",
        "description": desc,
        "color": color,
        "footer": {"text": f"Synced {get_cache_freshness(data.get('timestamp'))} • Target {thresh:g}%"},
    }
    pred_row = {
        "type": 1,
        "components": [
            {"type": 2, "style": 1 if skips == 1 else 2, "label": "Skip 1", "custom_id": f"dc_pred:{code}:1"},
            {"type": 2, "style": 1 if skips == 2 else 2, "label": "Skip 2", "custom_id": f"dc_pred:{code}:2"},
            {"type": 2, "style": 1 if skips == 3 else 2, "label": "Skip 3", "custom_id": f"dc_pred:{code}:3"},
            {"type": 2, "style": 1 if skips == 5 else 2, "label": "Skip 5", "custom_id": f"dc_pred:{code}:5"},
            {"type": 2, "style": 2, "label": "+1 More", "custom_id": f"dc_pred:{code}:{min(50, skips + 1)}"},
        ],
    }
    return embed, pred_row


def build_discord_schedule_embed(data: Dict[str, Any]) -> Dict[str, Any]:
    schedule_data = data.get("schedule", {})
    aliases = data.get("course_aliases", {})
    exams = data.get("exams", [])
    now = datetime.now(timezone(timedelta(hours=5, minutes=30)))
    today_date_str = now.strftime("%d/%m/%Y")
    tomorrow_date_str = (now + timedelta(days=1)).strftime("%d/%m/%Y")

    today_exams = [e for e in exams if e.get("date") == today_date_str or e.get("days_until") == 0]
    tomorrow_exams = [e for e in exams if e.get("date") == tomorrow_date_str or e.get("days_until") == 1]
    today_day = schedule_data.get("today", {})
    tomorrow_day = schedule_data.get("tomorrow", {})
    today_classes = group_schedule_items(today_day.get("grouped_classes") or today_day.get("classes", []), aliases)
    tomorrow_classes = group_schedule_items(tomorrow_day.get("grouped_classes") or tomorrow_day.get("classes", []), aliases)

    fields = []
    if today_exams:
        e = today_exams[0]
        alias = aliases.get(e.get("code"), e.get("code"))
        loc, gate = format_clean_venue(e.get("seating", ""))
        short_loc = f"{loc} ({gate})" if gate else loc
        fields.append({"name": f"Today ({now.strftime('%a, %d %b')})", "value": f"📝 **EXAM: {alias} ({e.get('code')})**\n⏰ {format_time_12h(e.get('time', ''))} • {short_loc}"[:1000]})
    elif today_classes:
        lines_t = [format_grouped_class_line(gc) for gc in today_classes]
        fields.append({"name": f"Today ({now.strftime('%a, %d %b')})", "value": ("```\n" + "\n".join(lines_t))[:1010] + "\n```"})
    else:
        fields.append({"name": f"Today ({now.strftime('%a, %d %b')})", "value": "🎉 *No classes or exams today (Off / Study leave)*"})

    tom_dt = now + timedelta(days=1)
    if tomorrow_exams:
        e = tomorrow_exams[0]
        alias = aliases.get(e.get("code"), e.get("code"))
        loc, gate = format_clean_venue(e.get("seating", ""))
        short_loc = f"{loc} ({gate})" if gate else loc
        fields.append({"name": f"Tomorrow ({tom_dt.strftime('%a, %d %b')})", "value": f"📝 **EXAM: {alias} ({e.get('code')})**\n⏰ {format_time_12h(e.get('time', ''))} • {short_loc}"[:1000]})
    elif tomorrow_classes:
        lines_tm = [format_grouped_class_line(gc) for gc in tomorrow_classes]
        fields.append({"name": f"Tomorrow ({tom_dt.strftime('%a, %d %b')})", "value": ("```\n" + "\n".join(lines_tm))[:1010] + "\n```"})
    else:
        fields.append({"name": f"Tomorrow ({tom_dt.strftime('%a, %d %b')})", "value": "🎉 *No classes or exams tomorrow*"})

    month_hols = _extract_month_holidays(data, now.replace(tzinfo=None))
    hol_val = (
        "\n".join(f"• **{h['name']}** — {h['date']}" for h in month_hols["items"])
        if month_hols["items"]
        else f"☀️ *No university holidays scheduled for {month_hols['month']}*"
    )
    fields.append({"name": f"🌴 Holidays ({month_hols['month']})", "value": hol_val[:1000]})

    return {
        "title": "📅 Amizone Schedule (Today & Tomorrow)",
        "color": 0x8B5CF6,
        "fields": fields,
        "footer": {"text": f"Synced {get_cache_freshness(data.get('timestamp'))} • 24/7 Cloud Assistant"},
    }


def build_discord_health_embed(data: Dict[str, Any]) -> Dict[str, Any]:
    """Server checkup & watchdog diagnostics embed for Discord /health."""
    att_thresh, green_thresh = _get_thresholds(data)
    uptime = _format_duration_short(time.time() - SERVER_STARTED_AT)
    last_ping = float(HEALTH_STATE.get("last_external_ping") or 0.0)
    ping_count = int(HEALTH_STATE.get("external_ping_count") or 0)
    ping_val = (
        f"🟢 {_format_duration_short(time.time() - last_ping)} ago ({ping_count} pings • `{HEALTH_STATE.get('last_ping_ua') or 'External'}`)"
        if last_ping > 0
        else "⚠️ None detected since Render booted"
    )
    last_scan = MAC_STATE.get("last_scan_result")
    scan_val = (
        f"{'✅' if last_scan.get('status') == 'success' else '⚠️'} `{last_scan.get('status')}` ({float(last_scan.get('elapsed') or 0.0):.1f}s)"
        if isinstance(last_scan, dict)
        else "*No remote scan run since server start*"
    )
    pending = MAC_STATE.get("pending_scan")
    queue_val = f"⏳ `{pending}` pending" if pending else "Idle"
    return {
        "title": "🩺 Amizone Server & Watchdog Checkup",
        "color": 0x22C55E if is_mac_online() else 0xF59E0B,
        "fields": [
            {"name": "☁️ Render Cloud", "value": f"🟢 Online (Uptime: `{uptime}`)", "inline": True},
            {"name": "💻 MacBook Bridge", "value": "🟢 Online" if is_mac_online() else "💤 Asleep / Offline", "inline": True},
            {"name": "📬 Scan Queue", "value": queue_val, "inline": True},
            {"name": "📡 External Cron Pings", "value": ping_val, "inline": False},
            {"name": "🔍 Last Remote Scan", "value": scan_val, "inline": True},
            {"name": "🎚️ Thresholds", "value": f"Alert `< {att_thresh:g}%` • Green `≥ {green_thresh:g}%`", "inline": True},
        ],
        "footer": {"text": f"Synced {get_cache_freshness(data.get('timestamp'))} • Watchdog Armed"},
    }


def build_discord_exam_embed(data: Dict[str, Any]) -> Dict[str, Any]:
    exams = data.get("exams", [])
    aliases = data.get("course_aliases", {})
    upcoming = [e for e in exams if e.get("days_until", 0) >= 0]
    completed = [e for e in exams if e.get("days_until", 0) < 0]

    fields = []
    if upcoming:
        lines = []
        for i, e in enumerate(upcoming):
            alias = aliases.get(e.get("code"), e.get("code"))
            loc, gate = format_clean_venue(e.get("seating", ""))
            t_12h = format_time_12h(e.get("time", ""))
            raw_st = str(e.get("status") or "")
            status_tag = f"**{raw_st}**" if any(k in raw_st for k in ("TODAY", "TOMORROW", "IN PROGRESS")) else f"*In {e.get('days_until')} days*"
            bullet = "👉" if i == 0 else "•"
            lines.append(f"{bullet} **{alias} ({e.get('code')})** — {status_tag}")
            lines.append(f"   🗓️ {e.get('date')} • **{t_12h}**")
            if loc != "Venue not allocated yet":
                lines.append(f"   📍 {loc}" + (f" (Entry: {gate})" if gate else ""))
            lines.append("")
        fields.append({"name": "⏳ Upcoming Examinations", "value": "\n".join(lines)[:1000], "inline": False})
    else:
        fields.append({"name": "Examinations", "value": "🎉 **All semester examinations completed!**", "inline": False})

    if completed:
        comp_rows = [f"{e.get('date')[:5]}  {aliases.get(e.get('code'), e.get('code'))[:8]:<8} {e.get('code')}" for e in completed]
        fields.append({"name": f"✅ Completed ({len(completed)})", "value": ("```\n" + "\n".join(comp_rows))[:1010] + "\n```", "inline": False})

    return {
        "title": "📝 Amizone Exam Datesheet & Seating Plan",
        "color": 0xF59E0B,
        "fields": fields,
        "footer": {"text": f"Synced {get_cache_freshness(data.get('timestamp'))} • 24/7 Cloud Assistant"},
    }


def build_discord_targets_embed(data: Dict[str, Any]) -> Dict[str, Any]:
    courses = data.get("courses", [])
    aliases = data.get("course_aliases", {})
    course_map = {c.get("course_code"): c for c in courses}
    exams = data.get("exams", [])
    upcoming_codes = [e.get("code") for e in exams if e.get("days_until", 0) >= 0]

    lines = []
    for code in upcoming_codes:
        if code in course_map:
            c = course_map[code]
            alias = aliases.get(code, code)
            m = c.get("internal_marks")
            m_max = c.get("internal_max") or 40.0
            ext_max = 100.0 - m_max
            targets = []
            for grade, thresh in [("A+", 90.0), ("A", 80.0), ("B+", 70.0)]:
                needed = thresh - (m or 0.0)
                if needed <= 0:
                    targets.append(f"{grade}: **Secured ✅**")
                elif needed > ext_max:
                    targets.append(f"{grade}: **❌ Impossible**")
                else:
                    needed_str = int(needed) if needed.is_integer() else f"{needed:.1f}"
                    ext_str = int(ext_max) if ext_max.is_integer() else f"{ext_max:.1f}"
                    fire = " 🔥" if ext_max > 0 and (needed / ext_max) >= 0.90 else ""
                    targets.append(f"{grade}: **{needed_str}/{ext_str}**{fire}")
            int_str = f" *(Int: {m:.1f}/{m_max:.0f})*" if m is not None else ""
            lines.append(f"• **{alias}**{int_str}")
            lines.append("  " + "  •  ".join(targets) + "\n")

    return {
        "title": "🎯 External Exam Target Marks",
        "description": ("*Marks needed on theory paper (absolute 90/80/70)*\n\n" + ("\n".join(lines) if lines else "*No pending theory papers.*"))[:4000],
        "color": 0x10B981,
        "footer": {"text": f"Synced {get_cache_freshness(data.get('timestamp'))} • 24/7 Cloud Assistant"},
    }


def build_discord_fees_embed(data: Dict[str, Any]) -> Dict[str, Any]:
    fees = data.get("fees", {})
    fields = [
        {"name": "Status", "value": fees.get("status", "No Fee Due ✅"), "inline": True},
        {"name": "Outstanding Balance", "value": fees.get("balance", "₹0.00"), "inline": True},
        {"name": "Registration", "value": fees.get("registration", "Semester 3 (Paid & Approved)"), "inline": False},
    ]
    alerts = fees.get("alerts") or []
    if alerts:
        fields.append({"name": "🔔 Recent Fee Notes", "value": "\n".join(f"• {a}" for a in alerts[:4])[:1000], "inline": False})
    return {
        "title": "💳 Amizone Fee Status",
        "color": 0x06B6D4,
        "fields": fields,
        "footer": {"text": f"Synced {get_cache_freshness(data.get('timestamp'))} • 24/7 Cloud Assistant"},
    }


def _build_discord_help_embed() -> Dict[str, Any]:
    return {
        "title": "🦅 AmizoneAuditor — Command Guide",
        "description": (
            "**Available Slash Commands (24/7 Cloud Assistant):**\n\n"
            "• `/status` — Attendance breakdown, % standing & internal marks\n"
            "• `/schedule` — Today & tomorrow timetable, exams & holidays\n"
            "• `/exam` — Examination schedule, countdown, seating room & gate\n"
            "• `/targets` — External theory marks needed for A+, A, and B+\n"
            "• `/predict` — Simulate skipping classes (`course` + `skips`)\n"
            "• `/fees` — Fee clearance status & outstanding semester dues\n"
            "• `/sync` — Snapshot memory, recent changes & Mac bridge status\n"
            "• `/health` — Render server checkup, cron pings & watchdog status\n"
            "• `/quick` — Fast 4s scan of Home dashboard\n"
            "• `/now` — Full 18s deep crawl of all 10 portal tabs\n"
            "• `/help` — Display this command guide\n\n"
            "*Tap any button below to switch views without retyping.*"
        ),
        "color": 0x3B82F6,
        "footer": {"text": "AmizoneAuditor Cloud Assistant • 24/7 Interactive"},
    }


def _build_discord_scan_embed(mode: str, data: Dict[str, Any], app_id: Optional[str], token: Optional[str]) -> Dict[str, Any]:
    queue_mac_scan(mode, requested_by="discord", app_id=app_id, token=token)
    is_quick = mode == "quick"
    if is_mac_online():
        return {
            "title": "⚡ Quick Scan Dispatched to MacBook" if is_quick else "🚀 Full Portal Audit Dispatched to MacBook",
            "description": (
                "🟢 **MacBook is Online & Connected!**\nScanning Amizone Home dashboard (attendance & schedule)... (~4s)\n\n*Updated attendance will be synced immediately.*"
                if is_quick
                else "🟢 **MacBook is Online & Connected!**\nInitiating deep 10-tab crawl on Amizone... (~18s)\n\n*Updated attendance, internals & exams will be synced immediately.*"
            ),
            "color": 0x3B82F6 if is_quick else 0x22C55E,
            "footer": {"text": "AmizoneAuditor Cloud Bridge"},
        }
    last_hb = MAC_STATE.get("last_heartbeat", 0.0)
    mins = max(1, int((time.time() - last_hb) / 60)) if last_hb > 0 else 0
    time_info = f" (asleep for {mins}m)" if mins > 0 else ""
    return {
        "title": "⏳ Quick Scan Queued" if is_quick else "⏳ Full Audit Queued",
        "description": f"💤 **MacBook is currently sleeping{time_info}.**\nAmizone {'quick scan' if is_quick else 'full audit'} will run automatically the moment your MacBook wakes.\n\n*Displaying latest cached memory:*",
        "color": 0xF59E0B,
        "footer": {"text": f"Last Synced: {get_cache_freshness(data.get('timestamp'))}"},
    }


def _discord_view_response(cmd_name: str, data: Dict[str, Any], args: Optional[List[str]] = None) -> tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Return (embed, components) for any view-only Discord command or button."""
    if cmd_name == "status":
        return build_discord_status_embed(data), _discord_nav_components("status")
    if cmd_name == "schedule":
        return build_discord_schedule_embed(data), _discord_nav_components("schedule")
    if cmd_name == "exam":
        return build_discord_exam_embed(data), _discord_nav_components("exam")
    if cmd_name == "targets":
        return build_discord_targets_embed(data), _discord_nav_components("targets")
    if cmd_name == "fees":
        return build_discord_fees_embed(data), _discord_nav_components("fees")
    if cmd_name in ("health", "watchdog", "checkup", "ping"):
        return build_discord_health_embed(data), _discord_nav_components("health")
    if cmd_name == "predict":
        embed, pred_row = build_discord_predict_embed(data, args or [])
        comps = ([pred_row] if pred_row else []) + [_discord_nav_components("predict")[0]]
        return embed, comps
    if cmd_name == "help":
        return _build_discord_help_embed(), _discord_nav_components("")
    return build_discord_sync_embed(data), _discord_nav_components("sync")


@app.post("/discord")
async def discord_interactions(request: Request):
    """Handles Discord HTTP Interactions, Slash Commands, and Message Component Buttons (24/7)."""
    signature = request.headers.get("X-Signature-Ed25519")
    timestamp = request.headers.get("X-Signature-Timestamp")
    if not signature or not timestamp:
        raise HTTPException(status_code=401, detail="Missing signature headers")

    body_bytes = await request.body()
    if not verify_discord_signature(DISCORD_PUBLIC_KEY, signature, timestamp, body_bytes):
        raise HTTPException(status_code=401, detail="Invalid request signature")

    try:
        payload = json.loads(body_bytes.decode("utf-8"))
    except Exception:
        return {"type": 1}

    interaction_type = payload.get("type")

    # Type 1: Discord PING verification handshake
    if interaction_type == 1:
        return {"type": 1}

    data = load_snapshot()

    # Type 3: Message Component (Interactive Buttons) -> update in-place via type 7
    if interaction_type == 3:
        custom_id = str((payload.get("data") or {}).get("custom_id") or "")
        if custom_id in ("dc_quick", "dc_now"):
            mode = "quick" if custom_id == "dc_quick" else "full"
            embed = _build_discord_scan_embed(mode, data, payload.get("application_id"), payload.get("token"))
            return {"type": 4, "data": {"embeds": [embed], "components": _discord_nav_components("sync")}}

        if custom_id.startswith("dc_pred:"):
            parts = custom_id.split(":", 2)
            args = [parts[1], parts[2]] if len(parts) == 3 else []
            embed, comps = _discord_view_response("predict", data, args=args)
            return {"type": 7, "data": {"embeds": [embed], "components": comps}}

        view_name = custom_id.removeprefix("dc_")
        embed, comps = _discord_view_response(view_name, data)
        return {"type": 7, "data": {"embeds": [embed], "components": comps}}

    # Type 2: Application Command (Slash Commands)
    if interaction_type == 2:
        cmd_data = payload.get("data") or {}
        cmd_name = str(cmd_data.get("name") or "").lower()

        if cmd_name in ("quick", "home"):
            embed = _build_discord_scan_embed("quick", data, payload.get("application_id"), payload.get("token"))
            return {"type": 4, "data": {"embeds": [embed], "components": _discord_nav_components("sync")}}

        if cmd_name in ("now", "crawl", "full"):
            embed = _build_discord_scan_embed("full", data, payload.get("application_id"), payload.get("token"))
            return {"type": 4, "data": {"embeds": [embed], "components": _discord_nav_components("sync")}}

        args: List[str] = []
        if cmd_name == "predict":
            opts = {o.get("name"): o.get("value") for o in (cmd_data.get("options") or []) if o.get("name")}
            if opts.get("course") is not None:
                args.append(str(opts["course"]))
            if opts.get("skips") is not None:
                args.append(str(opts["skips"]))

        embed, comps = _discord_view_response(cmd_name, data, args=args)
        return {"type": 4, "data": {"embeds": [embed], "components": comps}}

    return {"type": 1}


@app.get("/register-discord-commands")
def register_discord_commands(token: Optional[str] = None, guild_id: Optional[str] = None):
    """Registers Discord Slash Commands globally and guild-specifically in 1 click."""
    bot_token = token or os.environ.get("DISCORD_BOT_TOKEN")
    if not bot_token:
        raise HTTPException(status_code=400, detail="Please pass ?token=<YOUR_DISCORD_BOT_TOKEN> or set DISCORD_BOT_TOKEN in Render env vars.")

    commands = [
        {"name": "status", "description": "Instant attendance & internals breakdown"},
        {"name": "schedule", "description": "Today & tomorrow class timetable & exams"},
        {"name": "exam", "description": "Exam schedule, dates, times & venue/room"},
        {"name": "targets", "description": "External theory marks needed for A+/A/B+"},
        {
            "name": "predict",
            "description": "Simulate attendance % after skipping classes",
            "options": [
                {"name": "course", "description": "Course alias or code (e.g. Java)", "type": 3, "required": False},
                {"name": "skips", "description": "Number of classes to skip (default 1)", "type": 4, "required": False},
            ],
        },
        {"name": "fees", "description": "Fee payment status & outstanding dues"},
        {"name": "sync", "description": "Instant memory of last audit & MacBook status"},
        {"name": "health", "description": "Render server checkup, cronjob pings & watchdog status"},
        {"name": "quick", "description": "Quick scan of Home page (attendance & schedule) (~4s)"},
        {"name": "now", "description": "Full audit of all 10 priority portal tabs (~18s)"},
        {"name": "help", "description": "Display list and guide of all available commands"},
    ]

    target_guild = guild_id or os.environ.get("DISCORD_GUILD_ID", "1574381012039901347")
    endpoints = [
        f"https://discord.com/api/v10/applications/{DISCORD_APPLICATION_ID}/commands",
    ]
    if target_guild:
        endpoints.append(f"https://discord.com/api/v10/applications/{DISCORD_APPLICATION_ID}/guilds/{target_guild}/commands")

    registered = []
    for ep in endpoints:
        req = urllib.request.Request(
            ep,
            data=json.dumps(commands).encode("utf-8"),
            headers={
                "Authorization": f"Bot {bot_token.strip()}",
                "Content-Type": "application/json",
                "User-Agent": "AmizoneCloudBot/3.0",
            },
            method="PUT",
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                json.loads(resp.read().decode("utf-8"))
                registered.append(ep)
        except Exception as e:
            logger.error(f"Failed to register at {ep}: {e}")

    return {
        "ok": True,
        "message": f"Successfully registered {len(commands)} Discord slash commands!",
        "commands": [c.get("name") for c in commands],
        "endpoints_updated": len(registered),
    }

