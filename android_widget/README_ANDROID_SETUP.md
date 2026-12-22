# AmizoneAuditor — Android Widget Setup & Deployment Guide

> **Note:** Your AmizoneAuditor repository is now located at `/Users/aryan/Developer/projects/amizone-auditor`.  
> Re-open `/Users/aryan/Developer/projects/amizone-auditor` as your active workspace in Antigravity so terminal commands and LaunchAgents match the same directory.

---

## Step 1: Verify & Deploy to Render Cloud

Run the local test suite in the new workspace directory and push your changes to `main` so Render (`https://amizoneauditor.onrender.com`) builds and serves the new Android endpoints:

```bash
cd /Users/aryan/Developer/projects/amizone-auditor
/Users/aryan/.amizone-venv/bin/pytest tests/test_auditor.py
```

Once tests pass, commit and push:

```bash
git add cloud_bot.py tests/test_auditor.py android_widget/
git commit -m "feat(android): add /api/widget JSON API, /api/widget/trigger, and installable /widget PWA"
git push origin main
```

Wait ~1–2 minutes for Render to finish deploying. Check `https://amizoneauditor.onrender.com/health` to confirm it is live.

---

## Step 2: Use It on Your Android Phone

You get **two Android interfaces** powered by the exact same `/api/widget` cloud cache (`amizone_secret_2026`):

### Option A — Instant Dark-Mode Widget App (Zero Extra Apps)

Gives you the exact **SVG Circular Rings**, **What-If `+/-` Attendance Simulator**, **Live Exam/Period Hero Banner**, **Portal & Fee Change Alerts**, **`Overview | Timetable | Marks | Exams | Fees`** tabs (with monthly holidays on `Timetable`, dedicated internal marks + grade targets on `Marks`, and fee status/alerts on `Fees`), and **`⚡ Quick Scan` / `🔄 Full Audit`** remote Mac scan buttons.

1. Open **Google Chrome** on your Android phone.
2. Visit:
   ```text
   https://amizoneauditor.onrender.com/widget?secret=amizone_secret_2026
   ```
3. Tap Chrome's **⋮ (3-dot menu)** → **Add to Home screen** → **Install** (not just bookmark, choose *Install app* if prompted).
4. Open **AmizoneAuditor** from your home screen or app drawer — it launches full-screen in dark mode, loads cached data immediately from `localStorage`, and refreshes automatically every 60s.

---

### Option B — Live Home Screen Widget via KWGT (Always Visible Without Opening Anything)

If you want attendance percentages, safe skips, and your next class/exam pinned directly on your Android wallpaper:

1. Install **KWGT Kustom Widget Maker** (Play Store; KWGT Pro is only needed if importing `.kwgt` templates).
2. Long-press your Android home screen → **Widgets** → drag a **KWGT 4×2** (or **4×3**) widget onto your screen.
3. Tap the empty KWGT widget → create a new blank preset.
4. Add **Text**, **Progress**, or **Stack Group** layers using these exact formulas pointing to your Render endpoint:

**Endpoints:**
- **Widget JSON API:** `https://amizoneauditor.onrender.com/api/widget?secret=amizone_secret_2026`
- **Tap-to-Quick-Scan URL:** `https://amizoneauditor.onrender.com/api/widget/trigger?mode=quick&secret=amizone_secret_2026`
- **Tap-to-Full-Audit URL:** `https://amizoneauditor.onrender.com/api/widget/trigger?mode=full&secret=amizone_secret_2026`

**Copy-Paste KWGT Kodes (`courses` are sorted lowest attendance first):**

- **Header Status & Freshness:**
  ```text
  $wg("https://amizoneauditor.onrender.com/api/widget?secret=amizone_secret_2026", json, .status)$ • Synced $wg("https://amizoneauditor.onrender.com/api/widget?secret=amizone_secret_2026", json, .freshness)$
  ```
- **Top Hero Banner (Badge + Title + Room/Venue):**
  ```text
  $wg("https://amizoneauditor.onrender.com/api/widget?secret=amizone_secret_2026", json, .hero.badge)$
  $wg("https://amizoneauditor.onrender.com/api/widget?secret=amizone_secret_2026", json, .hero.title)$
  $wg("https://amizoneauditor.onrender.com/api/widget?secret=amizone_secret_2026", json, .hero.subtitle)$
  ```
- **Lowest Attendance % (for a Circular Progress Ring):**
  ```text
  $wg("https://amizoneauditor.onrender.com/api/widget?secret=amizone_secret_2026", json, .min_pct)$
  ```
- **Per-Course Row 0 (Lowest Course — change `[0]` to `[1]`, `[2]`, `[3]`, `[4]` for others):**
  - Label + % + Safe Skips:
    ```text
    $wg("https://amizoneauditor.onrender.com/api/widget?secret=amizone_secret_2026", json, .courses[0].alias)$  $wg("https://amizoneauditor.onrender.com/api/widget?secret=amizone_secret_2026", json, .courses[0].pct_short)$  ($wg("https://amizoneauditor.onrender.com/api/widget?secret=amizone_secret_2026", json, .courses[0].safe_skips_label)$)
    ```
  - Dynamic Hex Color (`#32C738` green ≥85%, `#FBBF24` yellow ≥78%, `#EF4444` red <78%):
    ```text
    $wg("https://amizoneauditor.onrender.com/api/widget?secret=amizone_secret_2026", json, .courses[0].color_hex)$
    ```

5. **Bind Touch Actions:**
   - Tap on Header / Card → **Open Link** → `https://amizoneauditor.onrender.com/widget?secret=amizone_secret_2026` (opens full interactive rings & What-If simulator).
   - Tap on a **↻ Quick Scan** icon → **Open Link** → `https://amizoneauditor.onrender.com/api/widget/trigger?mode=quick&secret=amizone_secret_2026` (queues/runs a ~4s Mac scan without opening a heavy UI).
6. In **KWGT Settings → Network Refresh**, set refresh cadence to **15 or 30 minutes** (or on screen unlock).

---

## Step 3: Keep Render Free Tier Warm (Optional)

Render's free web service spins down after ~15 minutes of inactivity, which can add a 30–50s cold start the next time KWGT or Chrome requests `/api/widget`.

To keep responses sub-second all day:
- Add a free monitor on **UptimeRobot** or **cron-job.org** pinging:
  `https://amizoneauditor.onrender.com/health`
  every **10–14 minutes** (and set email/push alerts if it returns non-200).
