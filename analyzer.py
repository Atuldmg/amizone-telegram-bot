"""Per-tab diff and triage engine for AmizoneAuditor.

Strips scripts/styles via BeautifulSoup4, hashes visible text using SHA-256,
computes line-level diffs via difflib, and applies deterministic triage rules
for Attendance, Examinations, Fees, and urgent portal announcements.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import difflib
import hashlib
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from bs4 import BeautifulSoup


@dataclass
class ExamRecord:
    """Represents an upcoming or completed university examination."""

    code: str
    title: str
    date: str
    time: str
    mode: str
    days_until: int
    status: str
    is_next: bool = False
    seating: Optional[str] = None


@dataclass
class CourseRecord:
    """Represents academic course status, attendance, and internal marks."""

    code: str
    name: str
    attended: int = 0
    total: int = 0
    percentage: float = 0.0
    internal_marks: Optional[float] = None
    internal_max: Optional[float] = None
    prev_attended: Optional[int] = None
    prev_total: Optional[int] = None
    prev_percentage: Optional[float] = None
    prev_internal_marks: Optional[float] = None

    def calculate_targets(self) -> Dict[str, Optional[float]]:
        """Calculate required external end-term examination marks to achieve A+, A, or B+."""
        if self.internal_marks is None or self.internal_max is None or self.internal_max <= 0:
            return {}
        # At Amity, total course grade is out of 100. External weight = 100 - internal_max
        ext_max = 100.0 - self.internal_max
        if ext_max <= 0:
            return {}
        targets: Dict[str, Optional[float]] = {}
        for grade, threshold in [("A+", 90.0), ("A", 80.0), ("B+", 70.0)]:
            needed = threshold - self.internal_marks
            if needed <= 0:
                targets[grade] = 0.0  # Already guaranteed from internal marks alone
            elif needed > ext_max:
                targets[grade] = None  # Not reachable even with 100% on external
            else:
                targets[grade] = round(needed, 1)
        return targets


@dataclass
class HolidayRecord:
    """Represents an upcoming holiday, vacation, or campus off day."""

    name: str
    date_str: str
    is_current_month: bool = True


@dataclass
class TabAuditResult:
    """Represents the audit outcome for a single Amizone portal tab."""

    tab_name: str
    url: str
    status: str  # "UNCHANGED", "CHANGED", "FIRST_RUN", "ERROR"
    content_hash: str
    previous_hash: Optional[str] = None
    clean_text: str = ""
    new_lines: List[str] = field(default_factory=list)
    attention_items: List[str] = field(default_factory=list)
    courses: List[CourseRecord] = field(default_factory=list)
    exams: List[ExamRecord] = field(default_factory=list)
    holidays: List[HolidayRecord] = field(default_factory=list)
    faculty: List[Dict[str, str]] = field(default_factory=list)
    schedule: Dict[str, Any] = field(default_factory=dict)
    suppress_in_report: bool = False
    is_urgent: bool = False
    error: Optional[str] = None
    previous_text: str = ""


_TIME_RANGE_RE = re.compile(
    r"^\s*(\d{1,2}:\d{2}(?:\s*(?:AM|PM))?)\s*[-–to]+\s*(\d{1,2}:\d{2}(?:\s*(?:AM|PM))?)(?:\s+(.*))?$",
    re.IGNORECASE,
)
_SINGLE_TIME_RE = re.compile(
    r"^\s*(\d{1,2}:\d{2}(?:\s*(?:AM|PM))?)\s+(.*)$",
    re.IGNORECASE,
)
_GROUP_LINE_RE = re.compile(r"^\s*(?:Group\s*/\s*Sec|Group)\s*[-:]\s*(.+)$", re.IGNORECASE)
_FACULTY_ID_RE = re.compile(r"^\s*(?:Faculty\s*[:\-]\s*)?(.+?)\s*\((\d{3,})\)\s*$", re.IGNORECASE)
_FACULTY_PREFIX_RE = re.compile(r"^\s*(?:Faculty\s*[:\-]\s*|((?:Dr|Prof|Mr|Ms|Mrs)\.?\s+.+))$", re.IGNORECASE)
_ROOM_LINE_RE = re.compile(
    r"^\s*(?:Room(?:\s*No)?\s*[:\-]?\s*[A-Za-z0-9\-]+|[A-Z]{1,3}\d{0,2}\s*-\s*[A-Za-z0-9\-]+|(?:Lab|LT|Hall|Block)\s*[-:]?\s*[A-Za-z0-9\-]+)\s*$",
    re.IGNORECASE,
)
_INLINE_ROOM_RE = re.compile(
    r"[<(]\s*(?:Room|Lab|LT|Hall)[^)>]*[>)]|\(\s*[A-Z]\d[\-\s]\d{2,4}[^)]*\)",
    re.IGNORECASE,
)
_COURSE_CODE_SPLIT_RE = re.compile(r"^\s*([A-Z]{2,6}\d{2,4}[A-Z]?)\s*[-–:]\s*(.+)$")
_COURSE_CODE_ANY_RE = re.compile(r"\b([A-Z]{2,6}\d{2,4}[A-Z]?)\b")


def group_schedule_items(
    entries: Optional[List[Any]],
    aliases: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """Group flat Amizone timetable lines (or dict items) into one structured object per class."""
    if not entries:
        return []
    alias_map = aliases or {}
    grouped: List[Dict[str, Any]] = []
    current: Optional[Dict[str, Any]] = None

    def _new_item(
        start: Optional[str] = None,
        end: Optional[str] = None,
        course_code: Optional[str] = None,
        title: str = "",
        room: Optional[str] = None,
        faculty_name: Optional[str] = None,
        faculty_id: Optional[str] = None,
        group: Optional[str] = None,
        raw_line: Optional[str] = None,
    ) -> Dict[str, Any]:
        al = alias_map.get(course_code, "") if course_code else ""
        return {
            "start": start,
            "end": end,
            "course_code": course_code,
            "title": title,
            "alias": al or None,
            "faculty_name": faculty_name,
            "faculty_id": faculty_id,
            "group": group,
            "room": room,
            "extra": [],
            "raw_lines": [raw_line] if raw_line is not None else [],
        }

    def _parse_course_header(text: str) -> tuple[Optional[str], str, Optional[str]]:
        rem = text.strip()
        found_room: Optional[str] = None
        rm_m = _INLINE_ROOM_RE.search(rem)
        if rm_m:
            found_room = rm_m.group(0).strip("<>() ").strip()
            rem = (rem[: rm_m.start()] + " " + rem[rm_m.end() :]).strip()
        rem = re.sub(r"\s+", " ", rem).strip(" -–:\t")
        cm = _COURSE_CODE_SPLIT_RE.match(rem)
        if cm:
            return cm.group(1).upper(), cm.group(2).strip(), found_room
        any_m = _COURSE_CODE_ANY_RE.search(rem)
        if any_m:
            return any_m.group(1).upper(), rem, found_room
        return None, rem, found_room

    for raw in entries:
        if isinstance(raw, dict):
            # Preserve already-structured dict cleanly
            code = raw.get("course_code") or raw.get("code")
            if not code and raw.get("course"):
                c_m = _COURSE_CODE_ANY_RE.search(str(raw["course"]))
                if c_m:
                    code = c_m.group(1).upper()
            time_val = str(raw.get("time") or "").strip()
            st, en = raw.get("start"), raw.get("end")
            if not st and time_val:
                tm = _TIME_RANGE_RE.match(time_val)
                if tm:
                    st, en = tm.group(1).strip(), tm.group(2).strip()
            fac_raw = raw.get("faculty_name") or raw.get("faculty")
            fac_id = raw.get("faculty_id")
            if fac_raw and not fac_id:
                fm = _FACULTY_ID_RE.match(str(fac_raw))
                if fm:
                    fac_raw, fac_id = fm.group(1).strip(), fm.group(2).strip()
            item = {
                "start": st,
                "end": en,
                "course_code": code,
                "title": str(raw.get("title") or raw.get("course") or "").strip(),
                "alias": raw.get("alias") or (alias_map.get(code) if code else None),
                "faculty_name": fac_raw,
                "faculty_id": fac_id,
                "group": raw.get("group"),
                "room": raw.get("room"),
                "extra": list(raw.get("extra") or []),
                "raw_lines": list(raw.get("raw_lines") or []),
            }
            grouped.append(item)
            current = item
            continue

        line = str(raw or "").strip()
        if not line:
            continue

        # 1. Time range starts a new class
        tr_m = _TIME_RANGE_RE.match(line)
        if tr_m:
            st, en = tr_m.group(1).strip(), tr_m.group(2).strip()
            rest = (tr_m.group(3) or "").strip()
            code, title, inline_room = _parse_course_header(rest)
            current = _new_item(
                start=st,
                end=en,
                course_code=code,
                title=title,
                room=inline_room,
                raw_line=line,
            )
            grouped.append(current)
            continue

        # Single time start (e.g. "10:15 AM MATH125")
        st_m = _SINGLE_TIME_RE.match(line)
        if st_m:
            st = st_m.group(1).strip()
            rest = st_m.group(2).strip()
            code, title, inline_room = _parse_course_header(rest)
            current = _new_item(
                start=st,
                end=None,
                course_code=code,
                title=title,
                room=inline_room,
                raw_line=line,
            )
            grouped.append(current)
            continue

        # Check standalone classification on subsequent lines (attach to current class)
        if current is not None:
            current["raw_lines"].append(line)

            grp_m = _GROUP_LINE_RE.match(line)
            if grp_m and not current["group"]:
                current["group"] = grp_m.group(1).strip()
                continue

            fac_id_m = _FACULTY_ID_RE.match(line)
            if fac_id_m and not current["faculty_name"]:
                current["faculty_name"] = fac_id_m.group(1).strip()
                current["faculty_id"] = fac_id_m.group(2).strip()
                continue

            if _ROOM_LINE_RE.match(line) and not current["room"]:
                current["room"] = re.sub(r"\s+", " ", line).strip()
                continue

            fac_pref_m = _FACULTY_PREFIX_RE.match(line)
            if fac_pref_m and not current["faculty_name"] and not _COURSE_CODE_ANY_RE.search(line):
                fname = (fac_pref_m.group(1) or line).strip()
                fname = re.sub(r"^\s*Faculty\s*[:\-]\s*", "", fname, flags=re.IGNORECASE).strip()
                current["faculty_name"] = fname
                continue

            # If current was started by time-only without title and this line looks like course code + title
            if not current["title"] and _COURSE_CODE_ANY_RE.search(line):
                code, title, inline_room = _parse_course_header(line)
                current["course_code"] = code
                current["title"] = title
                current["alias"] = alias_map.get(code) if code else None
                if inline_room and not current["room"]:
                    current["room"] = inline_room
                continue

            current["extra"].append(line)
            continue

        # No active class yet (e.g. legacy single-line entry without time)
        code, title, inline_room = _parse_course_header(line)
        current = _new_item(
            course_code=code,
            title=title or line,
            room=inline_room,
            raw_line=line,
        )
        grouped.append(current)

    return grouped


def normalize_schedule_date_key(date_str: str) -> str:
    """Normalize Amizone schedule date labels (e.g. 'Monday, 14 Dec 2026', 'December 14, 2026') to YYYY-MM-DD."""
    raw = re.sub(r"\s+", " ", str(date_str or "")).strip()
    if not raw:
        return ""
    for fmt in ("%A, %d %b %Y", "%A, %d %B %Y", "%B %d, %Y", "%b %d, %Y", "%d %b %Y", "%d %B %Y", "%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return raw.lower()


def extract_my_classes_by_date(clean_text: str) -> Dict[str, List[Dict[str, Any]]]:
    """Parse Home 'My Classes' widget text into {YYYY-MM-DD: grouped_classes}."""
    if not clean_text:
        return {}
    m_blk = re.search(
        r"My Classes\s*(.*?)\s*(?:My Attendance|Amity Central Library|$)",
        clean_text,
        re.DOTALL | re.IGNORECASE,
    )
    if not m_blk:
        return {}
    block = m_blk.group(1).strip()
    if not block or "no events to display" in block.lower():
        return {}

    date_line_re = re.compile(
        r"^(?:(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),?\s+)?"
        r"(?:\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{4}"
        r"|(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4})$",
        re.IGNORECASE,
    )
    weekdays = {"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}
    buckets: Dict[str, List[str]] = {}
    curr_key = ""
    for raw_ln in block.splitlines():
        s = raw_ln.strip()
        if not s:
            continue
        if date_line_re.match(s):
            curr_key = normalize_schedule_date_key(s)
            buckets.setdefault(curr_key, [])
            continue
        if s.lower() in weekdays:
            continue
        if curr_key:
            buckets[curr_key].append(s)

    return {k: group_schedule_items(v) for k, v in buckets.items() if k and v}


def _schedule_dict_by_date(schedule: Optional[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """Convert {'today': {'date': ..., 'classes': ...}, 'tomorrow': ...} into {date_key: grouped_classes}."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    if not schedule or not isinstance(schedule, dict):
        return out
    for slot_key in ("today", "tomorrow"):
        day_obj = schedule.get(slot_key)
        if not isinstance(day_obj, dict):
            continue
        d_raw = str(day_obj.get("date") or "").strip()
        dk = normalize_schedule_date_key(d_raw)
        if not dk:
            continue
        cls_src = day_obj.get("grouped_classes") if day_obj.get("grouped_classes") is not None else (day_obj.get("classes") or [])
        out[dk] = group_schedule_items(cls_src)
    return out


def compare_schedules_by_date(
    prev_by_date: Dict[str, List[Dict[str, Any]]],
    curr_by_date: Dict[str, List[Dict[str, Any]]],
) -> List[str]:
    """Compare structured schedules per date key; newly visible days never alert, same-date changes do."""
    diffs: List[str] = []

    def _sig(cls_obj: Dict[str, Any]) -> tuple:
        return (
            (cls_obj.get("start") or "").strip(),
            (cls_obj.get("end") or "").strip(),
            (cls_obj.get("course_code") or "").strip().upper(),
            (cls_obj.get("title") or "").strip(),
            (cls_obj.get("room") or "").strip(),
            (cls_obj.get("faculty_name") or "").strip(),
            (cls_obj.get("group") or "").strip(),
        )

    def _label(cls_obj: Dict[str, Any]) -> str:
        code = cls_obj.get("course_code") or ""
        title = cls_obj.get("title") or "Class"
        name = f"{code} - {title}" if code and not title.startswith(code) else (code or title)
        t_str = f"{cls_obj.get('start')}-{cls_obj.get('end')}" if cls_obj.get("start") and cls_obj.get("end") else (cls_obj.get("start") or "")
        return f"{name} ({t_str})" if t_str else name

    def _pretty_date(dk: str) -> str:
        try:
            return datetime.strptime(dk, "%Y-%m-%d").strftime("%a %d %b")
        except ValueError:
            return dk

    for dk in sorted(set(prev_by_date.keys()) & set(curr_by_date.keys())):
        p_list = prev_by_date[dk]
        c_list = curr_by_date[dk]
        p_sigs = [_sig(x) for x in p_list]
        c_sigs = [_sig(x) for x in c_list]
        if p_sigs == c_sigs:
            continue

        d_lbl = _pretty_date(dk)
        p_by_key = {(x.get("course_code") or x.get("title") or "", x.get("start") or ""): x for x in p_list}
        c_by_key = {(x.get("course_code") or x.get("title") or "", x.get("start") or ""): x for x in c_list}

        # Check matching course keys for room/time/faculty edits
        matched_p = set()
        matched_c = set()
        for k, pc in p_by_key.items():
            if k in c_by_key:
                matched_p.add(k)
                matched_c.add(k)
                cc = c_by_key[k]
                if (pc.get("room") or "") != (cc.get("room") or ""):
                    diffs.append(
                        f"Class room changed on {d_lbl} for {cc.get('course_code') or cc.get('title')}: "
                        f"{pc.get('room') or 'TBA'} -> {cc.get('room') or 'TBA'}"
                    )
                elif _sig(pc) != _sig(cc):
                    diffs.append(f"Class updated on {d_lbl}: {_label(cc)}")

        # Check time shift for same course code on same date
        p_rem = [pc for k, pc in p_by_key.items() if k not in matched_p]
        c_rem = [cc for k, cc in c_by_key.items() if k not in matched_c]
        for pc in list(p_rem):
            code = pc.get("course_code") or pc.get("title")
            moved = next((cc for cc in c_rem if (cc.get("course_code") or cc.get("title")) == code), None)
            if moved:
                diffs.append(
                    f"Class time moved on {d_lbl} for {code}: "
                    f"{pc.get('start') or ''} -> {moved.get('start') or ''}"
                )
                p_rem.remove(pc)
                c_rem.remove(moved)

        for cc in c_rem:
            diffs.append(f"Class added on {d_lbl}: {_label(cc)}")
        for pc in p_rem:
            diffs.append(f"Class removed on {d_lbl}: {_label(pc)}")

    return diffs


def _strip_my_classes_block(clean_text: str) -> str:
    """Remove the rolling Home 'My Classes' widget section before computing raw text line diffs."""
    if not clean_text:
        return ""
    return re.sub(
        r"My Classes\s*.*?(?=My Attendance|Amity Central Library|$)",
        "My Classes\n",
        clean_text,
        flags=re.DOTALL | re.IGNORECASE,
    )


def format_grouped_class_line(cls_obj: Dict[str, Any], include_group: bool = True) -> str:
    """Format a single grouped class object into one compact text line (staff ID omitted)."""
    start = cls_obj.get("start") or ""
    end = cls_obj.get("end") or ""
    time_part = f"{start}-{end}" if start and end else start
    code = cls_obj.get("course_code") or ""
    alias = cls_obj.get("alias") or ""
    title = cls_obj.get("title") or ""
    if alias and code:
        name_part = f"{alias} ({code})"
    elif code and title and not title.upper().startswith(code.upper()):
        name_part = f"{code} — {title}"
    else:
        name_part = title or code or "Class"

    parts = [p for p in (time_part, name_part) if p]
    if cls_obj.get("faculty_name"):
        parts.append(str(cls_obj["faculty_name"]))
    if cls_obj.get("room"):
        parts.append(str(cls_obj["room"]))
    out = " • ".join(parts)
    if include_group and cls_obj.get("group"):
        out += f" [{cls_obj['group']}]"
    if cls_obj.get("extra"):
        out += " | " + "; ".join(str(x) for x in cls_obj["extra"])
    return out


class ContentAnalyzer:
    """Text normalization, diffing, and rule evaluation engine."""

    def __init__(
        self,
        attendance_threshold: float = 78.0,
        urgent_keywords: Optional[List[str]] = None,
    ):
        self.attendance_threshold = attendance_threshold
        self.urgent_keywords = [
            kw.lower()
            for kw in (
                urgent_keywords
                or [
                    "exam",
                    "admit card",
                    "date sheet",
                    "result",
                    "due",
                    "pending",
                    "cancelled",
                    "rescheduled",
                ]
            )
        ]

    @staticmethod
    def extract_clean_text(html_content: str) -> str:
        """Strip tags, scripts, stylesheets, and normalize visible whitespace."""
        if not html_content or not html_content.strip():
            return ""

        soup = BeautifulSoup(html_content, "html.parser")

        # Strip non-content and dynamically changing elements
        for tag in soup(["script", "style", "noscript", "svg", "iframe"]):
            tag.decompose()

        # Extract text preserving line structure
        text = soup.get_text(separator="\n")
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        return "\n".join(lines)

    @staticmethod
    def compute_hash(text: str) -> str:
        """Generate SHA-256 hash of normalized text."""
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    @staticmethod
    def is_ignorable_diff_line(line: str) -> bool:
        """Filter out dates, day names, clock times, numbers, and empty-state placeholder boilerplate."""
        clean = line.strip()
        if not clean or len(clean) < 3:
            return True
        if clean.isdigit() or re.match(r"^[\d\s.,/\\()\-:]+$", clean):
            return True
        clean_lower = clean.lower()
        noise_phrases = [
            "no events to display",
            "no happening exists",
            "no event to display",
            "no events found",
            "no happening exists for you",
            "no record found",
            "no records found",
            "no notice available",
            "no notices available",
            "no notice",
            "no data available",
            "no data found",
            "no classes scheduled",
            "no class scheduled",
            "no classes",
            "no dues",
            "no fee due",
            "my classes",
            "my courses",
            "time table",
            "dashboard",
            "home",
        ]
        if any(phrase in clean_lower for phrase in noise_phrases):
            return True
        days = {"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "today", "tomorrow", "yesterday"}
        if clean_lower in days:
            return True
        date_patterns = [
            r"^(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2}(?:st|nd|rd|th)?(?:,)?\s+\d{4}$",
            r"^\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d{4}$",
            r"^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}$",
            r"^\d{4}[/-]\d{1,2}[/-]\d{1,2}$",
            r"^\d{1,2}:\d{2}(?::\d{2})?\s*(?:AM|PM|am|pm)?$",
        ]
        for pattern in date_patterns:
            if re.match(pattern, clean, re.IGNORECASE):
                return True
        return False

    # Known static portal chrome labels and Home attendance tier headings that are not real content alerts.
    # Kept separate from is_ignorable_diff_line() so callers can surface them as severity="minor" events.
    STATIC_PORTAL_CHROME_LABELS = frozenset(
        {
            "semester",
            "select semester",
            "my faculty",
            "no faculty feedback setup exists for you.",
            "my courses",
            "home",
            "dashboard",
            "time table",
            "my classes",
            "attendance",
            "courses by amity finishing school",
            "hours per day",
            "no fee due",
            "amizone",
            "toggle sidebar",
            "notices to read",
            "view",
            "syllabus",
            "registration",
            "student detail",
            "student",
            "faculty :",
        }
    )

    ATTENDANCE_TIER_LABELS = frozenset(
        {
            "above 85%",
            "between 75% to 85%",
            "75% to 85%",
            "below 75%",
        }
    )

    @classmethod
    def classify_chrome_or_tier_line(cls, line: str) -> Optional[str]:
        """Classify known static portal chrome or attendance tier summary headings ('tier' | 'chrome' | None)."""
        low = " ".join((line or "").split()).strip().lower()
        if not low:
            return None
        if low in cls.ATTENDANCE_TIER_LABELS:
            return "tier"
        if low in cls.STATIC_PORTAL_CHROME_LABELS:
            return "chrome"
        return None

    @classmethod
    def extract_added_lines(cls, old_text: str, new_text: str) -> List[str]:
        """Extract only actionable newly added lines using difflib.ndiff, filtering out date and UI noise."""
        old_lines = [l.strip() for l in old_text.splitlines() if l.strip()]
        new_lines = [l.strip() for l in new_text.splitlines() if l.strip()]

        diff = list(difflib.ndiff(old_lines, new_lines))
        # Lines starting with "+ " represent newly added lines
        added = [
            line[2:].strip()
            for line in diff
            if line.startswith("+ ") and line[2:].strip() and not cls.is_ignorable_diff_line(line[2:])
        ]
        return added

    def evaluate_attendance(
        self, html_content: str, clean_text: str
    ) -> List[str]:
        """Evaluate course attendance and flag any subject below the threshold."""
        attention: List[str] = []
        soup = BeautifulSoup(html_content, "html.parser")

        # 1. Check HTML table structures (common in Amizone Courses/Attendance page)
        tables = soup.find_all("table")
        found_in_tables = False

        for table in tables:
            rows = table.find_all("tr")
            for row in rows:
                cells = [c.get_text(strip=True) for c in row.find_all(["td", "th"])]
                if not cells or len(cells) < 2:
                    continue

                row_str = " ".join(cells)
                # Look for percentage patterns in cells
                for cell in cells:
                    pct_match = re.search(r"(\d+(?:\.\d+)?)\s*%", cell)
                    if pct_match:
                        try:
                            val = float(pct_match.group(1))
                            # Subject title usually in first or second cell
                            course_title = cells[0] if cells[0] != cell else (cells[1] if len(cells) > 1 else "Course")
                            course_title_clean = course_title.strip()
                            # Filter out summary rows (e.g. "Above 85%", "75% to 85%", numeric counts like '0', '5')
                            skip_keywords = ["above", "below", "between", "hours", "task", "attendance", "summary", "total", "average"]
                            if (
                                not course_title_clean
                                or course_title_clean.isdigit()
                                or len(course_title_clean) < 3
                                or any(k in course_title_clean.lower() for k in skip_keywords)
                                or any(k in cell.lower() for k in ["above", "below", "between"])
                            ):
                                continue
                            if 0.0 < val < self.attendance_threshold:
                                attention.append(
                                    f"⚠️ Low Attendance: '{course_title_clean}' is at {val:.1f}% (Below threshold {self.attendance_threshold}%)"
                                )
                            found_in_tables = True
                        except ValueError:
                            pass

        # 2. Text-based fallback regex if table structure was absent or didn't yield
        if not found_in_tables:
            # Matches formats like: "Data Structures: 72%", "Mathematics - 68.5%", "Attendance: 74%"
            matches = re.finditer(
                r"([A-Za-z0-9\s\-]+?)[:\-]\s*(\d+(?:\.\d+)?)\s*%", clean_text
            )
            for m in matches:
                subject = m.group(1).strip()
                try:
                    pct = float(m.group(2))
                    if 0.0 < pct < self.attendance_threshold:
                        attention.append(
                            f"⚠️ Low Attendance: '{subject}' is at {pct:.1f}% (Below threshold {self.attendance_threshold}%)"
                        )
                except ValueError:
                    pass

        # Remove duplicates while preserving order
        unique_attention = list(dict.fromkeys(attention))
        return unique_attention

    def evaluate_examination(
        self, clean_text: str, new_lines: List[str], is_first_run: bool
    ) -> List[str]:
        """Flag exam notices, admit cards, date sheets, schedules, and results."""
        attention: List[str] = []
        exam_keywords = [
            "admit card",
            "date sheet",
            "datesheet",
            "schedule",
            "result",
            "grade",
            "re-appear",
            "back paper",
            "examination form",
            "exam registration",
        ]

        # Scan new lines (or all text on first run if contains urgent notice)
        target_lines = new_lines if not is_first_run else clean_text.splitlines()

        for line in target_lines:
            lower_line = line.lower()
            for kw in exam_keywords:
                if kw in lower_line:
                    attention.append(f"🚨 Examination Notice: {line}")
                    break

        return list(dict.fromkeys(attention))

    def evaluate_fees(
        self, clean_text: str, new_lines: List[str], is_first_run: bool
    ) -> List[str]:
        """Flag pending, due, or unpaid fee notices using word boundaries."""
        import re
        attention: List[str] = []
        fee_pattern = re.compile(r"\b(?:due|pending|unpaid|overdue|late fee|pay now|payable)\b", re.IGNORECASE)
        ignore_phrases = ["all dues", "no dues", "no fee due", "dues paid", "dues cleared", "grayquest", "emi", "notes on fee", "options given below", "subject to change", "indicative purpose"]

        target_lines = new_lines if not is_first_run else clean_text.splitlines()

        for line in target_lines:
            lower_line = line.lower()
            if any(ign in lower_line for ign in ignore_phrases):
                continue
            if fee_pattern.search(lower_line):
                attention.append(f"💳 Fee Alert: {line.strip()}")

        return list(dict.fromkeys(attention))

    def evaluate_general_tab(self, new_lines: List[str]) -> List[str]:
        """Flag newly added lines that contain any configured urgent keywords."""
        attention: List[str] = []
        for line in new_lines:
            lower_line = line.lower()
            for kw in self.urgent_keywords:
                if kw in lower_line:
                    attention.append(f"🔔 Update Alert ({kw.title()}): {line}")
                    break
        return list(dict.fromkeys(attention))

    @staticmethod
    def _is_apw_class_noise(line: str) -> bool:
        """Return True if an APW diff line only reflects class/group/faculty/slot/capacity details."""
        s = line.strip()
        if not s:
            return True
        low = s.lower()
        if low in {"syllabus", "faculty :", "expand all", "collapse all", "[lecture]", "[practical]", "[tutorial]"}:
            return True
        patterns = (
            r"^\[(Lecture|Practical|Tutorial)\]",
            r"^(MON|TUE|WED|THU|FRI|SAT|SUN)\s*\[",
            r"^Group\s*-",
            r"^AIAS\s+Group\b",
            r"^\[\s*Capacity\s*-",
            r"^Faculty\s*:",
            r"^(?:AIIT|ASFL|ACBS|AIAS|ASET|ABS|ALS|AIB|AIPS)-[A-Z0-9-]+",
            r"^(?:BCA|B\.?Sc|Dual|B\.?Tech|MCA)[\s\-(]",
            r"^(?:Dr|Prof|Mr|Ms|Mrs)\.?\s+[A-Za-z]",
            r"^[A-Z]{2,5}\d{3,4}[A-Z]?\s*-\s*",
            r"^\[\s*\d+\s*\]$",
        )
        return any(re.search(p, s, re.IGNORECASE) for p in patterns)

    @staticmethod
    def evaluate_apw(clean_text: str, new_lines: List[str], is_first_run: bool) -> List[str]:
        """Detect whether chosen APW subjects/credits need student attention."""
        attention: List[str] = []
        low_text = clean_text.lower()

        if "you have selected the courses successfully" not in low_text:
            attention.append("📋 APW Attention: Course selection confirmation missing or incomplete.")

        alert_kws = (
            "not selected", "pending", "incomplete", "clash", "conflict",
            "shortfall", "insufficient", "re-select", "rejected", "dropped",
            "action required", "exceeded", "last date", "deadline",
        )
        target_lines = new_lines if not is_first_run else clean_text.splitlines()
        for line in target_lines:
            s = line.strip()
            low = s.lower()
            if any(kw in low for kw in alert_kws):
                attention.append(f"📋 APW Attention: {s[:100]}")

        # Check credit summary lines in new_lines (e.g. Major - Requirement / Common Curriculum)
        if not is_first_run:
            for line in new_lines:
                if re.search(r"(major\s*[–-]\s*requirement|common curriculum|unrestricted electives|total semester credit)", line, re.IGNORECASE):
                    attention.append(f"📋 APW Credit Update: {line.strip()[:100]}")

        return list(dict.fromkeys(attention))

    def evaluate_faculty(
        self, clean_text: str, new_lines: List[str], is_first_run: bool
    ) -> List[str]:
        """Flag newly posted faculty notices, message alerts, or cancellations."""
        attention: List[str] = []
        target_lines = new_lines if not is_first_run else clean_text.splitlines()
        for line in target_lines:
            lower = line.lower()
            if any(kw in lower for kw in ["message from faculty", "cancelled", "extra class", "rescheduled", "feedback"]):
                if not line.startswith("Home") and line != "Post Message":
                    attention.append(f"👨‍🏫 Faculty Update: {line}")
        return list(dict.fromkeys(attention))

    @staticmethod
    def parse_faculty(clean_text: str) -> List[Dict[str, str]]:
        """Parse faculty members assigned to courses."""
        lines = [l.strip() for l in clean_text.splitlines() if l.strip()]
        faculty_list: List[Dict[str, str]] = []
        curr_course = ""
        for line in lines:
            code_match = re.search(r"\[([A-Z]{2,5}\d{3,4}[A-Z]?)\]", line)
            if code_match:
                curr_course = code_match.group(1)
            elif any(title in line for title in ["Prof.", "Dr ", "Dr.", "Ms ", "Mr ", "Prof "]):
                faculty_list.append({
                    "course": curr_course or "General",
                    "name": line,
                })
        return faculty_list

    @staticmethod
    def parse_holidays(
        clean_text: str,
        is_calendar_tab: bool = False,
        now: Optional[datetime] = None,
    ) -> List[HolidayRecord]:
        """Parse upcoming holidays, breaks, and vacations in current month."""
        lines = [l.strip() for l in clean_text.splitlines() if l.strip()]
        holidays: List[HolidayRecord] = []
        current_now = now or datetime.now()
        curr_month_name = current_now.strftime("%B").lower()
        curr_month_short = current_now.strftime("%b").lower()
        curr_month_num = f"{current_now.month:02d}"
        curr_year = str(current_now.year)

        holiday_keywords = [
            "calendar holiday", "holiday", "vacation", "gazetted", "restricted holiday",
            "recess", "break", "closed", "off day", "non-working", "non working",
            "diwali", "holi", "eid", "dussehra", "guru nanak", "guru teg", "christmas",
            "republic day", "independence day", "gandhi jayanti", "jayanti", "mahavir",
            "buddha purnima", "janmashtami", "makar sankranti", "shivratri", "good friday",
            "study leave", "university closed", "festival",
        ]
        noise_phrases = [
            "my calender", "my calendar", "activity calender", "weekends/holidays",
            "maintenance cell", "operative every evening", "no placement activities",
        ]

        date_regex = re.compile(
            r"(\d{4}-\d{2}-\d{2}"
            r"|\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s*(?:\d{4})?"
            r"|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2}(?:,?\s*\d{4})?"
            r"|\d{1,2}[/-]\d{1,2}[/-]\d{2,4})",
            re.IGNORECASE,
        )

        def _extract_date_and_month(text_line: str) -> tuple[str, str, bool]:
            """Extract raw matched date, normalized date, and whether it falls in current_now's month."""
            tl_low = text_line.lower()
            matched_curr = bool(
                curr_month_name in tl_low
                or re.search(rf"\b{re.escape(curr_month_short)}\b", tl_low)
                or f"/{curr_month_num}/" in text_line
                or f"-{curr_month_num}-" in text_line
            )
            d_m = date_regex.search(text_line)
            if not d_m:
                return "", "", matched_curr
            raw_token = d_m.group(1)
            norm_d = raw_token
            iso_m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", raw_token)
            if iso_m:
                norm_d = f"{iso_m.group(3)}/{iso_m.group(2)}/{iso_m.group(1)}"
                matched_curr = (iso_m.group(2) == curr_month_num and iso_m.group(1) == curr_year)
            elif re.match(r"^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}$", raw_token):
                parts = re.split(r"[/-]", raw_token)
                if len(parts) == 3:
                    yr = parts[2] if len(parts[2]) == 4 else f"20{parts[2]}"
                    matched_curr = (parts[1].zfill(2) == curr_month_num and yr == curr_year)
            return raw_token, norm_d, matched_curr

        for i, line in enumerate(lines):
            lower = line.lower()
            if any(np in lower for np in noise_phrases):
                continue
            is_tagged_holiday = lower.startswith("calendar holiday:")
            if not is_tagged_holiday and not any(kw in lower for kw in holiday_keywords):
                continue

            raw_matched, date_found, is_curr_month = _extract_date_and_month(line)
            if not date_found:
                surrounding = lines[max(0, i - 2) : min(len(lines), i + 3)]
                for s in surrounding:
                    if s == line:
                        continue
                    r_tok, d_tok, s_curr = _extract_date_and_month(s)
                    if s_curr:
                        is_curr_month = True
                    if d_tok:
                        raw_matched, date_found, is_curr_month = r_tok, d_tok, s_curr
                        break

            if not is_curr_month and not date_found and is_calendar_tab:
                is_curr_month = True

            clean_name = line
            for prefix in ["Calendar Holiday:", "Calendar Event:", "Notice for", "Notice regarding", "Circular:"]:
                if clean_name.startswith(prefix):
                    clean_name = clean_name[len(prefix):].strip()
            for tok in (raw_matched, date_found):
                if tok:
                    clean_name = re.sub(rf"\s*\({re.escape(tok)}\)\s*$", "", clean_name).strip(" -–:")

            if not clean_name or len(clean_name) < 3:
                continue

            holidays.append(HolidayRecord(
                name=clean_name,
                date_str=date_found or current_now.strftime("%B %Y"),
                is_current_month=is_curr_month,
            ))

        by_name: Dict[str, HolidayRecord] = {}
        exact_date_re = re.compile(r"^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}$")
        for h in holidays:
            norm_name = re.sub(r"\s+", " ", h.name).strip().lower()
            existing = by_name.get(norm_name)
            if existing is None:
                by_name[norm_name] = h
            elif exact_date_re.match(h.date_str) and not exact_date_re.match(existing.date_str):
                # Prefer exact DD/MM/YYYY date over generic month/year fallback
                by_name[norm_name] = h
        return list(by_name.values())

    @staticmethod
    def parse_courses(clean_text: str) -> List[CourseRecord]:
        """Parse structured course records, attendance fractions, percentages, and internal marks."""
        courses: Dict[str, CourseRecord] = {}
        lines = clean_text.splitlines()
        code_re = re.compile(r"^[A-Z]{2,5}\d{3,4}[A-Z]?$")

        for i, line in enumerate(lines):
            line_clean = line.strip()
            if code_re.match(line_clean):
                code = line_clean
                name = (
                    lines[i + 1].strip()
                    if i + 1 < len(lines) and not code_re.match(lines[i + 1].strip())
                    else "Course"
                )

                attended, total, pct = 0, 0, 0.0
                internal_marks, internal_max = None, None

                # Inspect following lines for attendance fraction, percentage, and internal marks
                for j in range(i + 1, min(i + 14, len(lines))):
                    next_line = lines[j].strip()
                    # Stop if we hit another course code
                    if j > i + 1 and code_re.match(next_line):
                        break

                    # Fraction: e.g. "59/64 (92.19)" or "30/32" or "(59/64)"
                    frac_m = re.search(r"(\d+)/(\d+)\s*(?:\(([\d.]+)\))?", next_line)
                    if frac_m and total == 0:
                        attended = int(frac_m.group(1))
                        total = int(frac_m.group(2))
                        if frac_m.group(3):
                            pct = float(frac_m.group(3))
                        elif total > 0:
                            pct = round((attended / total) * 100, 2)

                    # Standalone percentage value (e.g. "92.19" followed by "%" or "92.19%")
                    pct_m = re.search(r"^([\d.]+)%?$", next_line)
                    if pct_m and pct == 0.0:
                        try:
                            p = float(pct_m.group(1))
                            if 0 < p <= 100:
                                pct = p
                        except ValueError:
                            pass

                    # Internal assessment: e.g. "31.63[27.63+4.00]/40.00" or "73.00/100.00"
                    int_m = re.search(r"([\d.]+)(?:\[.*?\])?\s*/\s*([\d.]+)", next_line)
                    if int_m and "view" not in next_line.lower() and not frac_m and internal_marks is None:
                        try:
                            internal_marks = float(int_m.group(1))
                            internal_max = float(int_m.group(2))
                        except ValueError:
                            pass

                prev_c = courses.get(code)
                if code not in courses or (prev_c and prev_c.total == 0 and total > 0) or (prev_c and prev_c.internal_marks is None and internal_marks is not None):
                    courses[code] = CourseRecord(
                        code=code,
                        name=name if name != "Course" else (prev_c.name if prev_c else "Course"),
                        attended=attended if total > 0 else (prev_c.attended if prev_c else 0),
                        total=total if total > 0 else (prev_c.total if prev_c else 0),
                        percentage=pct if total > 0 else (prev_c.percentage if prev_c else 0.0),
                        internal_marks=internal_marks if internal_marks is not None else (prev_c.internal_marks if prev_c else None),
                        internal_max=internal_max if internal_max is not None else (prev_c.internal_max if prev_c else None),
                    )

        return list(courses.values())

    @staticmethod
    def _parse_exam_datetime(date_str: str, time_str: str) -> Optional[datetime]:
        """Parse exam start datetime from DD/MM/YYYY and time string if available."""
        clean_date = (date_str or "").strip()
        clean_time = (time_str or "").strip()
        if not clean_date or not clean_time:
            return None
        for fmt in ("%d/%m/%Y %H:%M", "%d/%m/%Y %I:%M %p", "%d/%m/%Y %I:%M%p", "%d/%m/%Y %H:%M:%S"):
            try:
                return datetime.strptime(f"{clean_date} {clean_time}", fmt)
            except ValueError:
                continue
        return None

    @staticmethod
    def parse_exam_schedule(clean_text: str, now: Optional[datetime] = None) -> List[ExamRecord]:
        """Parse exam dates, subjects, times, and dynamically compute days remaining relative to current time."""
        lines = [l.strip() for l in clean_text.splitlines() if l.strip()]
        exams: List[ExamRecord] = []
        date_re = re.compile(r"^\d{2}/\d{2}/\d{4}$")
        code_re = re.compile(r"^[A-Z]{2,6}\d{2,4}[A-Z]?$")
        current_now = now or datetime.now()

        for i, l in enumerate(lines):
            if date_re.match(l):
                exam_date_str = l
                time_str = lines[i + 1] if i + 1 < len(lines) and ":" in lines[i + 1] else ""
                title = lines[i - 1] if i >= 1 else "Course"
                code = lines[i - 2] if i >= 2 else "EXAM"

                # Validate code format (e.g. CSIT248, MATH125) and ignore numerical table data
                if not code_re.match(code.strip().upper()):
                    continue

                mode = "Regular"
                seating_parts = []
                for j in range(i, min(i + 8, len(lines))):
                    lower_line = lines[j].lower()
                    if "exam mode" in lower_line:
                        mode = lines[j].split(":")[-1].strip()
                    elif any(k in lower_line for k in ["room", "block", "hall", "seat", "location", "campus entry", "gate"]):
                        cleaned_line = lines[j].strip()
                        if cleaned_line and cleaned_line not in seating_parts:
                            seating_parts.append(cleaned_line)
                seating = " • ".join(seating_parts) if seating_parts else None

                try:
                    exam_dt = datetime.strptime(exam_date_str, "%d/%m/%Y")
                    delta_days = (exam_dt.date() - current_now.date()).days
                except Exception:
                    delta_days = 999

                exam_start = ContentAnalyzer._parse_exam_datetime(exam_date_str, time_str)
                if delta_days < 0:
                    status = "✅ Completed"
                elif delta_days == 0:
                    # Standard exam ends 3 hours after start time
                    if exam_start and current_now >= exam_start + timedelta(hours=3):
                        delta_days = -1
                        status = "✅ Completed"
                    elif exam_start and current_now >= exam_start:
                        status = "✍️ IN PROGRESS"
                    else:
                        status = "🔥 TODAY"
                elif delta_days == 1:
                    status = "⚡ TOMORROW"
                else:
                    status = f"⏳ In {delta_days} days"

                exams.append(
                    ExamRecord(
                        code=code.strip().upper(),
                        title=title.strip(),
                        date=exam_date_str,
                        time=time_str,
                        mode=mode,
                        days_until=delta_days,
                        status=status,
                        seating=seating,
                    )
                )

        # Sort chronologically by exam date
        exams.sort(key=lambda x: x.days_until)

        # Mark the next upcoming exam
        for e in exams:
            if e.days_until >= 0:
                e.is_next = True
                break

        return exams

    @staticmethod
    def parse_seating_info(clean_text: str, student_id: str = "A1049525002") -> Dict[str, str]:
        """Extract room, block, and seat allocations for the student from circulars or exam tabs."""
        seating_map: Dict[str, str] = {}
        lines = [l.strip() for l in clean_text.splitlines() if l.strip()]
        code_re = re.compile(r"^[A-Z]{2,6}\d{2,4}[A-Z]?$")
        room_re = re.compile(r"\b(?:Room|Hall|Lab|LT)\b(?:\s*[:#-])?\s*(?:Room\s*)?([A-Za-z]?\d+[A-Za-z0-9\-]*)", re.IGNORECASE)
        block_re = re.compile(r"\b(?:Block)\b(?:\s*[:#-])?\s*(?:Block\s*)?([A-Za-z0-9\-]+)", re.IGNORECASE)
        seat_re = re.compile(r"\b(?:Seat|Desk|Row)\b(?:\s*[:#-])?\s*(?:Seat\s*)?([A-Za-z]?\d+[A-Za-z0-9\-]*)", re.IGNORECASE)

        for i, l in enumerate(lines):
            l_upper = l.upper()
            if student_id.upper() in l_upper or "seating plan" in l.lower():
                window = " ".join(lines[max(0, i - 3) : min(len(lines), i + 5)])
                room_m = room_re.search(window)
                block_m = block_re.search(window)
                seat_m = seat_re.search(window)

                parts = []
                if block_m:
                    parts.append(f"Block {block_m.group(1)}")
                if room_m:
                    parts.append(f"Room {room_m.group(1)}")
                if seat_m:
                    parts.append(f"Seat {seat_m.group(1)}")

                if parts:
                    info_str = ", ".join(parts)
                    course_found = None
                    for token in window.split():
                        clean_token = token.strip(",.()[]").upper()
                        if code_re.match(clean_token):
                            course_found = clean_token
                            break
                    if course_found:
                        seating_map[course_found] = info_str
                    else:
                        seating_map["GENERAL"] = info_str
        return seating_map

    def analyze_tab(
        self,
        tab_name: str,
        url: str,
        html_content: str,
        previous_record: Optional[Dict[str, Any]],
        error: Optional[str] = None,
        schedule: Optional[Dict[str, Any]] = None,
    ) -> TabAuditResult:
        """Analyze a tab snapshot against its previous record and apply domain rules."""
        if error:
            return TabAuditResult(
                tab_name=tab_name,
                url=url,
                status="ERROR",
                content_hash="",
                error=error,
                attention_items=[f"❌ Crawl Failed: {error}"],
                is_urgent=True,
            )

        clean_text = self.extract_clean_text(html_content)
        content_hash = self.compute_hash(clean_text)

        is_first_run = previous_record is None
        previous_hash = previous_record.get("content_hash") if previous_record else None
        previous_text = previous_record.get("clean_text") if previous_record else ""

        status: str
        new_lines: List[str] = []

        tab_lower = tab_name.lower()
        is_apw_tab = "apw" in tab_lower or "academic planning" in tab_lower
        is_home_tab = "home" in tab_lower or "dashboard" in tab_lower

        if is_first_run:
            status = "FIRST_RUN"
        elif previous_hash == content_hash:
            status = "UNCHANGED"
        else:
            if is_home_tab:
                # Compare non-timetable content separately so midnight My Classes rollovers never false-alarm
                prev_body = _strip_my_classes_block(previous_text)
                curr_body = _strip_my_classes_block(clean_text)
                new_lines = self.extract_added_lines(prev_body, curr_body)

                prev_sched = _schedule_dict_by_date((previous_record or {}).get("schedule"))
                if not prev_sched:
                    prev_sched = extract_my_classes_by_date(previous_text)
                curr_sched = _schedule_dict_by_date(schedule)
                if not curr_sched:
                    curr_sched = extract_my_classes_by_date(clean_text)
                has_my_classes_widget = "my classes" in clean_text.lower()
                if has_my_classes_widget or any(curr_sched.values()):
                    sched_diffs = compare_schedules_by_date(prev_sched, curr_sched)
                    new_lines.extend(sched_diffs)
            else:
                new_lines = self.extract_added_lines(previous_text, clean_text)
                if is_apw_tab and new_lines:
                    new_lines = [l for l in new_lines if not self._is_apw_class_noise(l)]
            if not new_lines:
                # If only timestamps, dates, or UI boilerplate differed, treat as unchanged
                status = "UNCHANGED"
            else:
                status = "CHANGED"

        # Even if raw text hashes matched or differed via explicit schedule dicts, detect same-date schedule edits
        if not is_first_run and is_home_tab and schedule and (previous_record or {}).get("schedule"):
            prev_sched = _schedule_dict_by_date((previous_record or {}).get("schedule"))
            curr_sched = _schedule_dict_by_date(schedule)
            has_my_classes_widget = "my classes" in clean_text.lower()
            if has_my_classes_widget or any(curr_sched.values()):
                for sd in compare_schedules_by_date(prev_sched, curr_sched):
                    if sd not in new_lines:
                        new_lines.append(sd)
                if new_lines and status == "UNCHANGED":
                    status = "CHANGED"

        attention_items: List[str] = []
        courses: List[CourseRecord] = []
        exams: List[ExamRecord] = []
        suppress_in_report = False

        # Rule 1: Courses / Attendance
        if any(term in tab_lower for term in ["course", "attendance", "academics", "home", "dashboard"]):
            courses = self.parse_courses(clean_text)
            if courses:
                attendance_alerts = [
                    f"⚠️ Low Attendance: '{c.name} ({c.code})' is at {c.percentage:.1f}% (Below threshold {self.attendance_threshold}%)"
                    for c in courses
                    if 0.0 < c.percentage < self.attendance_threshold and c.total > 0
                ]
            else:
                attendance_alerts = self.evaluate_attendance(html_content, clean_text)
            attention_items.extend(attendance_alerts)

            # Suppress My Courses if unchanged and attendance is normal (keep Home dashboard visible)
            if "home" not in tab_lower and "dashboard" not in tab_lower:
                if status == "UNCHANGED" and not attendance_alerts:
                    suppress_in_report = True

        # Rule 2: Examination (Schedule extraction vs generic exam alerts)
        if any(term in tab_lower for term in ["exam schedule", "datesheet", "date sheet", "examination schedule"]):
            exams = self.parse_exam_schedule(clean_text)
            exam_alerts = self.evaluate_examination(clean_text, new_lines, is_first_run)
            attention_items.extend(exam_alerts)

            if status == "UNCHANGED":
                suppress_in_report = True
        elif any(term in tab_lower for term in ["exam", "test", "admit", "result"]):
            exam_alerts = self.evaluate_examination(clean_text, new_lines, is_first_run)
            attention_items.extend(exam_alerts)

            if status == "UNCHANGED":
                suppress_in_report = True

        # Rule 3: Fee Details
        if any(term in tab_lower for term in ["fee", "finance", "dues", "payment", "account"]):
            fee_alerts = self.evaluate_fees(clean_text, new_lines, is_first_run)
            attention_items.extend(fee_alerts)
            if status == "UNCHANGED":
                suppress_in_report = True

        # Rule 4: General Urgent Keyword Check on newly added lines (if changed)
        if status == "CHANGED" and new_lines:
            general_alerts = self.evaluate_general_tab(new_lines)
            attention_items.extend(general_alerts)

        # Rule 5: Faculty Members
        faculty_info: List[Dict[str, str]] = []
        if any(term in tab_lower for term in ["faculty", "mentor", "teacher"]):
            faculty_info = self.parse_faculty(clean_text)
            faculty_alerts = self.evaluate_faculty(clean_text, new_lines, is_first_run)
            attention_items.extend(faculty_alerts)
            if status == "UNCHANGED":
                suppress_in_report = True

        # Rule 6: Calendar & Upcoming Holidays in Current Month
        holidays: List[HolidayRecord] = []
        if any(term in tab_lower for term in ["calendar", "holiday", "activity", "home", "faculty"]):
            holidays = self.parse_holidays(clean_text, is_calendar_tab=("calendar" in tab_lower))

        # Rule 7: APW (Academic Planning Worksheet) — ignore class/slot noise, alert only if chosen subjects need attention
        if is_apw_tab:
            apw_alerts = self.evaluate_apw(clean_text, new_lines, is_first_run)
            attention_items.extend(apw_alerts)
            if status == "UNCHANGED" and not apw_alerts:
                suppress_in_report = True

        # Deduplicate attention items
        attention_items = list(dict.fromkeys(attention_items))
        is_urgent = len(attention_items) > 0

        return TabAuditResult(
            tab_name=tab_name,
            url=url,
            status=status,
            content_hash=content_hash,
            previous_hash=previous_hash,
            clean_text=clean_text,
            new_lines=new_lines,
            attention_items=attention_items,
            courses=courses,
            exams=exams,
            holidays=holidays,
            faculty=faculty_info,
            schedule=schedule or {},
            suppress_in_report=suppress_in_report,
            is_urgent=is_urgent,
            previous_text=previous_text,
        )


def _short_tab_name(tab_name: str) -> str:
    s = (tab_name or "").strip()
    if s.lower() in ("home / dashboard", "home"):
        return "Home"
    return s or "Portal"


def _default_target_tab(tab_name: str, kind: str = "other") -> str:
    if kind == "attendance":
        return "overview"
    if kind == "marks":
        return "marks"
    if kind in ("exam", "result"):
        return "exams"
    if kind == "fee":
        return "fees"
    if kind in ("timetable", "holiday"):
        return "timetable"
    tl = (tab_name or "").lower()
    if "fee" in tl or "dues" in tl:
        return "fees"
    if "exam" in tl or "result" in tl or "admit" in tl:
        return "exams"
    if "time table" in tl or "schedule" in tl or "calendar" in tl or "holiday" in tl:
        return "timetable"
    if "mark" in tl:
        return "marks"
    return "overview"


def _stable_event_id(
    kind: str,
    tab: str,
    change: str,
    course_code: Optional[str],
    title: str,
    before: Optional[str],
    after: Optional[str],
    detail: str,
) -> str:
    canonical = "|".join(
        [
            str(kind),
            str(tab),
            str(change),
            str(course_code or ""),
            str(title),
            str(before or ""),
            str(after or ""),
            str(detail),
        ]
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def build_change_events(
    results: List[TabAuditResult],
    courses: Optional[List[CourseRecord]] = None,
    aliases: Optional[Dict[str, str]] = None,
    attendance_threshold: float = 78.0,
    debarment_floor: float = 75.0,
    old_fees: Optional[Dict[str, Any]] = None,
    new_fees: Optional[Dict[str, Any]] = None,
    fee_alerts: Optional[List[str]] = None,
    detected_at: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Derive deterministic, deduplicated typed change events from structured tab diffs."""
    from datetime import timezone as _tz

    alias_map = aliases or {}
    ist_tz = _tz(timedelta(hours=5, minutes=30))
    ts_iso = detected_at or datetime.now(ist_tz).isoformat()

    events_by_id: Dict[str, Dict[str, Any]] = {}
    explained_tokens: set[str] = set()

    def _add_event(
        *,
        tab: str,
        kind: str,
        severity: str,
        change: str,
        title: str,
        detail: str,
        before: Optional[str] = None,
        after: Optional[str] = None,
        course_code: Optional[str] = None,
        target_tab: Optional[str] = None,
    ) -> None:
        resolved_target = target_tab or _default_target_tab(tab, kind)
        ev_id = _stable_event_id(kind, tab, change, course_code, title, before, after, detail)
        if ev_id in events_by_id:
            return
        events_by_id[ev_id] = {
            "id": ev_id,
            "tab": tab,
            "kind": kind,
            "severity": severity,
            "change": change,
            "title": title,
            "detail": detail,
            "before": before,
            "after": after,
            "course_code": course_code,
            "target_tab": resolved_target,
            "detected_at": ts_iso,
        }

    # 1. Attendance & Marks per course: combine parsed previous_text/clean_text + CourseRecord prev_* fields
    curr_courses_map: Dict[str, CourseRecord] = {}
    prev_courses_map: Dict[str, CourseRecord] = {}
    course_tab_origin: Dict[str, str] = {}
    saw_first_run_courses = False

    for r in results:
        if r.status == "FIRST_RUN":
            saw_first_run_courses = True
        tab_lbl = _short_tab_name(r.tab_name)
        is_course_tab = any(k in r.tab_name.lower() for k in ("course", "attendance", "home", "dashboard"))
        r_curr = r.courses or (
            ContentAnalyzer.parse_courses(r.clean_text)
            if r.clean_text and is_course_tab
            else []
        )
        r_prev = (
            ContentAnalyzer.parse_courses(r.previous_text)
            if r.previous_text and r.status != "FIRST_RUN" and is_course_tab
            else []
        )
        for c in r_prev:
            existing_p = prev_courses_map.get(c.code)
            if not existing_p or (c.total > existing_p.total) or (c.internal_marks is not None and existing_p.internal_marks is None):
                prev_courses_map[c.code] = c
        for c in r_curr:
            existing_c = curr_courses_map.get(c.code)
            if not existing_c or (c.total > existing_c.total) or (c.internal_marks is not None and existing_c.internal_marks is None):
                curr_courses_map[c.code] = c
                course_tab_origin[c.code] = tab_lbl

    for c in courses or []:
        existing_c = curr_courses_map.get(c.code)
        if not existing_c:
            curr_courses_map[c.code] = c
            course_tab_origin.setdefault(c.code, "Home")
        else:
            # Propagate db-populated prev_* fields if missing
            if existing_c.prev_total is None and c.prev_total is not None:
                existing_c.prev_attended = c.prev_attended
                existing_c.prev_total = c.prev_total
                existing_c.prev_percentage = c.prev_percentage
            if existing_c.prev_internal_marks is None and c.prev_internal_marks is not None:
                existing_c.prev_internal_marks = c.prev_internal_marks
        if c.prev_total is not None:
            if c.code not in prev_courses_map:
                prev_courses_map[c.code] = CourseRecord(
                    code=c.code,
                    name=c.name,
                    attended=c.prev_attended or 0,
                    total=c.prev_total,
                    percentage=c.prev_percentage or 0.0,
                    internal_marks=c.prev_internal_marks,
                    internal_max=c.internal_max,
                )
            elif prev_courses_map[c.code].internal_marks is None and c.prev_internal_marks is not None:
                prev_courses_map[c.code].internal_marks = c.prev_internal_marks

    for code, curr in sorted(curr_courses_map.items()):
        prev = prev_courses_map.get(code)
        tab_lbl = course_tab_origin.get(code, "Home")
        alias = alias_map.get(code) or code

        # 1a. Attendance comparison
        prev_att = prev.attended if prev is not None else curr.prev_attended
        prev_tot = prev.total if prev is not None else curr.prev_total
        prev_pct = prev.percentage if prev is not None else curr.prev_percentage

        att_changed = False
        change_type = "updated"
        if prev_tot is not None:
            if curr.attended != prev_att or curr.total != prev_tot:
                att_changed = True
                change_type = "updated"
        elif curr.total > 0 and prev_courses_map and not saw_first_run_courses:
            # Newly appeared with counted lectures on an established tab
            att_changed = True
            change_type = "new"
            prev_att, prev_tot, prev_pct = 0, 0, 0.0

        if att_changed and not (curr.total == 0 and (prev_tot or 0) == 0):
            before_str = f"{prev_att or 0}/{prev_tot or 0} ({(prev_pct or 0.0):.2f}%)"
            after_str = f"{curr.attended}/{curr.total} ({curr.percentage:.2f}%)"
            explained_tokens.add(code.lower())
            if curr.name:
                explained_tokens.add(curr.name.strip().lower())

            if curr.total == 0:
                sev = "info"
                title = f"{alias} · Attendance"
            else:
                was_above_buf = (prev_tot is None) or (prev_tot == 0) or ((prev_pct or 0.0) >= attendance_threshold)
                was_above_floor = (prev_tot is None) or (prev_tot == 0) or ((prev_pct or 0.0) >= debarment_floor)
                if curr.percentage < debarment_floor and was_above_floor:
                    sev = "attention"
                    title = f"{alias} · Attendance below 75%, debarment risk"
                elif curr.percentage < attendance_threshold and was_above_buf:
                    sev = "attention"
                    title = f"{alias} · Attendance below {attendance_threshold:g}%"
                elif curr.percentage < debarment_floor and change_type == "new":
                    sev = "attention"
                    title = f"{alias} · Attendance below 75%, debarment risk"
                else:
                    sev = "info"
                    title = f"{alias} · Attendance"

            _add_event(
                tab=tab_lbl,
                kind="attendance",
                severity=sev,
                change=change_type,
                title=title,
                detail=f"{before_str} → {after_str}",
                before=before_str,
                after=after_str,
                course_code=code,
                target_tab="overview",
            )

        # 1b. Internal marks comparison
        prev_im = prev.internal_marks if (prev is not None and prev.internal_marks is not None) else curr.prev_internal_marks
        if curr.internal_marks is not None and (prev is not None or prev_im is not None):
            if prev_im is None or abs(curr.internal_marks - prev_im) >= 0.01:
                m_max = curr.internal_max or (prev.internal_max if prev else None) or 40.0
                b_str = f"{prev_im:g}/{m_max:g}" if prev_im is not None else "Pending"
                a_str = f"{curr.internal_marks:g}/{m_max:g}"
                explained_tokens.add(code.lower())
                if curr.name:
                    explained_tokens.add(curr.name.strip().lower())
                _add_event(
                    tab=tab_lbl,
                    kind="marks",
                    severity="info",
                    change="new" if prev_im is None else "updated",
                    title=f"{alias} · Marks",
                    detail=f"Internals {b_str} → {a_str}",
                    before=b_str,
                    after=a_str,
                    course_code=code,
                    target_tab="marks",
                )

    # 2. Per-tab structured diffs (Exams, Timetable, Results, Faculty, Fees, Minor chrome/tier/unclassified)
    for r in results:
        if r.status != "CHANGED" or r.suppress_in_report:
            continue
        tab_lbl = _short_tab_name(r.tab_name)
        tab_lower = r.tab_name.lower()
        tab_consumed: set[str] = set()

        # 2a. Exam Schedule structured comparison
        if any(k in tab_lower for k in ("exam schedule", "datesheet", "date sheet", "examination schedule")):
            curr_ex = r.exams or ContentAnalyzer.parse_exam_schedule(r.clean_text)
            prev_ex = ContentAnalyzer.parse_exam_schedule(r.previous_text) if r.previous_text else []
            prev_map = {e.code: e for e in prev_ex}
            for e in curr_ex:
                p = prev_map.get(e.code)
                ex_alias = alias_map.get(e.code) or e.code
                if p is None and prev_ex:
                    _add_event(
                        tab=tab_lbl,
                        kind="exam",
                        severity="attention",
                        change="new",
                        title=f"{ex_alias} · Exam Added",
                        detail=f"Scheduled {e.date} {e.time}".strip(),
                        before=None,
                        after=f"{e.date} {e.time}".strip(),
                        course_code=e.code,
                        target_tab="exams",
                    )
                    tab_consumed.add(e.code.lower())
                    if e.title:
                        tab_consumed.add(e.title.strip().lower())
                elif p is not None:
                    if (e.date != p.date) or (e.time != p.time):
                        b_dt = f"{p.date} {p.time}".strip()
                        a_dt = f"{e.date} {e.time}".strip()
                        _add_event(
                            tab=tab_lbl,
                            kind="exam",
                            severity="attention",
                            change="updated",
                            title=f"{ex_alias} · Exam Moved",
                            detail=f"Schedule moved {b_dt} → {a_dt}",
                            before=b_dt,
                            after=a_dt,
                            course_code=e.code,
                            target_tab="exams",
                        )
                        tab_consumed.add(e.code.lower())
                    if e.seating and e.seating != p.seating:
                        _add_event(
                            tab=tab_lbl,
                            kind="exam",
                            severity="info",
                            change="new" if not p.seating else "updated",
                            title=f"{ex_alias} · Exam Venue",
                            detail=f"Venue: {e.seating}",
                            before=p.seating or "Pending",
                            after=e.seating,
                            course_code=e.code,
                            target_tab="exams",
                        )
                        tab_consumed.add(e.seating.strip().lower())

        # 2b. Timetable structured deltas from compare_schedules_by_date ONLY (raw Time Table lines become minor)
        for line in r.new_lines:
            clean = " ".join(line.split()).strip()
            low = clean.lower()
            is_sched_delta = (
                low.startswith("class added ")
                or low.startswith("class removed ")
                or low.startswith("class room changed ")
                or low.startswith("class time moved ")
                or low.startswith("class updated ")
            )
            if is_sched_delta:
                tab_consumed.add(low)
                m_code = _COURSE_CODE_ANY_RE.search(clean)
                c_code = m_code.group(1) if m_code else None
                c_alias = (alias_map.get(c_code) if c_code else None) or c_code or "Timetable"
                if low.startswith("class added"):
                    chg, t_lbl = "new", f"{c_alias} · Class Added"
                elif low.startswith("class removed"):
                    chg, t_lbl = "removed", f"{c_alias} · Class Cancelled"
                else:
                    chg, t_lbl = "updated", f"{c_alias} · Schedule Updated"
                b_val, a_val = None, None
                arrow_sep = "→" if "→" in clean else ("->" if "->" in clean else None)
                if arrow_sep:
                    parts_arrow = clean.split(":", 1)[-1].split(arrow_sep, 1)
                    if len(parts_arrow) == 2:
                        b_val = parts_arrow[0].strip()
                        a_val = parts_arrow[1].strip()
                _add_event(
                    tab=tab_lbl,
                    kind="timetable",
                    severity="attention",
                    change=chg,
                    title=t_lbl,
                    detail=clean,
                    before=b_val,
                    after=a_val,
                    course_code=c_code,
                    target_tab="timetable",
                )

        # 2d-ter. Domain-vetted attention_items (downgrade generic raw diff text from evaluate_general_tab / chrome)
        for att_item in r.attention_items or []:
            att_clean = " ".join(str(att_item).split()).strip()
            att_low = att_clean.lower()
            if not att_clean:
                continue
            if "crawl failed" in att_low:
                continue
            # Avoid duplicating structured attendance/fee alerts already emitted in sections 1 and 3
            if "low attendance:" in att_low and curr_courses_map:
                continue
            if any(k in att_low for k in ("fee ", "fees", "dues", "pending payment")) and fee_alerts:
                continue
            raw_body = att_clean.split(":", 1)[-1].strip() if ":" in att_clean else att_clean
            is_raw_general = att_clean.startswith("🔔 Update Alert")
            is_tt_tab_raw = is_raw_general and any(k in tab_lower for k in ("time table", "timetable", "schedule"))
            is_chrome_wrapped = bool(ContentAnalyzer.classify_chrome_or_tier_line(raw_body))
            if (is_raw_general or is_chrome_wrapped) and ContentAnalyzer.is_ignorable_diff_line(raw_body):
                tab_consumed.add(raw_body.lower())
                for nl in r.new_lines:
                    nl_clean = " ".join(nl.split()).strip().lower()
                    if nl_clean and (nl_clean == att_low or nl_clean == raw_body.lower() or nl_clean in att_low):
                        tab_consumed.add(nl_clean)
                continue
            if is_chrome_wrapped or is_tt_tab_raw:
                _add_event(
                    tab=tab_lbl,
                    kind="other",
                    severity="minor",
                    change="updated",
                    title=f"{tab_lbl} · Page Update",
                    detail=raw_body,
                    target_tab=_default_target_tab(r.tab_name, "other"),
                )
                for nl in r.new_lines:
                    nl_clean = " ".join(nl.split()).strip().lower()
                    if nl_clean and (nl_clean == att_low or nl_clean == raw_body.lower() or nl_clean in att_low):
                        tab_consumed.add(nl_clean)
                continue
            if is_raw_general:
                _add_event(
                    tab=tab_lbl,
                    kind="other",
                    severity="info",
                    change="updated",
                    title=f"{tab_lbl} · Update Notice",
                    detail=raw_body,
                    target_tab=_default_target_tab(r.tab_name, "other"),
                )
                for nl in r.new_lines:
                    nl_clean = " ".join(nl.split()).strip().lower()
                    if nl_clean and (nl_clean == att_low or nl_clean == raw_body.lower() or nl_clean in att_low):
                        tab_consumed.add(nl_clean)
                continue
            m_code = _COURSE_CODE_ANY_RE.search(att_clean)
            c_code = m_code.group(1) if m_code else None
            c_alias = (alias_map.get(c_code) if c_code else None) or c_code or tab_lbl
            if "attendance" in att_low:
                a_kind, a_target, a_title = "attendance", "overview", f"{c_alias} · Attendance Alert"
            elif any(k in att_low for k in ("exam", "admit", "hall ticket", "seating", "date sheet", "datesheet")) or "exam" in tab_lower:
                a_kind, a_target, a_title = "exam", "exams", f"{c_alias} · Exam Notice"
            elif "result" in att_low or "result" in tab_lower:
                a_kind, a_target, a_title = "result", "exams", f"{c_alias} · Result Notice"
            elif any(k in att_low for k in ("fee", "dues", "payment")):
                a_kind, a_target, a_title = "fee", "fees", "Fee Alert"
            else:
                a_kind, a_target, a_title = "other", _default_target_tab(r.tab_name, "other"), f"{tab_lbl} · Urgent Update"
            _add_event(
                tab=tab_lbl,
                kind=a_kind,
                severity="attention",
                change="updated",
                title=a_title,
                detail=att_clean,
                course_code=c_code,
                target_tab=a_target,
            )
            for nl in r.new_lines:
                nl_clean = " ".join(nl.split()).strip().lower()
                if nl_clean and (nl_clean == att_low or nl_clean in att_low):
                    tab_consumed.add(nl_clean)

        # 2c. Examination Result tab real content updates
        if "result" in tab_lower:
            real_res_lines = [
                ln.strip()
                for ln in r.new_lines
                if ln.strip()
                and not ContentAnalyzer.is_ignorable_diff_line(ln)
                and not ContentAnalyzer.classify_chrome_or_tier_line(ln)
            ]
            for ln in real_res_lines:
                tab_consumed.add(ln.lower())
                m_code = _COURSE_CODE_ANY_RE.search(ln)
                c_code = m_code.group(1) if m_code else None
                _add_event(
                    tab=tab_lbl,
                    kind="result",
                    severity="attention",
                    change="new",
                    title="Examination Result Published",
                    detail=ln,
                    course_code=c_code,
                    target_tab="exams",
                )

        # 2d. Real Faculty notices (excluding static portal chrome)
        if any(k in tab_lower for k in ("faculty", "mentor", "teacher")):
            real_fac_lines = [
                ln.strip()
                for ln in r.new_lines
                if ln.strip()
                and not ContentAnalyzer.is_ignorable_diff_line(ln)
                and not ContentAnalyzer.classify_chrome_or_tier_line(ln)
            ]
            for ln in real_fac_lines:
                tab_consumed.add(ln.lower())
                _add_event(
                    tab=tab_lbl,
                    kind="faculty",
                    severity="attention" if any(k in ln.lower() for k in ("cancel", "reschedul", "absent", "notice", "feedback")) else "info",
                    change="new",
                    title="Faculty Update",
                    detail=ln,
                    target_tab="overview",
                )

        # 2d-bis. Holiday / Calendar additions
        if any(k in tab_lower for k in ("calendar", "holiday")) and r.holidays:
            for hol in r.holidays:
                h_name_l = hol.name.strip().lower()
                if any(h_name_l in ln.lower() for ln in r.new_lines):
                    tab_consumed.add(h_name_l)
                    _add_event(
                        tab=tab_lbl,
                        kind="holiday",
                        severity="info",
                        change="new",
                        title=f"Holiday · {hol.name}",
                        detail=f"{hol.name} ({hol.date_str})",
                        after=hol.date_str,
                        target_tab="timetable",
                    )

        # 2e. Remaining lines: never silently drop non-ignorable lines; route chrome/tiers/unknowns to severity='minor'
        for line in r.new_lines:
            clean = " ".join(line.split()).strip()
            low = clean.lower()
            if not clean or ContentAnalyzer.is_ignorable_diff_line(clean):
                continue
            if low in tab_consumed or low in explained_tokens:
                continue
            cls_tag = ContentAnalyzer.classify_chrome_or_tier_line(clean)
            if cls_tag == "tier":
                _add_event(
                    tab=tab_lbl,
                    kind="other",
                    severity="minor",
                    change="updated",
                    title="Attendance Tier Summary",
                    detail=clean,
                    target_tab="overview",
                )
            elif cls_tag == "chrome":
                _add_event(
                    tab=tab_lbl,
                    kind="other",
                    severity="minor",
                    change="updated",
                    title=f"{tab_lbl} · Portal Label",
                    detail=clean,
                    target_tab=_default_target_tab(r.tab_name, "other"),
                )
            else:
                _add_event(
                    tab=tab_lbl,
                    kind="other",
                    severity="minor",
                    change="updated",
                    title=f"{tab_lbl} · Page Update",
                    detail=clean,
                    target_tab=_default_target_tab(r.tab_name, "other"),
                )

    # 3. Fee status events (from explicit fee_alerts / old_fees vs new_fees)
    seen_fee_msgs: set[str] = set()
    if old_fees and new_fees and old_fees.get("status") and new_fees.get("status") != old_fees.get("status"):
        b_fee = str(old_fees.get("status"))
        a_fee = str(new_fees.get("status"))
        seen_fee_msgs.add(a_fee.lower())
        _add_event(
            tab="Fee Details",
            kind="fee",
            severity="attention",
            change="updated",
            title="Fee Status Changed",
            detail=f"Fee status {b_fee} → {a_fee}",
            before=b_fee,
            after=a_fee,
            target_tab="fees",
        )
    for fa in fee_alerts or []:
        clean_fa = re.sub(r"<[^>]+>", "", str(fa)).strip()
        if clean_fa and clean_fa.lower() not in seen_fee_msgs:
            seen_fee_msgs.add(clean_fa.lower())
            _add_event(
                tab="Fee Details",
                kind="fee",
                severity="attention",
                change="updated",
                title="Fee Alert",
                detail=clean_fa,
                target_tab="fees",
            )

    sev_rank = {"attention": 0, "info": 1, "minor": 2}
    ordered = sorted(
        events_by_id.values(),
        key=lambda ev: (
            sev_rank.get(ev["severity"], 9),
            ev["kind"],
            ev.get("course_code") or "",
            ev["title"],
            ev["id"],
        ),
    )
    return ordered


def format_attention_push_lines(events: List[Dict[str, Any]]) -> List[str]:
    """Format strictly severity='attention' events as clean 1-sentence HTML lines for push alerts."""
    lines: List[str] = []
    for ev in events or []:
        if ev.get("severity") != "attention":
            continue
        kind = (ev.get("kind") or "other").capitalize()
        code = ev.get("course_code")
        title = ev.get("title") or kind
        detail = ev.get("detail") or ""
        if code and ev.get("kind") == "attendance":
            risk_note = ", below 75%, debarment risk" if "75%" in title else ""
            lines.append(f"• <b>Attendance:</b> <code>{code}</code> {detail}{risk_note}")
        elif code:
            lines.append(f"• <b>{kind} (<code>{code}</code>):</b> {detail or title}")
        else:
            lines.append(f"• <b>{kind}:</b> {detail or title}")
    return lines
