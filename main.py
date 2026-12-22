#!/usr/bin/env python3
"""Main entry point for AmizoneAuditor.

Orchestrates the crawler, database tracking, content diffing, triage rules,
and Apple Notes / macOS notification dispatch.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List

# Ensure macOS system root CA bundle is configured in environment for launchd sessions
if "SSL_CERT_FILE" not in os.environ:
    for ca_path in ("/etc/ssl/cert.pem", "/private/etc/ssl/cert.pem"):
        if os.path.exists(ca_path):
            os.environ["SSL_CERT_FILE"] = ca_path
            break

import yaml

from analyzer import ContentAnalyzer, TabAuditResult
from crawler import AmizoneCrawler, check_portal_health
from db import Database
from notifier import Notifier

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("AmizoneAuditor")


def load_config(config_path: Path) -> tuple[Dict[str, Any], Path]:
    """Load configuration YAML file with automatic path resolution."""
    target_path = config_path
    if not target_path.exists():
        script_dir = Path(__file__).resolve().parent
        alt_path = script_dir / config_path
        if alt_path.exists():
            target_path = alt_path

    if not target_path.exists():
        logger.warning(f"Config file '{config_path}' not found, falling back to defaults.")
        return {}, target_path

    with open(target_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}, target_path


def wait_for_network_debounce(max_wait_seconds: int = 15) -> bool:
    """Sleep-wake debounce guard: wait for macOS Wi-Fi/DNS to settle after lid open / sleep."""
    import socket
    start_time = time.time()
    while time.time() - start_time < max_wait_seconds:
        try:
            socket.gethostbyname("s.amizone.net")
            return True
        except Exception:
            time.sleep(1.5)
    return False


def is_mac_lid_closed() -> bool:
    """Return True if running on macOS and the laptop lid is physically closed (AppleClamshellState=Yes)."""
    if sys.platform != "darwin":
        return False
    try:
        import subprocess
        out = subprocess.check_output(
            ["/usr/sbin/ioreg", "-r", "-k", "AppleClamshellState", "-d", "4"],
            text=True,
            timeout=2,
            stderr=subprocess.DEVNULL,
        )
        return '"AppleClamshellState" = Yes' in out
    except Exception:
        return False


class ProcessLock:
    """Inter-process file lock ensuring only one Amizone crawler runs at a time."""

    def __init__(self, lock_path: Path, max_wait: float = 5.0):
        self.lock_path = lock_path
        self.max_wait = max_wait
        self.fd = None

    def __enter__(self) -> bool:
        try:
            import fcntl
            self.lock_path.touch(exist_ok=True)
            self.fd = open(self.lock_path, "r+")
            t_start = time.time()
            while time.time() - t_start < self.max_wait:
                try:
                    fcntl.flock(self.fd.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    return True
                except (BlockingIOError, IOError):
                    time.sleep(1)
            return False
        except Exception:
            return True  # If fcntl fails for unexpected reason, don't block audit

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.fd:
            try:
                import fcntl
                fcntl.flock(self.fd.fileno(), fcntl.LOCK_UN)
                self.fd.close()
            except Exception:
                pass


def run_audit(
    config_path: str = "config.yaml",
    headed: bool = False,
    dry_run: bool = False,
    no_notes: bool = False,
    debug_selectors: bool = False,
    reset_db: bool = False,
    home_only: bool = False,
    scheduled: bool = False,
) -> int:
    """Execute complete Amizone audit routine with concurrency protection."""
    if scheduled and is_mac_lid_closed():
        logger.info("💤 Lid is closed (Power Nap DarkWake). Deferring scheduled scan until lid opens.")
        return 0

    project_dir = Path(__file__).resolve().parent
    lock_path = project_dir / ".crawl.lock"
    max_wait = 25.0 if home_only else 5.0

    with ProcessLock(lock_path, max_wait=max_wait) as acquired:
        if not acquired:
            logger.info("ℹ️ Another Amizone crawl is already in progress. Exiting cleanly to avoid browser profile and SQLite lock contention.")
            return 0
        return _run_audit_internal(
            config_path=config_path,
            headed=headed,
            dry_run=dry_run,
            no_notes=no_notes,
            debug_selectors=debug_selectors,
            reset_db=reset_db,
            home_only=home_only,
            project_dir=project_dir,
        )


def _run_audit_internal(
    config_path: str,
    headed: bool,
    dry_run: bool,
    no_notes: bool,
    debug_selectors: bool,
    reset_db: bool,
    home_only: bool,
    project_dir: Path,
) -> int:
    cfg_file = Path(config_path)
    config, resolved_cfg_path = load_config(cfg_file)

    # 1. Database Setup
    raw_db_path = config.get("storage", {}).get("db_path", "amizone_tabs.db")
    db_path = raw_db_path if Path(raw_db_path).is_absolute() else project_dir / raw_db_path
    db = Database(db_path=db_path)

    if reset_db:
        logger.info("Resetting local snapshot database...")
        db.clear_all()
        logger.info("Database snapshot cleared. Next run will record a clean baseline.")

    # 2. Content Analyzer Setup
    rules_cfg = config.get("rules", {})
    threshold = float(rules_cfg.get("attendance_threshold", 78.0))
    green_threshold = float(rules_cfg.get("green_threshold", max(85.0, threshold + 7.0)))
    urgent_keywords = rules_cfg.get("urgent_keywords", [])
    analyzer = ContentAnalyzer(
        attendance_threshold=threshold,
        urgent_keywords=urgent_keywords,
    )

    # 2.5 Sleep-Wake Network Debounce Guard
    if not wait_for_network_debounce(max_wait_seconds=12):
        logger.warning("Wi-Fi network connection not yet established after wake. Proceeding with probe...")

    # 3. Pre-flight Health Check & Auto-Delay
    health_cfg = config.get("health_check", {})
    portal_url = config.get("portal", {}).get("url", "https://s.amizone.net/")
    if health_cfg.get("enabled", True):
        probe_timeout = int(health_cfg.get("probe_timeout_seconds", 8))
        retry_delay_mins = int(health_cfg.get("retry_delay_minutes", 30))
        max_retries = int(health_cfg.get("max_retries", 1))

        is_online, code, status_msg, latency = check_portal_health(portal_url, timeout=probe_timeout)
        logger.info(f"Pre-flight health probe: {status_msg} (HTTP {code}, {latency}ms)")

        if not is_online:
            retry_count = 0
            while not is_online and retry_count < max_retries:
                retry_count += 1
                next_retry = datetime.now() + timedelta(minutes=retry_delay_mins)
                next_retry_str = next_retry.strftime("%I:%M %p")

                logger.warning(f"⚠️ Amizone is DOWN ({status_msg}). Pausing audit and retrying at {next_retry_str} (in {retry_delay_mins} mins)...")

                discord_cfg = config.get("notifications", {}).get("discord", {})
                webhook = discord_cfg.get("status_webhook_url") or discord_cfg.get("webhook_url")
                ping_everyone = discord_cfg.get("ping_everyone", True)

                telegram_cfg = config.get("notifications", {}).get("telegram", {})
                telegram_bot_token = telegram_cfg.get("bot_token") if telegram_cfg.get("enabled", True) else None
                telegram_chat_id = telegram_cfg.get("chat_id") if telegram_cfg.get("enabled", True) else None

                notifier_alert = Notifier(
                    dry_run=dry_run,
                    no_notes=True,
                    discord_webhook=webhook,
                    ping_everyone=ping_everyone,
                    telegram_bot_token=telegram_bot_token,
                    telegram_chat_id=telegram_chat_id,
                )
                notifier_alert.send_discord_status_alert(
                    is_online=False,
                    status_code=code,
                    status_message=status_msg,
                    latency_ms=latency,
                    next_retry_str=next_retry_str,
                )
                if telegram_bot_token and telegram_chat_id:
                    notifier_alert.send_telegram_status_alert(
                        is_online=False,
                        status_code=code,
                        status_message=status_msg,
                        latency_ms=latency,
                        next_retry_str=next_retry_str,
                    )
                notifier_alert.send_macos_notification(
                    "⚠️ Amizone Portal Down",
                    f"Server Unreachable ({status_msg})",
                    f"Delaying audit by {retry_delay_mins} mins. Next attempt at {next_retry_str}."
                )

                if not dry_run:
                    time.sleep(retry_delay_mins * 60)
                    is_online, code, status_msg, latency = check_portal_health(portal_url, timeout=probe_timeout)
                    if is_online:
                        logger.info(f"🎉 Amizone has RECOVERED! (HTTP {code}, {latency}ms). Proceeding with crawl...")
                        notifier_alert.send_discord_status_alert(
                            is_online=True,
                            status_code=code,
                            status_message=status_msg,
                            latency_ms=latency,
                        )
                        if telegram_bot_token and telegram_chat_id:
                            notifier_alert.send_telegram_status_alert(
                                is_online=True,
                                status_code=code,
                                status_message=status_msg,
                                latency_ms=latency,
                            )
                        break

            if not is_online and not dry_run:
                logger.error("Amizone portal remained unreachable after delay. Aborting current run.")
                return 1

    # 4. Crawler Setup & Execution
    crawler = AmizoneCrawler(
        config_path=resolved_cfg_path,
        headed=headed,
        debug_selectors=debug_selectors,
    )

    import os
    discord_cfg = config.get("notifications", {}).get("discord", {})
    discord_webhook = os.environ.get("DISCORD_WEBHOOK_URL") or (discord_cfg.get("webhook_url") if discord_cfg.get("enabled") else None)
    status_webhook = os.environ.get("DISCORD_STATUS_WEBHOOK_URL") or discord_cfg.get("status_webhook_url") or discord_webhook
    ping_everyone = discord_cfg.get("ping_everyone", True)

    telegram_cfg = config.get("notifications", {}).get("telegram", {})
    telegram_bot_token = os.environ.get("TELEGRAM_BOT_TOKEN") or (telegram_cfg.get("bot_token") if telegram_cfg.get("enabled", True) else None)
    telegram_chat_id = os.environ.get("TELEGRAM_CHAT_ID") or (telegram_cfg.get("chat_id") if telegram_cfg.get("enabled", True) else None)

    logger.info(f"Starting Amizone portal audit (home_only={home_only})...")
    try:
        raw_tabs = crawler.crawl_all(home_only=home_only)
    except Exception as exc:
        logger.error(f"Failed to crawl Amizone portal: {exc}")
        # Notify user of local crawl issue without false portal-down alarms
        err_str = str(exc)
        is_cf = "cloudflare" in err_str.lower() or "turnstile" in err_str.lower()
        alert_msg = "Cloudflare temporarily gated. Crawl paused; auto-retrying on next cycle." if is_cf else f"Portal crawl paused: {err_str[:80]}"
        alert_subtitle = "Cloudflare Gated (Auto-Retrying)" if is_cf else "Crawl Paused"

        notifier = Notifier(
            dry_run=dry_run,
            no_notes=True,
            discord_webhook=discord_webhook,
            status_webhook=status_webhook,
            ping_everyone=False,
            telegram_bot_token=telegram_bot_token,
            telegram_chat_id=telegram_chat_id,
        )
        notifier.send_macos_notification(
            "AmizoneAuditor",
            alert_subtitle,
            alert_msg,
        )
        # Note: Do NOT trigger send_discord_status_alert here!
        # Pre-flight health probe handles true portal downtime; local crawler exceptions must never falsely ping @everyone
        return 1

    # 4. Analyze Tabs & Detect Diffs
    results: List[TabAuditResult] = []

    for item in raw_tabs:
        tab_name = item["tab_name"]
        url = item.get("url", "")
        html_content = item.get("html", "")
        error = item.get("error")

        # Retrieve previous snapshot
        prev_record = db.get_tab(tab_name)

        # Run analysis & triage
        audit_res = analyzer.analyze_tab(
            tab_name=tab_name,
            url=url,
            html_content=html_content,
            previous_record=prev_record,
            error=error,
            schedule=item.get("schedule"),
        )
        results.append(audit_res)

        # Detect deltas by checking against previous database snapshot
        for c in audit_res.courses:
            prev_c = db.get_course(c.code)
            if prev_c:
                c.prev_attended = prev_c.get("attended")
                c.prev_total = prev_c.get("total")
                c.prev_percentage = prev_c.get("percentage")
                c.prev_internal_marks = prev_c.get("internal_marks")

        # Update database with new snapshot and course records if not dry run
        if not dry_run and not error:
            if item.get("schedule"):
                import json
                db.set_state("latest_schedule", json.dumps(item["schedule"]))
            if audit_res.content_hash:
                db.upsert_tab(
                    tab_name=tab_name,
                    url=url,
                    content_hash=audit_res.content_hash,
                    clean_text=audit_res.clean_text,
                )
            for c in audit_res.courses:
                db.upsert_course(
                    course_code=c.code,
                    course_name=c.name,
                    attended=c.attended,
                    total=c.total,
                    percentage=c.percentage,
                    internal_marks=c.internal_marks,
                    internal_max=c.internal_max,
                )

    # 5. Dispatch Notifications and Apple Notes
    notes_cfg = config.get("apple_notes", {})
    notes_enabled = notes_cfg.get("enabled", False)
    folder = notes_cfg.get("folder", "Notes")
    sound = config.get("notifications", {}).get("sound", "Glass")
    show_student_id = config.get("notifications", {}).get("show_student_id", False)
    course_aliases = config.get("course_aliases", {})
    edit_in_place = config.get("notifications", {}).get("edit_in_place_dashboard", True)
    cloud_sync_cfg = config.get("cloud_sync", {})
    cloud_url = os.environ.get("CLOUD_SYNC_URL") or (cloud_sync_cfg.get("url") if cloud_sync_cfg.get("enabled", False) else None)
    cloud_secret = os.environ.get("CLOUD_SYNC_SECRET") or cloud_sync_cfg.get("secret")

    notifier = Notifier(
        notes_folder=folder,
        notification_sound=sound,
        dry_run=dry_run,
        no_notes=no_notes or not notes_enabled,
        database=db,
        dashboard_path=str(project_dir / "dashboard.html"),
        discord_webhook=discord_webhook,
        ping_everyone=ping_everyone,
        telegram_bot_token=telegram_bot_token,
        telegram_chat_id=telegram_chat_id,
        show_student_id=show_student_id,
        course_aliases=course_aliases,
        edit_in_place=edit_in_place,
        cloud_sync_url=cloud_url,
        cloud_sync_secret=cloud_secret,
        attendance_threshold=threshold,
        green_threshold=green_threshold,
    )
    notifier.dispatch(results)

    logger.info("Amizone audit completed successfully.")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(
        description="AmizoneAuditor — Lightweight macOS Portal Automation & Change Detection"
    )
    parser.add_argument(
        "--headed",
        action="store_true",
        help="Run Chromium browser in visible headed mode (default: headless)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Perform crawl and diff analysis, but do not update DB or write to Apple Notes / Notifications",
    )
    parser.add_argument(
        "--no-notes",
        action="store_true",
        help="Suppress Apple Notes report export (macOS notifications will still trigger)",
    )
    parser.add_argument(
        "--debug-selectors",
        action="store_true",
        help="Capture screenshots and log discovered sidebar DOM selectors to help debug Amizone markup updates",
    )
    parser.add_argument(
        "--reset-db",
        action="store_true",
        help="Clear existing database baseline snapshots and start fresh",
    )
    parser.add_argument(
        "--config",
        default="config.yaml",
        help="Path to YAML configuration file (default: config.yaml)",
    )
    parser.add_argument(
        "--home-only",
        action="store_true",
        help="Fast audit: scan only the Amizone Home dashboard (attendance counters & schedule) in ~4s",
    )
    parser.add_argument(
        "--scheduled",
        action="store_true",
        help="Mark run as a launchd calendar trigger (skips closed-lid DarkWake so scan queues until lid open)",
    )
    parser.add_argument(
        "--bot",
        action="store_true",
        help="Run interactive 2-way Telegram assistant bot listener (/now, /predict, /status, /exam)",
    )

    args = parser.parse_args()

    if args.bot:
        from telegram_bot import run_telegram_bot
        run_telegram_bot(config_path=args.config)
        sys.exit(0)

    exit_code = run_audit(
        config_path=args.config,
        headed=args.headed,
        dry_run=args.dry_run,
        no_notes=args.no_notes,
        debug_selectors=args.debug_selectors,
        reset_db=args.reset_db,
        home_only=args.home_only,
        scheduled=args.scheduled,
    )
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
