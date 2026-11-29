"""Read upcoming events from an iCalendar (.ics) feed, such as a Google Calendar.

A repeating event is returned once, with its repeat rule as text, instead of
once for every date it falls on.
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

TEXT_FIELDS = ("SUMMARY", "LOCATION", "DESCRIPTION")


def _unescape(value: str) -> str:
    return re.sub(r"\\(.)", lambda m: "\n" if m[1] in "nN" else m[1], value)


def _when(value: str, params: str, default_tz: ZoneInfo) -> datetime:
    if re.fullmatch(r"\d{8}", value):  # an all-day event
        return datetime.strptime(value, "%Y%m%d").replace(tzinfo=default_tz)
    if value.endswith("Z"):
        return datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    tz = default_tz
    named = re.search(r'TZID="?([^";:]+)', params)
    if named:
        try:
            tz = ZoneInfo(named[1])
        except (KeyError, ValueError, OSError):
            pass  # an unknown zone name, so use the owner's
    return datetime.strptime(value, "%Y%m%dT%H%M%S").replace(tzinfo=tz)


def _ended(event: dict, now: datetime, tz: ZoneInfo) -> bool:
    rule = event.get("RRULE", ("", ""))[1]
    if rule:
        until = re.search(r"UNTIL=(\d{8}(?:T\d{6}Z?)?)", rule)
        return bool(until) and _when(until[1], "", tz) + timedelta(days=1) < now
    return event["end"] < now


def upcoming(feed: str, now: datetime, tz: ZoneInfo, days: int = 14) -> list[dict]:
    """Events that haven't ended and start within `days`, plus active repeating ones."""
    if "BEGIN:VCALENDAR" not in feed:
        raise ValueError("not a calendar feed")
    lines = re.sub(r"\r?\n[ \t]", "", feed).splitlines()
    found, event, depth = [], None, 0
    for line in lines:
        if line == "BEGIN:VEVENT":
            event, depth = {}, 0
        elif line == "END:VEVENT" and event is not None:
            found.append(event)
            event = None
        elif event is not None and line.startswith("BEGIN:"):
            depth += 1  # skip alarms and other parts inside an event
        elif event is not None and line.startswith("END:"):
            depth -= 1
        elif event is not None and depth == 0:
            # A colon inside a quoted parameter doesn't end the property's name.
            m = re.match(r'([A-Za-z-]+)((?:;[^=:;]+=(?:"[^"]*"|[^":;]*))*):(.*)', line)
            if m:
                event.setdefault(m[1].upper(), (m[2], m[3]))

    result = []
    for e in found:
        if "DTSTART" not in e or e.get("STATUS", ("", ""))[1].upper() == "CANCELLED":
            continue
        try:
            start = _when(e["DTSTART"][1], e["DTSTART"][0], tz)
            all_day = len(e["DTSTART"][1]) == 8
            if "DTEND" in e:
                e["end"] = _when(e["DTEND"][1], e["DTEND"][0], tz)
            else:
                e["end"] = start + timedelta(days=1 if all_day else 0)
            repeats = e.get("RRULE", ("", ""))[1]
            if _ended(e, now, tz) or start > now + timedelta(days=days):
                continue
        except ValueError:
            print("skipped a calendar event with a date I can't read", flush=True)
            continue
        text = {k: _unescape(e.get(k, ("", ""))[1]).strip() for k in TEXT_FIELDS}
        identity = [e.get("UID", ("", ""))[1], e.get("RECURRENCE-ID", ("", ""))[1], e["DTSTART"][1],
                    e["end"].isoformat(), repeats, *text.values()]
        result.append({
            "id": hashlib.sha256("\0".join(identity).encode()).hexdigest()[:24],  # changes when the event does
            "start": start.astimezone(tz), "end": e["end"].astimezone(tz), "all_day": all_day, "repeats": repeats,
            "title": text["SUMMARY"] or "(no title)", "place": text["LOCATION"], "notes": text["DESCRIPTION"],
        })
    return sorted(result, key=lambda x: x["start"])
