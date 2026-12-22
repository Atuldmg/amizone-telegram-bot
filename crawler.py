"""Playwright-based crawler for Amizone college portal.

Handles authentication with macOS Keychain credentials, dismisses pop-up
modals, dynamically discovers sidebar navigation items, visits tabs sequentially,
and ensures zero memory leaks by always cleaning up browser resources.
"""

from __future__ import annotations

import logging
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin
import urllib.request
import urllib.error

import yaml

from setup_credentials import get_credentials

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("AmizoneCrawler")


def check_portal_health(portal_url: str = "https://s.amizone.net/", timeout: int = 8) -> Tuple[bool, int, str, float]:
    """Lightweight 2-second HTTP pre-flight check to verify if Amizone is online before launching browser."""
    import ssl
    start_time = time.time()
    try:
        req = urllib.request.Request(
            portal_url,
            headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko)"},
            method="GET",
        )
        ctx = ssl._create_unverified_context()
        with urllib.request.urlopen(req, context=ctx, timeout=timeout) as resp:
            latency = round((time.time() - start_time) * 1000, 1)
            code = resp.status
            if code in (200, 302):
                return True, code, "ONLINE", latency
            else:
                return False, code, f"HTTP_{code}", latency
    except urllib.error.HTTPError as e:
        latency = round((time.time() - start_time) * 1000, 1)
        if e.code in (500, 502, 503, 504, 521, 522, 524):
            return False, e.code, f"SERVER_DOWN_{e.code}", latency
        elif e.code == 403:
            # Cloudflare challenge page is up and reachable
            return True, 403, "CLOUDFLARE_CHALLENGE", latency
        return False, e.code, f"HTTP_ERROR_{e.code}", latency
    except urllib.error.URLError as e:
        latency = round((time.time() - start_time) * 1000, 1)
        return False, 0, f"UNREACHABLE_{type(e.reason).__name__}", latency
    except Exception as e:
        latency = round((time.time() - start_time) * 1000, 1)
        return False, 0, "TIMEOUT_OR_ERROR", latency


class AmizoneCrawler:
    """Robust Playwright crawler for Amizone."""

    def __init__(
        self,
        config_path: str | Path = "config.yaml",
        headed: bool = False,
        debug_selectors: bool = False,
        username: Optional[str] = None,
        password: Optional[str] = None,
    ):
        self.config_path = Path(config_path)
        self.config = self._load_config()
        self.headed = headed
        self.debug_selectors = debug_selectors
        self.override_username = username
        self.override_password = password

        # Portal configs
        portal_cfg = self.config.get("portal", {})
        self.portal_url = portal_cfg.get("url", "https://s.amizone.net/")
        self.login_timeout_ms = portal_cfg.get("login_timeout_ms", 30000)
        self.tab_timeout_ms = portal_cfg.get("tab_timeout_ms", 25000)
        self.settle_ms = portal_cfg.get("page_settle_wait_ms", 1500)

        # Rules & selectors
        self.ignored_tabs = [
            t.lower() for t in self.config.get("rules", {}).get("ignored_tabs", [])
        ]
        self.selectors = self.config.get("selectors", {})

        if self.debug_selectors:
            logger.setLevel(logging.DEBUG)

    def _load_config(self) -> Dict[str, Any]:
        """Load YAML configuration."""
        target = self.config_path
        if not target.exists():
            alt = Path(__file__).resolve().parent / self.config_path
            if alt.exists():
                target = alt

        if not target.exists():
            logger.warning(
                f"Config file '{self.config_path}' not found, using defaults."
            )
            return {}
        with open(target, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}

    def _save_debug_screenshot(self, page: Any, filename: str) -> None:
        """Capture screenshot when debug-selectors is active."""
        if not self.debug_selectors:
            return
        debug_dir = Path("debug_output")
        debug_dir.mkdir(exist_ok=True)
        path = debug_dir / filename
        try:
            page.screenshot(path=str(path), full_page=True)
            logger.info(f"📸 Debug screenshot saved: {path}")
        except Exception as e:
            logger.warning(f"Could not save debug screenshot {filename}: {e}")

    def _dismiss_modals(self, page: Any) -> None:
        """Detect and close any announcement or feedback pop-up modals."""
        logger.info("Checking for announcement/feedback pop-up modals...")

        modal_selectors = self.selectors.get(
            "modal_containers",
            [".modal.show", "#myModal", "#modal-alert", ".modal-dialog", "div[role='dialog']"],
        )
        dismiss_selectors = self.selectors.get(
            "modal_dismiss",
            [
                "button.close",
                ".modal .close",
                "[data-dismiss='modal']",
                "button:has-text('Close')",
                "button:has-text('Dismiss')",
                "button:has-text('Skip')",
                "button:has-text('OK')",
                "a.close",
            ],
        )

        # Wait briefly for modal animations
        page.wait_for_timeout(1000)

        # Try dismissing with configured buttons
        dismissed_any = False
        for selector in dismiss_selectors:
            try:
                elements = page.query_selector_all(selector)
                for el in elements:
                    if el.is_visible():
                        logger.info(f"Dismissing modal using selector: {selector}")
                        el.click(timeout=2000)
                        page.wait_for_timeout(500)
                        dismissed_any = True
            except Exception:
                continue

        # Try pressing Escape key as fallback
        try:
            page.keyboard.press("Escape")
        except Exception:
            pass

        # DOM-level cleanup for stubborn Bootstrap modals/backdrops that block sidebar clicks
        try:
            page.evaluate("""() => {
                document.querySelectorAll('.modal.in, .modal.show, .modal-backdrop').forEach(el => el.remove());
                document.body.classList.remove('modal-open');
                document.body.style.overflow = 'auto';
            }""")
        except Exception:
            pass

        if dismissed_any:
            logger.info("Pop-up modal(s) dismissed.")
        else:
            logger.debug("No blocking modals detected.")

    def _login(self, page: Any) -> None:
        """Log into the Amizone portal using Keychain credentials."""
        user = self.override_username
        pwd = self.override_password

        if not user or not pwd:
            user, pwd = get_credentials(self.override_username)

        if not user or not pwd:
            raise RuntimeError(
                "No Amizone credentials found in macOS Keychain!\n"
                "Please run: python setup_credentials.py"
            )

        logger.info(f"Navigating to Amizone portal: {self.portal_url}")
        page.goto(self.portal_url, timeout=self.login_timeout_ms, wait_until="domcontentloaded")
        try:
            page.wait_for_load_state("networkidle", timeout=5000)
        except Exception:
            page.wait_for_timeout(self.settle_ms)

        self._save_debug_screenshot(page, "01_login_page.png")

        # Check if already authenticated via persistent browser session
        is_authenticated = False
        try:
            curr_url = page.url.lower()
            if "login" not in curr_url and curr_url != self.portal_url.lower() and "s.amizone.net" in curr_url:
                is_authenticated = True
            elif page.query_selector(".sidebar-menu, #cssmenu, .user-profile, a[href*='logout'], a[href*='Logout']"):
                is_authenticated = True
        except Exception:
            page.wait_for_timeout(1500)
            curr_url = page.url.lower()
            if "login" not in curr_url and curr_url != self.portal_url.lower():
                is_authenticated = True

        if is_authenticated:
            logger.info(f"🎉 Already authenticated from persistent session ({page.url})!")
            self._dismiss_modals(page)
            self._save_debug_screenshot(page, "03_post_login_dashboard.png")
            return

        # Selectors for username and password
        user_sel = self.selectors.get("username", "input[name='_UserName']")
        pass_sel = self.selectors.get("password", "input[name='_Password']")
        login_btn_sel = self.selectors.get("login_button", "button[type='submit']")

        logger.info(f"Filling credentials for user: {user[:2]}***{user[-2:] if len(user) > 4 else ''}")

        # Locate username and fill with natural human typing
        page.wait_for_selector(user_sel, timeout=10000)
        page.click(user_sel)
        page.fill(user_sel, user)

        # Locate password and fill
        page.wait_for_selector(pass_sel, timeout=10000)
        page.click(pass_sel)
        page.fill(pass_sel, pwd)

        self._save_debug_screenshot(page, "02_credentials_filled.png")

        # Wait for Cloudflare Turnstile token generation & submit
        logger.info("⏳ Waiting for Cloudflare verification token...")
        start_time = time.time()
        token_detected = False

        while time.time() - start_time < 35:
            try:
                # 1. Check if Cloudflare Turnstile token has been populated
                cf_token = page.evaluate("""() => {
                    const cf = document.querySelector('[name="cf-turnstile-response"]');
                    const rc = document.querySelector('#RecaptchaToken');
                    return (cf && cf.value) || (rc && rc.value) || '';
                }""")

                if cf_token and not token_detected:
                    logger.info("✅ Cloudflare Turnstile token verified!")
                    token_detected = True
                    page.wait_for_timeout(1000)
                    logger.info("Submitting login form with verified Cloudflare token...")
                    try:
                        submit_btn = page.query_selector(login_btn_sel)
                        if submit_btn and submit_btn.is_visible():
                            submit_btn.click(timeout=5000)
                    except Exception as submit_err:
                        logger.debug(f"Auto-submit attempt: {submit_err}")

                # 2. Check if dashboard reached
                curr_url = page.url.lower()
                if (
                    any(term in curr_url for term in ["home", "dashboard", "main", "student"])
                    or ("login" not in curr_url and curr_url != self.portal_url.lower())
                ):
                    logger.info(f"🎉 Logged in! Reached Amizone dashboard: {page.url}")
                    break

                sidebar_el = page.query_selector(".sidebar-menu, #cssmenu, .user-profile, a[href*='logout'], a[href*='Logout']")
                if sidebar_el:
                    logger.info("🎉 Logged in! Reached Amizone dashboard.")
                    break

            except Exception as e:
                logger.debug(f"Transient navigation event: {e}")
                page.wait_for_timeout(1000)
                continue

            page.wait_for_timeout(1000)

        # Wait for dashboard to settle
        page.wait_for_timeout(self.settle_ms)

        # Verify that we actually moved past the login form
        if page.query_selector(user_sel) is not None and not any(term in page.url.lower() for term in ["home", "dashboard"]):
            self._save_debug_screenshot(page, "03_login_failed.png")
            if not token_detected:
                raise RuntimeError(
                    "Cloudflare verification temporarily gated. Audit paused; will auto-retry on next cycle."
                )
            raise RuntimeError(
                "Login was not completed (credentials invalid or portal error)."
            )

        # Dismiss post-login modals
        self._dismiss_modals(page)
        self._save_debug_screenshot(page, "03_post_login_dashboard.png")
        logger.info("Successfully authenticated and reached dashboard.")

    def _discover_tabs(self, page: Any) -> List[Dict[str, str]]:
        """Dynamically discover all navigation tabs in the sidebar/menu."""
        logger.info("Discovering navigation links in sidebar...")
        discovered: List[Dict[str, str]] = []
        seen_names = set()

        sidebar_selectors = self.selectors.get(
            "sidebar_nav",
            [
                "#cssmenu ul li a",
                ".sidebar-nav ul li a",
                "aside.sidebar ul li a",
                ".sidebar-menu li a",
                "nav.sidebar a",
                "#sidebar a",
            ],
        )

        elements = []
        matched_selector = None
        for sel in sidebar_selectors:
            found = page.query_selector_all(sel)
            if found and len(found) > 1:
                elements = found
                matched_selector = sel
                logger.info(f"Found {len(elements)} items with selector: {sel}")
                break

        # Fallback: scan any anchor tag inside nav/aside
        if not elements:
            fallback_sel = "nav a, aside a, .sidebar a"
            elements = page.query_selector_all(fallback_sel)
            matched_selector = fallback_sel
            logger.info(f"Fallback: Found {len(elements)} items with selector: {fallback_sel}")

        base_url = page.url

        for el in elements:
            try:
                text = (el.inner_text() or "").strip()
                # Clean up newlines or badges
                clean_name = re.sub(r"\s+", " ", text.split("\n")[0]).strip()
                href = el.get_attribute("href") or ""

                if not clean_name or len(clean_name) < 2:
                    continue

                # Filter ignored tabs
                if clean_name.lower() in self.ignored_tabs:
                    logger.debug(f"Skipping ignored tab: {clean_name}")
                    continue

                if clean_name in seen_names:
                    continue

                # Check for valid URL or action
                full_url = urljoin(base_url, href) if href and not href.startswith("javascript") and href != "#" else ""

                seen_names.add(clean_name)
                discovered.append({
                    "tab_name": clean_name,
                    "url": full_url,
                    "selector": matched_selector,
                })
            except Exception as e:
                logger.debug(f"Error parsing navigation item: {e}")

        # Prioritize core academic tabs first (Attendance, Exams, Fees, Schedule)
        priority_list = [
            p.lower() for p in self.config.get("rules", {}).get("priority_tabs", [])
        ]

        def get_priority(tab: Dict[str, str]) -> tuple[int, int, str]:
            low_name = tab["tab_name"].lower()
            for idx, p in enumerate(priority_list):
                if p in low_name:
                    return (0, idx, low_name)
            return (1, 999, low_name)

        discovered.sort(key=get_priority)

        # Filter to priority tabs only if configured
        focus_priority_only = self.config.get("rules", {}).get("focus_priority_tabs_only", True)
        if focus_priority_only and priority_list:
            filtered = []
            for p in priority_list:
                for tab in discovered:
                    if p in tab["tab_name"].lower() and tab not in filtered:
                        filtered.append(tab)
            if filtered:
                logger.info(f"Targeting {len(filtered)} focused priority tabs (focus_priority_tabs_only=True):")
                discovered = filtered

        logger.info(f"Final {len(discovered)} tabs to audit:")
        for idx, tab in enumerate(discovered, 1):
            logger.info(f"  {idx}. {tab['tab_name']} ({tab['url'] or 'JS action'})")

        if self.debug_selectors:
            debug_info = Path("debug_output") / "discovered_tabs.txt"
            debug_info.parent.mkdir(exist_ok=True)
            with open(debug_info, "w", encoding="utf-8") as f:
                f.write(f"Matched Selector: {matched_selector}\n\n")
                for tab in discovered:
                    f.write(f"- {tab['tab_name']}: {tab['url']}\n")
            logger.info(f"📝 Discovered tabs written to: {debug_info}")

        return discovered

    def _extract_timetable(self, page: Any) -> Dict[str, Any]:
        """Extract today's and tomorrow's class schedule with exact date and day name."""
        from datetime import datetime, timedelta

        now = datetime.now()
        today_str = now.strftime("%A, %d %b %Y")
        tomorrow_str = (now + timedelta(days=1)).strftime("%A, %d %b %Y")

        schedule = {
            "today": {"date": today_str, "classes": []},
            "tomorrow": {"date": tomorrow_str, "classes": []},
        }

        try:
            # Target the specific My Classes container
            widget = page.query_selector(
                ".my-classes, #my-classes, #myclasses, .panel-body:has(.my-classes), "
                "div.widget-box:has-text('My Classes'), div.col-md-6:has-text('My Classes'), "
                "div.col-sm-6:has-text('My Classes')"
            )

            def clean_class_lines(raw_text: str) -> List[str]:
                if not raw_text or "no events to display" in raw_text.lower():
                    return []
                weekdays = {"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}
                filtered = []
                for line in raw_text.splitlines():
                    l = line.strip()
                    low = l.lower()
                    # Skip header/chrome/date lines, keep actual class entries
                    if (
                        l
                        and len(l) < 90
                        and low not in weekdays
                        and not any(
                            w in low
                            for w in [
                                "my classes",
                                "events to display",
                                "notices",
                                "events",
                                "physiotherapy",
                                "opd",
                                "roster",
                                "happenings",
                                "upcoming",
                                "view",
                                "amity university",
                                "november",
                                "december",
                                "january",
                                "february",
                                "2026",
                                "2027",
                            ]
                        )
                    ):
                        filtered.append(l)
                return filtered

            def _extract_heading_date(raw_text: str) -> str:
                if not raw_text:
                    return ""
                m_dt = re.search(
                    r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4}\b",
                    raw_text,
                    re.IGNORECASE,
                )
                return m_dt.group(0).strip().lower() if m_dt else ""

            if widget:
                today_raw = widget.inner_text() or ""
                today_heading = _extract_heading_date(today_raw)
                schedule["today"]["classes"] = clean_class_lines(today_raw)

                # Click next day button to read tomorrow's schedule, then navigate back to today
                next_btn = widget.query_selector(
                    "button:has-text('▶'), .fc-next-button, i.fa-angle-right, a:has(i.fa-angle-right)"
                )
                if next_btn and next_btn.is_visible():
                    next_btn.click()
                    tomorrow_raw = today_raw
                    for _ in range(4):
                        page.wait_for_timeout(400)
                        tomorrow_raw = widget.inner_text() or ""
                        tom_heading = _extract_heading_date(tomorrow_raw)
                        if (today_heading and tom_heading and tom_heading != today_heading) or (
                            not today_heading and tomorrow_raw != today_raw
                        ):
                            break

                    tom_heading = _extract_heading_date(tomorrow_raw)
                    heading_did_not_advance = bool(today_heading and tom_heading and tom_heading == today_heading)
                    if not heading_did_not_advance:
                        schedule["tomorrow"]["classes"] = clean_class_lines(tomorrow_raw)

                    # Restore widget back to today so subsequent page.content() captures today's dashboard
                    prev_btn = widget.query_selector(
                        "button:has-text('◀'), .fc-prev-button, i.fa-angle-left, a:has(i.fa-angle-left)"
                    )
                    if prev_btn and prev_btn.is_visible():
                        prev_btn.click()
                        if today_heading:
                            for _ in range(4):
                                page.wait_for_timeout(300)
                                if _extract_heading_date(widget.inner_text() or "") == today_heading:
                                    break
                        else:
                            page.wait_for_timeout(400)
            else:
                # Fallback ONLY when widget selector missed (never after next_btn mutated the DOM!)
                body_txt = page.inner_text("body") or ""
                m_blk = re.search(
                    r"My Classes\s*(.*?)\s*(?:My Attendance|Amity Central Library)",
                    body_txt,
                    re.DOTALL | re.IGNORECASE,
                )
                if m_blk:
                    schedule["today"]["classes"] = clean_class_lines(m_blk.group(1))
        except Exception as e:
            logger.debug(f"Timetable widget extraction: {e}")

        return schedule

    def _extract_calendar_events_html(self, page: Any) -> str:
        """Wait for AJAX/FullCalendar events on My Calendar (including iframes) and serialize them."""
        import html as _html

        event_sel = ".fc-event, .fc-list-item, .calendar-event, td.holiday, .holiday-cell"
        # Wait for actual event elements (not empty #calendar / iframe wrappers)
        found_events = False
        for frame in page.frames:
            try:
                frame.wait_for_selector(event_sel, timeout=5000 if frame == page.main_frame else 2500)
                found_events = True
                break
            except Exception:
                continue
        if found_events:
            page.wait_for_timeout(400)

        extract_js = """() => {
            const out = [];
            const pushItem = (title, dateStr, isHol) => {
                if (!title) return;
                const t = String(title).replace(/\\s+/g, ' ').trim();
                if (!t) return;
                const d = dateStr ? String(dateStr).trim() : '';
                out.push({ title: t, date: d, isHoliday: !!isHol });
            };

            // 1. jQuery FullCalendar v2/v3 (commonly used by Amizone ASP.NET MVC)
            try {
                if (window.jQuery) {
                    window.jQuery('.fc, #calendar, [id*="calendar" i], [id*="Calendar"]').each((_, el) => {
                        try {
                            const $el = window.jQuery(el);
                            if (typeof $el.fullCalendar === 'function') {
                                const evs = $el.fullCalendar('clientEvents') || [];
                                evs.forEach(ev => {
                                    let d = '';
                                    if (ev.start) {
                                        if (typeof ev.start.format === 'function') d = ev.start.format('DD/MM/YYYY');
                                        else d = String(ev.start).slice(0, 10);
                                    }
                                    const cls = Array.isArray(ev.className) ? ev.className.join(' ') : String(ev.className || '');
                                    const col = String(ev.color || ev.backgroundColor || '').toLowerCase();
                                    const isHol = /holiday|closed|off|break|vacation|gazetted|restricted|christmas|diwali|holi|eid|republic|independence|gandhi|good friday/i.test((ev.title || '') + ' ' + cls)
                                        || col === 'red' || col === '#ff0000' || col === '#e74c3c' || col === 'green';
                                    pushItem(ev.title, d, isHol);
                                });
                            }
                        } catch (e) {}
                    });
                }
            } catch (e) {}

            // 2. FullCalendar DOM events & list items
            document.querySelectorAll('.fc-event, .fc-list-item, .calendar-event').forEach(el => {
                const titleEl = el.querySelector('.fc-title, .fc-event-title, .fc-list-item-title') || el;
                const t = (titleEl.innerText || el.getAttribute('title') || '').trim();
                const dateAttr = el.getAttribute('data-date')
                    || el.closest('[data-date]')?.getAttribute('data-date')
                    || el.closest('tr')?.querySelector('.fc-list-heading-main, [data-date]')?.getAttribute('data-date')
                    || '';
                const cls = (el.className || '') + ' ' + (el.getAttribute('style') || '');
                const isHol = /holiday|closed|off|break|vacation|gazetted|restricted|christmas|diwali|holi|eid|republic|independence|gandhi|good friday/i.test(t + ' ' + cls);
                pushItem(t, dateAttr, isHol);
            });

            // 3. Day cells with explicit holiday/title tooltips
            document.querySelectorAll('td[data-date][title], .fc-day[data-date][title], td.holiday, .holiday-cell').forEach(el => {
                const t = el.getAttribute('title') || el.innerText || '';
                const d = el.getAttribute('data-date') || '';
                pushItem(t, d, true);
            });

            return out;
        }"""

        lines: List[str] = []
        for frame in page.frames:
            try:
                extracted = frame.evaluate(extract_js)
                for item in extracted or []:
                    title = str(item.get("title") or "").strip()
                    d_str = str(item.get("date") or "").strip()
                    iso_m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", d_str)
                    if iso_m:
                        d_str = f"{iso_m.group(3)}/{iso_m.group(2)}/{iso_m.group(1)}"
                    prefix = "Calendar Holiday:" if item.get("isHoliday") else "Calendar Event:"
                    line = f"{prefix} {title} ({d_str})" if d_str else f"{prefix} {title}"
                    if line not in lines:
                        lines.append(line)
            except Exception as e:
                logger.debug(f"Calendar JS extraction skipped in frame: {e}")

        # 4. Fallback: capture text from any embedded calendar iframes
        try:
            for frame in page.frames[1:]:
                try:
                    ftext = (frame.inner_text("body") or "").strip()
                    for fl in ftext.splitlines():
                        fl_c = fl.strip()
                        if fl_c and fl_c not in lines:
                            lines.append(fl_c)
                except Exception:
                    continue
        except Exception:
            pass

        if not lines:
            return ""
        escaped = "<br/>\n".join(_html.escape(l) for l in lines)
        return f"\n<div id='amizone-calendar-extracted'>\n{escaped}\n</div>\n"

    def _visit_tab(self, page: Any, tab: Dict[str, str]) -> Dict[str, Any]:
        """Visit an individual tab gently with referer preservation and recovery."""
        name = tab["tab_name"]
        url = tab.get("url")
        logger.info(f"Visiting tab: '{name}' (gentle pace)...")

        try:
            # 1. Prefer natural sidebar click so ASP.NET AJAX updates view without full page reload
            clicked = False
            try:
                link_el = page.query_selector(f"#sidebar a:has-text('{name}'), a:has-text('{name}')")
                if link_el and link_el.is_visible():
                    try:
                        link_el.click(timeout=3000)
                        clicked = True
                    except Exception:
                        # Fallback to JS click if a lingering overlay intercepts pointer events
                        page.evaluate("el => el.click()", link_el)
                        clicked = True
            except Exception:
                pass

            # 2. If click was not viable, navigate with proper Referer header
            if not clicked:
                if url and url.startswith("http"):
                    page.goto(
                        url,
                        timeout=self.tab_timeout_ms,
                        referer="https://s.amizone.net/Home",
                        wait_until="domcontentloaded",
                    )
                else:
                    page.click(f"text='{name}'", timeout=self.tab_timeout_ms)

            # Wait gently for content to settle
            page.wait_for_timeout(self.settle_ms)
            self._dismiss_modals(page)

            calendar_extra = self._extract_calendar_events_html(page) if "calendar" in name.lower() else ""
            html = page.content() + calendar_extra
            current_url = page.url

            # Check if tab was unauthorized or session expired
            if "unauthorize" in html.lower() or "unauthorized" in current_url.lower():
                logger.warning(f"⚠️ Tab '{name}' rendered Unauthorized view. Recovering back to Home...")
                page.goto("https://s.amizone.net/Home", timeout=15000, wait_until="domcontentloaded")
                page.wait_for_timeout(2000)
                return {
                    "tab_name": name,
                    "url": current_url,
                    "html": "",
                    "error": "Tab requires elevated permission or threw Unauthorized.",
                }

            if self.debug_selectors:
                slug = re.sub(r"[^a-zA-Z0-9_]", "_", name.lower())
                self._save_debug_screenshot(page, f"tab_{slug}.png")

            return {
                "tab_name": name,
                "url": current_url,
                "html": html,
                "error": None,
            }
        except Exception as e:
            logger.warning(f"⚠️ Error visiting tab '{name}': {e}")
            return {
                "tab_name": name,
                "url": url or "",
                "html": "",
                "error": str(e),
            }

    def crawl_all(self, home_only: bool = False) -> List[Dict[str, Any]]:
        """Main crawler execution.

        Launches Chromium, navigates Amizone, captures all tabs (or Home only if home_only=True),
        and guarantees that browser processes are cleanly terminated in finally block.
        """
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            raise RuntimeError(
                "Playwright is not installed. Please install with: pip install playwright && playwright install chromium"
            )

        results: List[Dict[str, Any]] = []

        logger.info(
            f"Launching browser (home_only={home_only}, headed={self.headed}, debug={self.debug_selectors})..."
        )
        pw = sync_playwright().start()
        context = None
        fallback_profile_dir: Optional[Path] = None
        try:
            profile_dir = Path.home() / ".amizone_browser_profile"
            profile_dir.mkdir(parents=True, exist_ok=True)

            # Clean stale Chromium profile singleton lock files if unowned
            for lock_name in ("SingletonLock", "SingletonSocket", "SingletonCookie"):
                lock_file = profile_dir / lock_name
                try:
                    if lock_file.is_symlink() or lock_file.exists():
                        is_stale = True
                        if lock_file.is_symlink():
                            try:
                                target = os.readlink(str(lock_file))
                                parts = target.split("-")
                                if len(parts) >= 2 and parts[-1].isdigit():
                                    pid = int(parts[-1])
                                    os.kill(pid, 0)
                                    is_stale = False
                            except (OSError, ValueError):
                                is_stale = True
                        if is_stale:
                            lock_file.unlink(missing_ok=True)
                            logger.debug(f"Removed stale Chromium lock file: {lock_name}")
                except Exception as e:
                    logger.debug(f"Could not check lock file {lock_name}: {e}")

            args = [
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-dev-shm-usage",
            ]
            if not self.headed:
                args.append("--window-position=-2400,-2400")

            launch_kwargs = {
                "user_data_dir": str(profile_dir),
                "headless": False,
                "ignore_default_args": ["--enable-automation"],
                "args": args,
                "viewport": {"width": 1280, "height": 900},
            }

            def _try_launch(kwargs):
                try:
                    return pw.chromium.launch_persistent_context(channel="chrome", **kwargs)
                except Exception as chrome_err:
                    if "opening in existing browser session" in str(chrome_err).lower():
                        raise chrome_err
                    logger.debug(f"Chrome channel unavailable ({chrome_err}), falling back to bundled Chromium.")
                    return pw.chromium.launch_persistent_context(**kwargs)

            try:
                context = _try_launch(launch_kwargs)
                logger.info("🌐 Browser session started.")
            except Exception as launch_err:
                if "opening in existing browser session" in str(launch_err).lower():
                    logger.warning("Browser profile locked by concurrent process. Launching with isolated profile fallback...")
                    import tempfile
                    fallback_profile_dir = Path(tempfile.mkdtemp(prefix="amizone_temp_profile_"))
                    fallback_kwargs = dict(launch_kwargs)
                    fallback_kwargs["user_data_dir"] = str(fallback_profile_dir)
                    try:
                        context = pw.chromium.launch_persistent_context(channel="chrome", **fallback_kwargs)
                    except Exception:
                        context = pw.chromium.launch_persistent_context(**fallback_kwargs)
                else:
                    raise launch_err

            page = context.pages[0] if context.pages else context.new_page()

            # Step 1: Login
            self._login(page)

            # Extract dynamic timetable for Today and Tomorrow from dashboard
            schedule_data = self._extract_timetable(page)

            # Step 2: Extract current dashboard page as first tab
            results.append({
                "tab_name": "Home / Dashboard",
                "url": page.url,
                "html": page.content(),
                "schedule": schedule_data,
                "error": None,
            })

            # Quick Home-Only Scan optimization: stop here and skip other tabs
            if home_only:
                logger.info("⚡ Quick scan requested: Home dashboard extracted. Skipping remaining tabs.")
                return results

            # Step 3: Discover sidebar navigation
            tabs = self._discover_tabs(page)

            # Step 4: Visit each tab sequentially
            for tab in tabs:
                if page.is_closed():
                    if context and context.pages and not context.pages[0].is_closed():
                        page = context.pages[0]
                    else:
                        logger.warning("Browser window was closed. Stopping remaining tab crawl.")
                        break

                res = self._visit_tab(page, tab)
                results.append(res)

                # If tab opened popups or auxiliary windows, close them and keep main page active
                if context and len(context.pages) > 1:
                    for extra_page in context.pages[1:]:
                        try:
                            extra_page.close()
                        except Exception:
                            pass

            return results
        finally:
            logger.info("Cleaning up browser instances to free RAM...")
            if context:
                try:
                    context.close()
                except Exception as e:
                    logger.debug(f"Error closing browser context: {e}")
            try:
                pw.stop()
            except Exception as e:
                logger.debug(f"Error stopping playwright: {e}")
            if fallback_profile_dir and fallback_profile_dir.exists():
                try:
                    import shutil
                    shutil.rmtree(str(fallback_profile_dir), ignore_errors=True)
                except Exception:
                    pass
            logger.info("Browser resources successfully released.")


if __name__ == "__main__":
    crawler = AmizoneCrawler(headed=True, debug_selectors=True)
    try:
        tabs_data = crawler.crawl_all()
        print(f"\nCrawled {len(tabs_data)} tabs.")
    except Exception as exc:
        print(f"Crawler error: {exc}", file=sys.stderr)
