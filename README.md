# 🤖 AmizoneAuditor — Telegram Bot & macOS Portal Monitor

An automated macOS Python assistant that monitors your **Amizone** student portal ([s.amizone.net](https://s.amizone.net/)), tracks attendance and academic updates using SHA-256 diffing, and delivers instant alerts and interactive commands directly through a **two-way Telegram Bot**.

- **Zero plaintext passwords** — credentials live in **macOS Keychain** via `keyring`.
- **Two-way Telegram Bot** — check status, simulate skips, view exams/timetable/fees, and trigger live crawls from your phone.
- **On-demand & scheduled** — runs lightweight headless Playwright crawls on `launchd` (4×/day) or whenever you send `/now` or `/quick`.
- **SQLite change detection** — tracks tab snapshots, course attendance, seen alerts, and bot state locally in `amizone_tabs.db`.

---

## 🏗️ Architecture & Flowchart

```mermaid
flowchart TD
    User(["📱 Student (Telegram)"])
    TG["Telegram Bot API"]
    Bot["telegram_bot.py\n(Long-polling listener)"]
    Cron["macOS launchd\n(12 AM / 6 AM / 12 PM / 6 PM)"]
    Main["main.py\n(ProcessLock + Health Check)"]
    Keychain[("macOS Keychain\n(keyring)")]
    Crawler["crawler.py\n(Playwright + Chrome)"]
    Portal["Amizone Portal\n(s.amizone.net)"]
    Analyzer["analyzer.py\n(SHA-256 Diff & Triage)"]
    DB[("SQLite\namizone_tabs.db")]
    Notifier["notifier.py\n(Telegram Alerts)"]

    User <-->|"/status, /predict, /exam,\n/schedule, /fees, /now"| TG
    TG <-->|"getUpdates / sendMessage"| Bot
    Bot -->|"Read cached state"| DB
    Bot -->|"/now or /quick"| Main
    Cron -->|"--scheduled"| Main
    Main -->|"Verify connectivity"| Portal
    Main --> Crawler
    Crawler -->|"Fetch credentials"| Keychain
    Crawler <-->|"Headless crawl\n& modal dismissal"| Portal
    Crawler --> Analyzer
    Analyzer <-->|"Compare & store snapshots"| DB
    Analyzer --> Notifier
    Notifier -->|"Push dashboard &\nchange alerts"| TG
    TG --> User
```

---

## ✨ Key Features

| Feature | Description |
|---|---|
| **Interactive Telegram Bot** | Long-polling assistant with inline buttons for `/status`, `/predict`, `/exam`, `/targets`, `/schedule`, `/fees`, `/quick`, `/now`, and `/help`. |
| **Attendance & Skip Simulator** | Tracks per-subject attendance against your configured threshold (default `78%`) and simulates how many classes you can safely skip. |
| **Change Detection** | Computes SHA-256 hashes and line-level diffs (`difflib`) across portal tabs to avoid duplicate noise. |
| **Exam, Fee & Timetable Parsing** | Surfaces upcoming exam countdowns, venues/gates, grade targets, class schedules, and fee dues. |
| **macOS Keychain Security** | Stores Amizone enrollment ID and password in encrypted macOS Keychain via `setup_credentials.py`. |
| **Background Scheduling** | Uses `launchd` agents (`com.amizone.bot.plist` & `com.amizone.auditor.plist`) with lid-closed DarkWake deferral. |
| **Graceful Health Checks** | Probes portal availability before launching Chromium and backs off cleanly if Amizone is down. |

---

## 💬 Telegram Bot Commands

| Command | Action |
|---|---|
| `/status` | Show cached attendance dashboard for all courses |
| `/predict <course> <skips>` | Simulate attendance percentage after skipping classes |
| `/exam` | View upcoming exam schedule, countdowns, and seating |
| `/targets` | Show target marks needed for desired grades |
| `/schedule` | View today's / upcoming timetable |
| `/fees` | Check pending fee details and alerts |
| `/quick` | Run a fast Home-dashboard-only crawl (~4s) |
| `/now` | Trigger a full background portal crawl (~15s) |
| `/sync` | View last sync summary from local cache |
| `/help` | List all available commands and quick buttons |

---

## 📁 Project Structure

```text
AmizoneAuditor/
├── config.example.yaml       # Safe template for Telegram token, chat ID & rules
├── setup_credentials.py      # Interactive macOS Keychain credential manager
├── main.py                   # CLI entry point (crawl → diff → analyze → notify)
├── crawler.py                # Playwright Chromium/Chrome crawler & modal dismisser
├── analyzer.py               # Diff engine, attendance math & triage rules
├── db.py                     # SQLite snapshot & bot state storage
├── notifier.py               # Telegram & macOS notification dispatcher
├── telegram_bot.py           # Interactive two-way Telegram bot listener
├── requirements.txt          # Local Python dependencies
└── tests/                    # Pytest unit & integration test suite
```

---

## 🚀 Quick Start (macOS)

### 1. Create a virtual environment & install dependencies

```bash
python3 -m venv ~/.amizone-venv
~/.amizone-venv/bin/pip install -r requirements.txt
```

If Google Chrome is not installed, also install Playwright's bundled Chromium:

```bash
~/.amizone-venv/bin/playwright install chromium
```

### 2. Create your `config.yaml`

Copy [config.example.yaml](config.example.yaml) to `config.yaml` and fill in your Telegram Bot Token (from **@BotFather**) and your numeric Telegram Chat ID (from **@userinfobot**):

```bash
cp config.example.yaml config.yaml
```

```yaml
notifications:
  telegram:
    enabled: true
    bot_token: "YOUR_TELEGRAM_BOT_TOKEN"
    chat_id: "YOUR_TELEGRAM_CHAT_ID"
```

> `config.yaml`, `*.db`, `*.plist`, `sync_snapshot.json`, and `dashboard.html` are gitignored so your credentials and personal academic data never get committed.

### 3. Store your Amizone credentials in macOS Keychain

```bash
~/.amizone-venv/bin/python3 setup_credentials.py
```

Useful helpers:

```bash
~/.amizone-venv/bin/python3 setup_credentials.py --check
~/.amizone-venv/bin/python3 setup_credentials.py --delete
```

### 4. Test run

```bash
~/.amizone-venv/bin/python3 main.py --headed
~/.amizone-venv/bin/python3 telegram_bot.py
```

---

## ⚙️ CLI Flags (`main.py`)

| Flag | Description |
|---|---|
| `--headed` | Run browser visibly for login/debugging |
| `--dry-run` | Run crawl and analysis without writing to DB or sending alerts |
| `--home-only` | Fast scan of the Home dashboard only |
| `--scheduled` | Scheduled mode (defers when MacBook lid is closed) |
| `--no-notes` | Skip Apple Notes output |
| `--debug-selectors` | Save screenshots to `debug_output/` for selector debugging |
| `--reset-db` | Clear saved snapshots before scanning |
| `--config <path>` | Path to a custom YAML config file |

---

## ⏰ Auto-Start with macOS `launchd`

Create `~/Library/LaunchAgents/com.amizone.bot.plist` (keeps the Telegram bot alive) and `~/Library/LaunchAgents/com.amizone.auditor.plist` (runs `main.py --scheduled` at 00:00, 06:00, 12:00, and 18:00), then load them:

```bash
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.amizone.bot.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.amizone.auditor.plist
launchctl list | grep amizone
```

Check logs:

```bash
tail -n 30 ~/Library/Logs/AmizoneBot_error.log
tail -n 30 ~/Library/Logs/AmizoneAuditor_error.log
```

---

## 🧪 Running Tests

```bash
~/.amizone-venv/bin/pytest -q tests -k "not cloud_bot and not widget"
```

---

## 🔐 Privacy & Security Notes

- Never commit `config.yaml`, `*.db`, `*.plist`, or `sync_snapshot.json`.
- If you ever accidentally share your Telegram bot token, revoke and regenerate it immediately in **@BotFather** (`/revoke`).
- Credentials are never printed or written to disk in plaintext — they are read directly from macOS Keychain (or `AMIZONE_USERNAME` / `AMIZONE_PASSWORD` environment variables if set).

---

## 🙏 Disclaimer

This is an unofficial personal automation utility for students and is not affiliated with or endorsed by Amity University / Amizone.
# amizone-telegram-bot
# amizone-telegram-bot
