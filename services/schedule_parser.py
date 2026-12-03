"""
Deterministic California Schedule Parser for Sofia Lin Google Calendar Events.
Parses human windows ("8-10 AM", "tomorrow 2-4 PM", "manana 10-12 PM",
"lunes 4-6 PM", ISO dates, or ASAP) in America/Los_Angeles timezone.
"""
import re
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple
from zoneinfo import ZoneInfo

try:
    PT_TZ = ZoneInfo("America/Los_Angeles")
except Exception:
    PT_TZ = timezone(timedelta(hours=-8))

_WEEKDAY_MAP = {
    "monday": 0, "lunes": 0,
    "tuesday": 1, "martes": 1,
    "wednesday": 2, "miercoles": 2, "miércoles": 2,
    "thursday": 3, "jueves": 3,
    "friday": 4, "viernes": 4,
    "saturday": 5, "sabado": 5, "sábado": 5,
    "sunday": 6, "domingo": 6,
}


def _parse_hour_minute(text: str) -> Optional[Tuple[int, int]]:
    """Extracts the starting (hour_24, minute) from strings like '8-10 AM', '2:30 PM', '14:00'."""
    lower = text.lower()

    # Window like "8-10 AM", "10-12 PM", "2-4 PM", "4-6 PM"
    win_match = re.search(
        r'\b(\d{1,2})(?::(\d{2}))?\s*(?:am|pm)?\s*(?:-|a|to|–|—)\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b',
        lower,
    )
    if win_match:
        h1 = int(win_match.group(1))
        m1 = int(win_match.group(2) or 0)
        h2 = int(win_match.group(3))
        ampm = win_match.group(5)
        if ampm == "pm":
            if h2 < 12 and h1 <= h2:
                h1 = (h1 % 12) + 12
            elif h1 < 8:
                h1 = (h1 % 12) + 12
        elif ampm == "am" and h1 == 12:
            h1 = 0
        elif not ampm and 1 <= h1 <= 7:
            h1 += 12
        if 0 <= h1 <= 23 and 0 <= m1 <= 59:
            return h1, m1

    # Single explicit time with am/pm: "2 pm", "10:30am"
    ampm_match = re.search(r'\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b', lower)
    if ampm_match:
        h = int(ampm_match.group(1))
        m = int(ampm_match.group(2) or 0)
        ap = ampm_match.group(3)
        if ap == "pm" and h < 12:
            h += 12
        elif ap == "am" and h == 12:
            h = 0
        if 0 <= h <= 23 and 0 <= m <= 59:
            return h, m

    # 24-hour time HH:MM
    hm_match = re.search(r'\b([01]?\d|2[0-3]):([0-5]\d)\b', lower)
    if hm_match:
        return int(hm_match.group(1)), int(hm_match.group(2))

    return None


def parse_scheduled_window(
    scheduled_time: str,
    is_emergency: bool = False,
    now_pt: Optional[datetime] = None,
) -> Tuple[datetime, datetime]:
    """
    Returns (start_dt, end_dt) timezone-aware in America/Los_Angeles (2-hour window).
    """
    ref = now_pt.astimezone(PT_TZ) if now_pt else datetime.now(PT_TZ)
    raw = str(scheduled_time or "").strip()
    lower = raw.lower()

    if is_emergency or any(k in lower for k in ("asap", "inmediato", "emergencia", "right now", "ahora mismo")):
        start_dt = (ref + timedelta(minutes=15)).replace(second=0, microsecond=0)
        return start_dt, start_dt + timedelta(hours=2)

    # 1. Explicit ISO datetime or date: YYYY-MM-DD[T ]HH:MM
    iso_dt_match = re.search(r'(\d{4})-(\d{2})-(\d{2})[T\s](\d{2}):(\d{2})', raw)
    if iso_dt_match:
        y, mo, d, hh, mm = map(int, iso_dt_match.groups())
        try:
            start_dt = datetime(y, mo, d, hh, mm, tzinfo=PT_TZ)
            return start_dt, start_dt + timedelta(hours=2)
        except ValueError:
            pass

    parsed_hm = _parse_hour_minute(raw)

    iso_date_match = re.search(r'(\d{4})-(\d{2})-(\d{2})', raw)
    if iso_date_match:
        y, mo, d = map(int, iso_date_match.groups())
        hh, mm = parsed_hm if parsed_hm else (9, 0)
        try:
            start_dt = datetime(y, mo, d, hh, mm, tzinfo=PT_TZ)
            return start_dt, start_dt + timedelta(hours=2)
        except ValueError:
            pass

    # 2. Relative day keywords: today/hoy, tomorrow/manana, weekdays
    target_date = ref.date()
    explicit_day_found = False

    if any(k in lower for k in ("tomorrow", "manana", "mañana")):
        target_date = ref.date() + timedelta(days=1)
        explicit_day_found = True
    elif any(k in lower for k in ("today", "hoy")):
        target_date = ref.date()
        explicit_day_found = True
    else:
        for word, wd in _WEEKDAY_MAP.items():
            if re.search(r'\b' + re.escape(word) + r'\b', lower):
                delta = (wd - ref.weekday()) % 7
                if delta == 0 and parsed_hm:
                    cand = datetime(ref.year, ref.month, ref.day, parsed_hm[0], parsed_hm[1], tzinfo=PT_TZ)
                    if cand <= ref:
                        delta = 7
                elif delta == 0:
                    delta = 7
                target_date = ref.date() + timedelta(days=delta)
                explicit_day_found = True
                break

    if parsed_hm:
        start_dt = datetime(target_date.year, target_date.month, target_date.day, parsed_hm[0], parsed_hm[1], tzinfo=PT_TZ)
        if not explicit_day_found and start_dt <= ref:
            start_dt = start_dt + timedelta(days=1)
        return start_dt, start_dt + timedelta(hours=2)

    if explicit_day_found:
        start_dt = datetime(target_date.year, target_date.month, target_date.day, 9, 0, tzinfo=PT_TZ)
        return start_dt, start_dt + timedelta(hours=2)

    # 3. Safe fallback when no parseable date/window is present
    start_dt = (ref + timedelta(hours=1)).replace(second=0, microsecond=0)
    return start_dt, start_dt + timedelta(hours=2)
