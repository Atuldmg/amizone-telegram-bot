# AmizoneAuditor Cleanup & Debloat Audit (2026-12-15)

**Scope:** Phase A read-only audit of `/Users/aryan/Developer/projects/amizone-auditor`. Zero files were deleted, moved, truncated, untracked, committed, or pushed; no LaunchAgents were restarted; no crawls or servers were run; `config.yaml`, Keychain items, Playwright profile, and `amizone_tabs.db` were not modified.

---

## 1. Git Baseline Snapshot

- **Branch & Remote:** `* main [origin/main: ahead 1]` (`cf2bb95`, unpushed `change-alerts` commit; left unpushed).
- **`git status -sb`:**
  ```text
  ## main...origin/main [ahead 1]
   D AmizoneAuditor_Complete_Technical_Manual.pdf
   M docs_build/01_overview.html
   M docs_build/02_build_journey.html
   M docs_build/03_tradeoffs.html
   M docs_build/04_edge_cases.html
   M docs_build/05_api_reference.html
   M docs_build/06_code_deep_dives.html
   M docs_build/07_tests_and_maintenance.html
   M docs_build/full_manual.html
   M docs_build/style.css
   M docs_build/verification_shots/01_cover_preview.png
   M docs_build/verification_shots/02_architecture_preview.png
   M docs_build/verification_shots/03_code_preview.png
   M sync_snapshot.json
  ```
- **`git log --oneline -5`:**
  - `cf2bb95 (HEAD -> main, change-alerts) Typed change events and a clearer Changes card`
  - `2b52e97 (origin/main, origin/HEAD) fix(cloud): add beautifulsoup4 to requirements-cloud.txt for analyzer import`
  - `813d4f8 (timetable-redesign) Add unified schedule clock, live ticking, and scrollable timetable to Cloud PWA`
  - `e784490 Single schedule clock, scrollable timetable, simulation flags`
  - `921413c Guard schedule diff against a missing My Classes widget; upgrade-safety tests`
- **`git worktree list` / `git worktree prune --dry-run`:** Single worktree `/Users/aryan/Developer/projects/amizone-auditor cf2bb95 [main]`; no stale worktree admin entries (`prune` output empty).
- **`git branch -vv` & `git branch --merged main`:** All 4 local feature branches (`change-alerts` `cf2bb95` 2026-12-15, `timetable-redesign` `813d4f8` 2026-12-14, `feat/glass` `71d7c3b` 2026-11-26, `feat/motion` `ad3d8d5` 2026-11-26) are fully merged into `main`. Zero unmerged local branches exist.
- **`git count-objects -vH`:** `count: 451`, `size: 21.31 MiB` (0 packs, 0 garbage). Because every object is unpacked/loose (`21.31 MiB`), packing with `git gc` is estimated to compact `.git` substantially (~50–70% smaller once delta-compressed into a packfile).

---

## 2. Detailed Audit Table

### Group A — SAFE (Caches, leftover temp previews, and generated output that rebuilds automatically)

| item | size or impact | evidence | risk | proposed action |
| :--- | :--- | :--- | :--- | :--- |
| `/tmp/amizone-preview-alerts` | 21 MB | Render previews created during `change-alerts` UI verification; zero runtime/code references. | none | Trash |
| `/tmp/amizone-preview-clock` | 10 MB | Render previews from `timetable-redesign` verification; zero runtime references. | none | Trash |
| `/tmp/amizone-preview` | 5.8 MB | Earlier preview PNGs under `/tmp`; not referenced by code or plists. | none | Trash |
| `/tmp/amizone-preview-alerts-before` & `/tmp/amizone-preview-alerts-after` | 8.0 MB (4.0 MB + 4.0 MB) | Before/after parity PNGs from `change-alerts`. | none | Trash |
| `/tmp/amizone-preview-tabs-before` & `/tmp/amizone-preview-tabs-after` | 7.8 MB (3.9 MB + 3.9 MB) | Before/after parity PNGs from `timetable-redesign`. | none | Trash |
| `/tmp/amizone-fake`, `/tmp/amizone-fake-alerts`, `/tmp/amizone-fake-clock`, `/tmp/amizone-preview-live` | ~24 KB | Fake snapshot fixtures and empty dir under `/tmp`. | none | Trash |
| `/Users/aryan/Developer/projects/amizone-auditor/__pycache__` & `tests/__pycache__` | ~1.7 MB (1.1 MB + 636 KB) | Gitignored bytecode caches; Python recreates them automatically on import/pytest. | none | Trash |
| `/Users/aryan/Developer/projects/amizone-auditor/.pytest_cache` | 28 KB | Gitignored pytest cache; recreated automatically on next `pytest`. | none | Trash |
| `/Users/aryan/Developer/projects/amizone-auditor/.DS_Store`, `tests/.DS_Store`, `menu_bar/.DS_Store` | 28 KB | Gitignored Finder metadata files. | none | Trash |
| `/tmp/com.amizone.bot.stderr.log` | 11 MB (129,866 lines) | Dec 3–Dec 15 log from `com.amizone.bot`; ~124k+ lines of `HTTP Error 409: Conflict` (`getUpdates` vs active webhook). Note: deleting/trashing while daemon holds FD won't free disk until daemon stops; fix root cause or truncate after decision. | low | Config change (fix 409 cause first, then truncate/Trash) |
| `/Users/aryan/Library/Logs/AmizoneBridge_error.log` | 3.2 MB (51,118 lines) | `cloud_bridge.py` stderr logging `[INFO] [Bridge] Heartbeat OK (command: idle)` every ~15 s forever. | low | Config change (rate-limit/quiet idle heartbeat logs, truncate old log) |

### Group B — NEEDS DECISION (Tracked assets, branches, DB growth, dead imports/duplication, Telegram 409)

| item | size or impact | evidence | risk | proposed action |
| :--- | :--- | :--- | :--- | :--- |
| Merged local branches (`feat/glass`, `feat/motion`, `timetable-redesign`, `change-alerts`) | Git refs clutter | `git branch --merged main` lists all 4; commits already reachable on `main`. | none | Config change (`git branch -d` approved refs) |
| Unpacked `.git` loose objects (`21.31 MiB`) | Est. ~10–15 MiB | `git count-objects -vH` shows `451` loose objects, `0` packs. | none | Config change (`git gc --prune=now`) |
| `AmizoneAuditor_Complete_Technical_Manual.pdf` (in `HEAD` Git tree) | 1.91 MB (`2,002,312` B blob in `HEAD`) | Currently marked `D` in user working tree; tracked binary PDF bloats git history on future updates. | low | Untrack (`git rm --cached` / commit user deletion when ready; do not touch working tree now) |
| `docs_build/` (including `verification_shots/` 1.5 MB) | 1.9 MB tracked (currently modified in working tree) | Used only by `docs_build/build_pdf.py` to compile the manual PDF. Not imported or served by `cloud_bot.py`, `render.yaml`, `Procfile`, `main.py`, or Swift. | low | Untrack (`git rm --cached -r docs_build/` later after user commits/saves manual work, or keep outside repo) |
| `sync_snapshot.json` (tracked in git) | 16 KB (plus git churn + real data) | `cloud_bot.py:41,303,1370` reads `SNAPSHOT_PATH = Path("sync_snapshot.json")` at Render cold start before the first `cloud_bridge` POST; keeping a **real** snapshot in git leaks PII and conflicts with live crawls. Note: **working copy is modified & read-only by rules.** | medium | Config change (later replace tracked seed on `main` with a sanitized/empty schema stub `{}` or load via `cloud_bridge` push/env seed, then untrack/ignore real runtime copy) |
| `com.amizone.auditor.plist` & `com.amizone.bridge.plist` (tracked in repo root) | 8.0 KB total | Repo root plists committed before `*.plist` was added to `.gitignore`; hardcode local `/Users/aryan/...` paths while live plists live in `~/Library/LaunchAgents/`. Tracked copies do not drive `launchd`. | low | Untrack (`git rm --cached` or rename to `*.plist.example` without username paths) |
| `Telegram 409 Conflict` (`com.amizone.bot` vs Render `cloud_bot.py` webhook) | 11 MB log + continuous polling churn (~11.5k errors/24h) | See Section 5 below: `telegram_bot.py` (`com.amizone.bot`) polls `getUpdates` (`telegram_bot.py:968`) while Render `cloud_bot.py` registers `/setWebhook` (`cloud_bot.py:1279`) on the same token. Every poll fails with `409 Conflict` and `telegram_bot.py` processes zero updates while webhook is active. | medium | Config change (recommend Option **(b)** or **(a)** — see Section 5) |
| Unused imports: `typing.Tuple` (`analyzer.py:15`) & `PlainTextResponse` (`cloud_bot.py:26`) | ~2 lines, negligible RAM | AST + repo-wide regex confirms zero references outside their import lines (`Tuple` was left behind; `PlainTextResponse` unused). | none | Code removal |
| Duplicated bot helpers (`telegram_bot.py` vs `cloud_bot.py` vs `notifier.py`) | ~1,000+ lines duplicated | Identical command handlers (`handle_status`, `handle_predict`, `handle_targets`, `handle_exam`, `handle_schedule`, `handle_fees`, `handle_sync`, `handle_quick`, `handle_now`, `handle_help`) plus helpers (`format_clean_venue`, `format_time_12h`, `get_cache_freshness`, `compute_safe_skips`) live separately in `telegram_bot.py` and `cloud_bot.py`/`notifier.py`. | medium | Keep for now (or extract shared `bot_helpers.py` only if `telegram_bot.py` is kept alive; if Option (a) retires `telegram_bot.py` polling, keep legacy module or slim it separately) |
| Unused dependency `pypdf==7.1.1` in `/Users/aryan/.amizone-venv` | 4.2 MB in venv | Zero imports in any repo `.py` or test file (`pip list` shows `pypdf 7.1.1`; likely leftover from PDF verification). Not in `requirements*.txt`. | none | Keep or uninstall (`pip uninstall pypdf` only if approved; outside repo) |
| `amizone_tabs.db` stale rows & missing retention (`tabs`: 53 rows / 986k chars, `seen_alerts`: 100 rows, `courses`: 14 rows, `119` free pages) | ~2.1 MB total w/ WAL (`30%` fragmented pages) | Nov 23 legacy/sidebar tabs (`Summer Sem`, `Reg. Course`, `Examination` = 115,763 chars each) stay in `tabs` despite not being in `config.yaml`; `seen_alerts` has no TTL cleanup; `courses` never prunes dropped courses; `cloud_bridge` logs idle heartbeat every 15s (`3.2 MB` log). **Live DB untouched.** | medium | Code removal / retention rule (in future phase: prune `tabs`/`seen_alerts` >30–90d, quiet `cloud_bridge` idle heartbeat logging) |
| `crawler.py:850,852` (`__main__` `print()`), `notifier.py:827` (`print(plaintext)`), `setup_credentials.py` CLI `print()`s | ~24 `print` calls | All `print` calls are intentional CLI/interactive output (`notifier.dispatch` prints briefing to stdout; `setup_credentials.py` is interactive CLI; `crawler.py` `__main__` manual test). `AmizoneMenuBar.swift` `print()` lines are only for `--selftest-clock` and `--render-preview`. | none | Keep |

### Group C — KEEP (Essential code, assets, deploy configs, runtime state, and documented flags)

| item | size or impact | evidence | risk | proposed action |
| :--- | :--- | :--- | :--- | :--- |
| Core Python modules (`main.py`, `crawler.py`, `analyzer.py`, `notifier.py`, `db.py`, `setup_credentials.py`, `cloud_bridge.py`, `cloud_bot.py`, `telegram_bot.py`) | 528 KB | All symbols verified via AST + cross-repo grep (`0` unused top-level/class defs or constants found). Wait on decision for `telegram_bot.py` polling only. | high | Keep |
| `menu_bar/AmizoneMenuBar.swift` + built `menu_bar/AmizoneMenuBar.app` | 252 KB source + 4.6 MB bundle | Active menu bar binary invoked directly by `~/Library/LaunchAgents/com.amizone.menubar.plist`. All CLI/demo/preview/test flags (`--demo-*`, `--render-preview`, `--snapshot`, `-selftest-clock`, `--project-dir`, `--scheme`, `--wallpaper`, `--reduce-transparency`, `-now`, `-demo-many-classes`, `-demo-scroll`, `-home-only`) are documented or actively used. | high | Keep |
| `android_widget/` (`apple-touch-icon.png`, `icon-192.png`, `icon-512.png`, `icon-maskable-512.png`, README) | 556 KB | Served directly by `cloud_bot.py:2136` (`get_widget_icon`) and tested by `test_android_widget_manifest_and_png_icons`. | high | Keep |
| `render.yaml`, `Procfile`, `requirements.txt`, `requirements-cloud.txt` | 16 KB | Render deployment uses `render.yaml` (`pip install -r requirements-cloud.txt`, `uvicorn cloud_bot:app`). Every listed package (`playwright`, `beautifulsoup4`, `pyyaml`, `keyring`, `pytest`, `fastapi`, `uvicorn`, `pynacl`, `cryptography`) is imported/executed by app, server, or tests. | high | Keep |
| `config.yaml`, `amizone_tabs.db*`, `.crawl.lock`, `dashboard.html`, `sync_snapshot.json` (working file) | 2.1 MB+ | Active runtime credentials/DB/snapshot state used by crawls, `com.amizone.menubar`, and `cloud_bridge`. | high | Keep |
| `tests/` (`test_auditor.py`, `test_change_events.py`, `tests/fixtures/*.html`) | 812 KB | 95 passing pytest assertions protecting core & UI contracts. | high | Keep |
| `~/Library/LaunchAgents/com.amizone.*.plist` & `~/Library/Logs/AmizoneAuditor*.log` | ~444 KB logs | All 4 plists (`auditor`, `bot`, `bridge`, `menubar`) point to valid existing scripts and paths (`WorkingDirectory` and Python venv exist). Notice `StandardOutPath` `/tmp/com.amizone.bot.stdout.log` simply hasn't been created (bot logs to stderr). | high | Keep (`bot` plist depends on Telegram 409 decision below) |

---

## 3. Reclaimable Disk Space Summary

- **Immediately SAFE Trash targets (caches + `/tmp/amizone-*` previews):**
  - `/tmp/amizone-*` preview & fake dirs: **~52.6 MB** (`21M + 10M + 5.8M + 8.0M + 7.8M + ~24K`)
  - Repo `__pycache__` + `.pytest_cache` + `.DS_Store`: **~1.8 MB**
  - **SAFE subtotal:** **~54.4 MB**
- **Additional space gated on NEEDS DECISION items:**
  - `/tmp/com.amizone.bot.stderr.log` (once 409 stopped/rotated): **11.0 MB**
  - `~/Library/Logs/AmizoneBridge_error.log` (after quieting idle heartbeat): **3.2 MB**
  - `git gc` loose-object packing (estimate): **~10–15 MB** inside `.git`
  - Uninstalling unused `pypdf` in `~/.amizone-venv`: **4.2 MB**
  - Untracking `docs_build/` + manual PDF (removes from future checkouts/Render clones, not local editing): **~3.8 MB**
  - **Total potential space freed (SAFE + approved cleanups):** **~86–92 MB** (mostly `/tmp` previews + `.log` bloat + `.git` packing).

---

## 4. Database Bloat & Retention Findings (`amizone_tabs.db`, Read-Only)

- File footprint: `1,626 KB` main DB (`397` pages × `4096` B, **`119` free pages = ~30% internal fragmentation**), ~`2.1 MB` including WAL files.
- Table row counts: `tabs` (`53`), `seen_alerts` (`100`), `courses` (`14`), `bot_state` (`5`), `sqlite_sequence` (`1`).
- Unbounded growth paths found in [db.py](file:///Users/aryan/Developer/projects/amizone-auditor/db.py#L33-L283):
  1. `tabs` holds **986,422 chars** across 53 rows, including stale Nov 23 tabs (`Summer Sem`, `Reg. Course`, `Examination` = `115,763` chars each) that were captured once and never removed.
  2. `seen_alerts` inserts forever without TTL pruning (`last_seen` updated on repeat, never purged).
  3. `courses` upserts by `course_code` without pruning prior-semester courses.
- **Proposed future fix:** Add a scheduled retention pass (prune `tabs` not checked in >30 days that aren't active config targets, purge `seen_alerts` >90 days old, periodic incremental/offline `VACUUM` only on explicit maintenance). Not run in Phase A.

---

## 5. LaunchAgents & Telegram `409 Conflict` Analysis

| LaunchAgent Label | Target Script / Binary | Current Role & Status |
| :--- | :--- | :--- |
| `com.amizone.auditor` | `main.py --scheduled` | Scheduled 12 AM / 6 AM / 12 PM / 6 PM crawls; valid paths; healthy. |
| `com.amizone.bridge` | `cloud_bridge.py` | Heartbeats Render + executes remote `/quick`/`/now` scans locally; valid paths; healthy (noisy idle logs: 51,118 lines / 3.2 MB). |
| `com.amizone.menubar` | `menu_bar/AmizoneMenuBar.app/... --project-dir ...` | macOS glass menu bar popover; valid paths; running (`pid = 13539`). |
| `com.amizone.bot` | `telegram_bot.py` | Polls Telegram `/getUpdates` every few seconds against the same bot token used by Render's webhook -> **failing continuously with `409 Conflict`**. |

### `telegram_bot.py` (`com.amizone.bot`) vs `cloud_bot.py` + `cloud_bridge.py`
- **Commands:** All 10 Telegram command families in `telegram_bot.py` (`/start`/`/help`, `/status`/`/courses`, `/schedule`/`/timetable`/`/today`/`/tomorrow`/`/classes`, `/fees`/`/fee`/`/dues`/`/bill`/`/payment`, `/predict`/`/sim`/`/skip`, `/exam`/`/exams`/`/datesheet`/`/venue`/`/seating`, `/targets`/`/target`/`/grade`/`/grades`, `/sync`, `/quick`/`/home`/`/fast`, `/now`/`/crawl`/`/full`) are **already implemented** in `cloud_bot.py` (which also adds `/health` and Discord slash commands).
- **Local DB & local crawl:** `telegram_bot.py` reads `amizone_tabs.db` and spawns `main.py` locally, **whereas** `cloud_bot.py` serves Render's cached `sync_snapshot.json` 24/7 (even when the Mac is asleep) and queues `/quick`/`/now` crawls onto `cloud_bridge.py` (`com.amizone.bridge`) when the Mac is awake. Neither bot sends macOS Notification Center alerts (`notifier.py` handles those during `main.py`).
- **Options:**
  - **(a) Turn the local poller off (`launchctl unload ~/Library/LaunchAgents/com.amizone.bot.plist`):** Stops `409 Conflict` retries and log growth permanently, frees ~22.6 MB idle RAM, relies 100% on Render's `/telegram/webhook` + `cloud_bridge.py` for `/quick`/`/now`. Consequence: if Render has an outage or you intentionally delete the Telegram webhook to use local-only mode, Telegram commands won't answer until you reload `com.amizone.bot`.
  - **(b) Make `telegram_bot.py` skip polling when a Telegram webhook is configured (call `getWebhookInfo` at startup/backoff):** *(Recommended if keeping fallback)* Checks Telegram `getWebhookInfo`; if `url` is non-empty, sleeps cleanly for 5–15 min (or exits cleanly unless `-D`/RunAtLoad loops safely) with zero `409` spam. Consequence: automatic fallback if webhook is ever removed, zero `409` errors while webhook is active, minimal code diff.
  - **(c) Keep it as-is:** Leaves continuous ~11.5k/day `409 Conflict` errors filling `/tmp/com.amizone.bot.stderr.log` (~1 MB/day) and wastes CPU/network polling that Telegram rejects.

---

## 6. Phase B & Phase C Execution Log (2026-12-15)

### Approved Trash Removals (moved one item at a time via `/usr/bin/trash`)
- `/tmp/amizone-fake` (`4.0K`), `/tmp/amizone-fake-alerts` (`20K`), `/tmp/amizone-fake-clock` (`0B`)
- `/tmp/amizone-preview` (`5.8M`), `/tmp/amizone-preview-alerts` (`21M`), `/tmp/amizone-preview-alerts-after` (`4.0M`), `/tmp/amizone-preview-alerts-before` (`4.0M`)
- `/tmp/amizone-preview-clock` (`10M`), `/tmp/amizone-preview-live` (`0B`), `/tmp/amizone-preview-tabs-after` (`3.9M`), `/tmp/amizone-preview-tabs-before` (`3.9M`)
- `__pycache__` (`1.1M`), `tests/__pycache__` (`636K`), `.pytest_cache` (`28K`)
- `.DS_Store` (`12K`), `tests/.DS_Store` (`8.0K`), `menu_bar/.DS_Store` (`8.0K`)

### Telegram `409 Conflict` Resolution — Option (a)
- Confirmed read-only: `telegram_bot.py` only uses `Notifier.compute_safe_skips` static math and sends no scheduled briefings, crawl alerts, or macOS notifications (`main.py` -> `notifier.py` handles all scheduled/crawl alerts).
- Executed `launchctl bootout gui/$(id -u)/com.amizone.bot` and `launchctl disable gui/$(id -u)/com.amizone.bot` at `21:09:00` (`129,966` lines in `/tmp/com.amizone.bot.stderr.log`).
- Re-checked at `21:11:28` (>2 minutes later): line count remained `129,966` (**0 new `409 Conflict` lines**). Truncated log with `: > /tmp/com.amizone.bot.stderr.log` (`0B`, `0` lines).
- Kept `~/Library/LaunchAgents/com.amizone.bot.plist` and `telegram_bot.py` untouched.
- **Undo commands (if ever reverting):**
  ```bash
  launchctl enable gui/$(id -u)/com.amizone.bot
  launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.amizone.bot.plist
  ```
- **Current `launchctl list | grep -i amizone`:**
  ```text
  13539	-15	com.amizone.menubar
  -	0	com.amizone.auditor
  967	0	com.amizone.bridge
  ```
  *(Note: `com.amizone.bot` removed; `menubar` `13539` and `bridge` `967` unchanged.)*

### Worktree Code & Bridge Log Throttling (`../amizone-auditor-debloat`, branch `debloat`)
- Removed unused `typing.Tuple` in `analyzer.py:15` and `PlainTextResponse` in `cloud_bot.py:26`.
- Added `HeartbeatLogState` + `format_heartbeat_log()` in `cloud_bridge.py`: logs only on connection transitions (`Heartbeat connected`), command changes (`Heartbeat OK (command: ...)`), errors unconditionally, and once per hour while idle (`Heartbeat still idle`). Polling interval (`15s`), endpoints, and command handling are unchanged.
- Added fake-data unit test `tests/test_cloud_bridge_log_throttle.py` (`test_heartbeat_log_throttles_idle_and_logs_transitions`).
- `menu_bar/AmizoneMenuBar.swift` unchanged (`0` diff lines; Swift build and popover previews skipped).
- **Verification in worktree (`../amizone-auditor-debloat`):**
  - `pytest tests/ -q`: **96 passed in 1.84s**, `0` failures, `0` warnings.
  - `python -m py_compile cloud_bridge.py analyzer.py cloud_bot.py`: passed (`0` errors).
  - `git diff --stat`: `analyzer.py` (`2 +-`), `cloud_bot.py` (`2 +-`), `cloud_bridge.py` (`51 +`), `3 files changed, 52 insertions(+), 3 deletions(-)` + untracked `tests/test_cloud_bridge_log_throttle.py`.

### Merged Branch Deletions & `git gc`
- Checked `git branch --merged main` and deleted via `git branch -d` (restorable via recorded tip hashes):
  - `feat/glass`: `71d7c3b9a426f962832fadd396ab4c5f25e02c9d`
  - `feat/motion`: `ad3d8d5e9e02b622f30fd88bf01f8bfc3e8baf5`
  - `timetable-redesign`: `813d4f85faabc6286e2fb0a25c84953173375103`
  - `change-alerts`: `cf2bb95c2493f9485149e5570cd38579bcc57968`
- **`git count-objects -vH` Before → After `git gc`:**
  - Before: `count: 451`, `size: 21.31 MiB`, `in-pack: 0`, `packs: 0`, `size-pack: 0 bytes`
  - After: `count: 0`, `size: 0 bytes`, `in-pack: 447`, `packs: 1`, `size-pack: 7.98 MiB` (**~13.33 MiB** freed in `.git`)

### Space Freed Summary
- Main repo (`du -sh`): **33M → 18M** (**~15 MB** freed via `.git` packing + repo caches Trash).
- `/tmp`: **~52.6 MB** preview/fake dirs Trashed (`0` remaining) + **11 MB** `com.amizone.bot.stderr.log` truncated (`~63.6 MB` freed in `/tmp`).
- **Total space freed:** **~78.6 MB** (plus future log growth halted by stopping 409 retries and throttling idle bridge heartbeats).

### Git Status Snapshot (`git status --short`, 0 commits, 0 pushes)
- **Main repo (`/Users/aryan/Developer/projects/amizone-auditor`):**
  ```text
   D AmizoneAuditor_Complete_Technical_Manual.pdf
   M docs_build/01_overview.html
   ... (12 docs_build/ entries unchanged)
   M sync_snapshot.json
  ?? docs/
  ```
- **Worktree (`/Users/aryan/Developer/projects/amizone-auditor-debloat`):**
  ```text
   M analyzer.py
   M cloud_bot.py
   M cloud_bridge.py
  ?? tests/test_cloud_bridge_log_throttle.py
  ```

### NOT APPROVED Items (Left As-Is for Later)
- Duplicated bot helpers across `telegram_bot.py` / `cloud_bot.py` / `notifier.py` and retiring `telegram_bot.py`
- Untracking `AmizoneAuditor_Complete_Technical_Manual.pdf` and `docs_build/`
- Replacing tracked `sync_snapshot.json` seed / untracking root `com.amizone.*.plist` files
- Uninstalling `pypdf` (`4.2 MB`) from `~/.amizone-venv`
- `amizone_tabs.db` retention pruning and offline `VACUUM`
- Truncating `~/Library/Logs/AmizoneBridge_error.log` (deferred until merge/bridge restart)

