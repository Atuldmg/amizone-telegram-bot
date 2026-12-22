#!/usr/bin/env python3
"""
AmizoneAuditor Cloud Bridge Agent
---------------------------------
Runs as a silent, ultra-lightweight macOS background agent.
Maintains an outbound heartbeat with the 24/7 Render cloud assistant.
When an on-demand crawl is requested via Telegram (/now) or Discord (/now),
this bridge instantly launches main.py in the background, updates the database,
and syncs the fresh snapshot to the cloud in ~15 seconds.
"""

from __future__ import annotations

import json
import logging
import os
import signal
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import yaml

PROJECT_DIR = Path(__file__).resolve().parent
CONFIG_PATH = PROJECT_DIR / "config.yaml"
SNAPSHOT_PATH = PROJECT_DIR / "sync_snapshot.json"
VENV_PYTHON = Path.home() / ".amizone-venv" / "bin" / "python3"
PYTHON_BIN = str(VENV_PYTHON) if VENV_PYTHON.exists() else sys.executable
SCHEDULED_HOURS: Tuple[int, ...] = (0, 6, 12, 18)


def is_mac_lid_closed() -> bool:
    """Return True if running on macOS and the laptop lid is physically closed (AppleClamshellState=Yes)."""
    if sys.platform != "darwin":
        return False
    try:
        out = subprocess.check_output(
            ["/usr/sbin/ioreg", "-r", "-k", "AppleClamshellState", "-d", "4"],
            text=True,
            timeout=2,
            stderr=subprocess.DEVNULL,
        )
        return '"AppleClamshellState" = Yes' in out
    except Exception:
        return False


def get_latest_scheduled_slot(now: datetime, hours: Tuple[int, ...] = SCHEDULED_HOURS) -> datetime:
    """Return the most recent scheduled local datetime <= now for the configured scan hours."""
    candidates = [
        now.replace(hour=h, minute=0, second=0, microsecond=0)
        for h in sorted(hours)
    ]
    past_or_now = [c for c in candidates if c <= now]
    if past_or_now:
        return past_or_now[-1]
    prev_day = now - timedelta(days=1)
    return prev_day.replace(hour=max(hours), minute=0, second=0, microsecond=0)


def get_last_sync_local_time(snapshot_path: Path) -> Optional[datetime]:
    """Read last audit timestamp from sync_snapshot.json in naive local time."""
    if not snapshot_path.exists():
        return None
    try:
        with open(snapshot_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        ts = data.get("timestamp")
        if ts:
            dt = datetime.fromisoformat(ts)
            if dt.tzinfo is not None:
                dt = dt.astimezone().replace(tzinfo=None)
            return dt
    except Exception:
        pass
    try:
        return datetime.fromtimestamp(snapshot_path.stat().st_mtime)
    except Exception:
        return None


def should_run_catchup_scan(
    snapshot_path: Path,
    now: Optional[datetime] = None,
    grace_seconds: int = 60,
    hours: Tuple[int, ...] = SCHEDULED_HOURS,
) -> bool:
    """Determine whether a scheduled scan was missed while asleep and should catch up on lid open."""
    cur = now or datetime.now()
    if cur.tzinfo is not None:
        cur = cur.astimezone().replace(tzinfo=None)

    latest_slot = get_latest_scheduled_slot(cur, hours=hours)
    if (cur - latest_slot).total_seconds() < grace_seconds:
        return False  # Give launchd's calendar trigger time to fire directly

    last_sync = get_last_sync_local_time(snapshot_path)
    if last_sync is None:
        return True
    return last_sync < latest_slot

def get_ssl_context() -> ssl.SSLContext:
    """Provides robust SSL context using macOS system CA bundle."""
    ca_candidates = [
        "/etc/ssl/cert.pem",
        "/opt/homebrew/etc/ca-certificates/cert.pem",
        "/usr/local/etc/ca-certificates/cert.pem",
    ]
    cafile = next((f for f in ca_candidates if os.path.exists(f)), None)
    if cafile:
        return ssl.create_default_context(cafile=cafile)
    try:
        return ssl.create_default_context()
    except Exception:
        return ssl._create_unverified_context()

SSL_CONTEXT = get_ssl_context()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [Bridge] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("AmizoneBridge")

RUNNING = True


def signal_handler(signum, frame):
    global RUNNING
    logger.info("Received termination signal. Stopping Cloud Bridge cleanly...")
    RUNNING = False


signal.signal(signal.SIGINT, signal_handler)
signal.signal(signal.SIGTERM, signal_handler)


def load_config() -> Dict[str, Any]:
    if not CONFIG_PATH.exists():
        return {}
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except Exception as e:
        logger.warning(f"Failed to read config.yaml: {e}")
        return {}


def run_live_audit(mode: str = "full") -> Dict[str, Any]:
    """Executes main.py via subprocess and measures elapsed time."""
    mode_text = "Quick Home Scan" if mode == "quick" else "Full Portal Audit"
    logger.info(f"🚀 Triggering {mode_text} on MacBook...")
    t0 = time.time()
    main_py = PROJECT_DIR / "main.py"
    cmd_args = [PYTHON_BIN, str(main_py)]
    if mode == "quick":
        cmd_args.append("--home-only")
    try:
        proc = subprocess.run(
            cmd_args,
            cwd=str(PROJECT_DIR),
            capture_output=True,
            text=True,
            timeout=120,
        )
        elapsed = time.time() - t0
        if proc.returncode == 0:
            logger.info(f"✅ {mode_text} completed successfully in {elapsed:.1f}s")
            return {
                "status": "success",
                "elapsed": elapsed,
                "error_msg": None,
                "mode": mode,
            }
        else:
            logger.error(f"❌ {mode_text} exited with code {proc.returncode} in {elapsed:.1f}s:\n{proc.stderr}")
            return {
                "status": "error",
                "elapsed": elapsed,
                "error_msg": proc.stderr[-300:] if proc.stderr else f"Exit code {proc.returncode}",
                "mode": mode,
            }
    except subprocess.TimeoutExpired:
        elapsed = time.time() - t0
        logger.error(f"❌ {mode_text} timed out after {elapsed:.1f}s")
        return {"status": "error", "elapsed": elapsed, "error_msg": f"{mode_text} timed out (120s)", "mode": mode}
    except Exception as e:
        elapsed = time.time() - t0
        logger.error(f"❌ {mode_text} failed: {e}")
        return {"status": "error", "elapsed": elapsed, "error_msg": str(e), "mode": mode}


def _parse_iso_utc(ts_str: Optional[str]) -> Optional[datetime]:
    """Parse an ISO timestamp string into a UTC-naive datetime for reliable comparison."""
    if not ts_str:
        return None
    try:
        dt = datetime.fromisoformat(str(ts_str))
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt
    except Exception:
        return None


def sync_local_snapshot_to_cloud(
    snapshot_path: Path,
    sync_url: str,
    health_url: str,
    secret: str,
    config: Optional[Dict[str, Any]] = None,
) -> bool:
    """Sync config aliases/thresholds into local snapshot and push to Render if newer or metadata changed."""
    if not snapshot_path.exists():
        return False
    try:
        with open(snapshot_path, "r", encoding="utf-8") as f:
            snap = json.load(f)
    except Exception as e:
        logger.warning(f"Startup sync skipped (could not read {snapshot_path.name}): {e}")
        return False

    cfg = config or {}
    rules_cfg = cfg.get("rules", {}) or {}
    att_thresh = float(rules_cfg.get("attendance_threshold", 78.0))
    green_thresh = float(rules_cfg.get("green_threshold", max(85.0, att_thresh + 7.0)))
    cfg_aliases = cfg.get("course_aliases") or {}

    desired_thresholds = {"attendance": att_thresh, "green": green_thresh}
    meta_changed = False
    if cfg_aliases and snap.get("course_aliases") != cfg_aliases:
        snap["course_aliases"] = cfg_aliases
        meta_changed = True
    if snap.get("thresholds") != desired_thresholds:
        snap["thresholds"] = desired_thresholds
        meta_changed = True

    if meta_changed:
        try:
            with open(snapshot_path, "w", encoding="utf-8") as f:
                json.dump(snap, f, indent=2)
            logger.info("Updated sync_snapshot.json locally with latest config aliases & thresholds.")
        except Exception as e:
            logger.warning(f"Failed writing updated snapshot metadata: {e}")

    local_dt = _parse_iso_utc(snap.get("timestamp"))
    cloud_dt = None
    try:
        req = urllib.request.Request(
            health_url,
            headers={"User-Agent": "AmizoneMacBridge/1.0"},
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=8, context=SSL_CONTEXT) as resp:
            health_data = json.loads(resp.read().decode("utf-8"))
            cloud_dt = _parse_iso_utc(health_data.get("cached_snapshot_time"))
    except Exception as e:
        logger.debug(f"Could not fetch cloud health before startup sync: {e}")

    should_push = meta_changed or (cloud_dt is None) or (local_dt is not None and local_dt > cloud_dt)
    if not should_push:
        logger.info("Startup snapshot sync: Render already has the latest snapshot.")
        return False

    try:
        push_req = urllib.request.Request(
            sync_url,
            data=json.dumps(snap).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-sync-secret": secret,
                "User-Agent": "AmizoneMacBridge/1.0",
            },
            method="POST",
        )
        with urllib.request.urlopen(push_req, timeout=12, context=SSL_CONTEXT) as resp:
            if resp.status == 200:
                logger.info("Startup snapshot sync: Pushed latest sync_snapshot.json to Render cloud.")
                return True
    except Exception as e:
        logger.warning(f"Startup snapshot sync push failed: {e}")
    return False


@dataclass
class HeartbeatLogState:
    """Tracks heartbeat connection/command state to throttle repetitive idle logs."""

    connected: Optional[bool] = None
    last_command: Optional[str] = None
    last_idle_log_ts: Optional[float] = None


def format_heartbeat_log(
    state: HeartbeatLogState,
    *,
    connected: bool,
    command: str = "idle",
    now_ts: Optional[float] = None,
    idle_interval_seconds: float = 3600.0,
) -> Optional[str]:
    """Return a log line only on connection/command state transitions or once per hour while idle."""
    ts = now_ts if now_ts is not None else time.time()
    prev_conn = state.connected
    prev_cmd = state.last_command
    state.connected = connected
    state.last_command = command

    if not connected:
        return None
    if prev_conn is not True:
        if command == "idle":
            state.last_idle_log_ts = ts
        return f"Heartbeat connected (command: {command})"
    if command != prev_cmd:
        if command == "idle":
            state.last_idle_log_ts = ts
        return f"Heartbeat OK (command: {command})"
    if command == "idle" and (
        state.last_idle_log_ts is None or (ts - state.last_idle_log_ts) >= idle_interval_seconds
    ):
        state.last_idle_log_ts = ts
        return "Heartbeat still idle"
    return None


def main():
    logger.info("Starting AmizoneAuditor Cloud Bridge Agent...")
    config = load_config()
    cloud_cfg = config.get("cloud_sync", {})
    sync_url = cloud_cfg.get("url", "https://amizoneauditor.onrender.com/sync-snapshot")
    secret = cloud_cfg.get("secret", "amizone_secret_2026")

    # Derive base URL from sync_url (e.g. https://amizoneauditor.onrender.com)
    parsed = urllib.parse.urlparse(sync_url)
    base_url = f"{parsed.scheme}://{parsed.netloc}"
    heartbeat_url = f"{base_url}/api/mac/heartbeat"
    scan_result_url = f"{base_url}/api/mac/scan-result"
    health_url = f"{base_url}/health"

    logger.info(f"Target Render Service: {base_url}")
    logger.info(f"Heartbeat interval: 15s | Interpreter: {PYTHON_BIN}")

    if cloud_cfg.get("enabled", True):
        sync_local_snapshot_to_cloud(SNAPSHOT_PATH, sync_url, health_url, secret, config=config)

    poll_interval = 15
    last_catchup_attempt = 0.0
    catchup_cooldown_seconds = 900  # 15 mins between failed catch-up retries
    hb_log_state = HeartbeatLogState()

    while RUNNING:
        try:
            hb_body = json.dumps({"lid_closed": is_mac_lid_closed()}).encode("utf-8")
            req = urllib.request.Request(
                heartbeat_url,
                data=hb_body,
                headers={
                    "Content-Type": "application/json",
                    "x-sync-secret": secret,
                    "User-Agent": "AmizoneMacBridge/1.0",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10, context=SSL_CONTEXT) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                cmd = data.get("command", "idle")
                hb_msg = format_heartbeat_log(hb_log_state, connected=True, command=cmd)
                if hb_msg:
                    logger.info(hb_msg)

                if cmd in ("crawl", "crawl_full"):
                    logger.info("Received 'crawl_full' signal from cloud assistant! Starting live deep audit...")
                    res = run_live_audit(mode="full")
                elif cmd in ("crawl_quick", "quick"):
                    logger.info("Received 'crawl_quick' signal from cloud assistant! Starting live quick scan...")
                    res = run_live_audit(mode="quick")
                else:
                    res = None

                if res:
                    # Report back result
                    try:
                        res_req = urllib.request.Request(
                            scan_result_url,
                            data=json.dumps(res).encode("utf-8"),
                            headers={
                                "Content-Type": "application/json",
                                "x-sync-secret": secret,
                                "User-Agent": "AmizoneMacBridge/1.0",
                            },
                            method="POST",
                        )
                        urllib.request.urlopen(res_req, timeout=10, context=SSL_CONTEXT)
                        logger.info("Result reported to cloud assistant.")
                    except Exception as err:
                        logger.warning(f"Failed to report result to cloud: {err}")

        except urllib.error.HTTPError as he:
            format_heartbeat_log(hb_log_state, connected=False, command=hb_log_state.last_command or "idle")
            logger.warning(f"Heartbeat HTTP error: {he.code} - {he.reason}")
        except urllib.error.URLError as ue:
            format_heartbeat_log(hb_log_state, connected=False, command=hb_log_state.last_command or "idle")
            logger.warning(f"Heartbeat network unreachable: {ue.reason}")
        except Exception as e:
            format_heartbeat_log(hb_log_state, connected=False, command=hb_log_state.last_command or "idle")
            logger.warning(f"Unexpected heartbeat error: {e}")

        # Lid-open catch-up check: if a scheduled slot (12AM/6AM/12PM/6PM) was missed while sleeping,
        # run the queued full audit automatically once the lid is opened.
        if (
            RUNNING
            and (time.time() - last_catchup_attempt >= catchup_cooldown_seconds)
            and not is_mac_lid_closed()
            and should_run_catchup_scan(SNAPSHOT_PATH)
        ):
            logger.info("⏰ Missed scheduled audit detected after lid open! Triggering queued catch-up audit...")
            last_catchup_attempt = time.time()
            run_live_audit(mode="full")

        # Sleep in small 1-second chunks so signal handlers exit immediately
        for _ in range(poll_interval):
            if not RUNNING:
                break
            time.sleep(1)

    logger.info("Cloud Bridge Agent stopped cleanly.")


if __name__ == "__main__":
    main()
