#!/usr/bin/env python3
"""Convert TLDRMail event_info JSON into an iCalendar (.ics) file.

Input is either the full TLDRMail response ({"data": {"event_info": [...]}}),
a {"event_info": [...]} object, or a bare list of events. Each event uses the
TLDRMail fields: title, location, description, start_dateTime, end_dateTime.

Usage: python3 events_to_ics.py events.json [-o out.ics]
Standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone


def load_events(payload: object) -> list[dict]:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        if isinstance(payload.get("data"), dict):
            payload = payload["data"]
        events = payload.get("event_info")
        if isinstance(events, list):
            return events
    raise ValueError("expected a list of events or an object with event_info")


def parse_dt(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        # Floating time: keep it as UTC rather than guessing a zone.
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def escape(text: object) -> str:
    return (
        str(text or "")
        .replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def fold(line: str) -> str:
    """Fold a content line at 75 octets, as RFC 5545 requires."""
    raw = line.encode()
    if len(raw) <= 75:
        return line
    parts, chunk = [], b""
    for char in line:
        encoded = char.encode()
        if len(chunk) + len(encoded) > (75 if not parts else 74):
            parts.append(chunk.decode())
            chunk = b""
        chunk += encoded
    parts.append(chunk.decode())
    return "\r\n ".join(parts)


def stamp(value: datetime) -> str:
    return value.strftime("%Y%m%dT%H%M%SZ")


def build_calendar(events: list[dict]) -> tuple[str, int, list[str]]:
    now = stamp(datetime.now(timezone.utc))
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//TLDRMail//tldrmail skill//EN",
        "CALSCALE:GREGORIAN",
    ]
    skipped: list[str] = []
    written = 0
    for event in events:
        title = event.get("title") or "Untitled event"
        start = parse_dt(event.get("start_dateTime"))
        if start is None:
            skipped.append(str(title))
            continue
        end = parse_dt(event.get("end_dateTime"))
        if end is None or end <= start:
            end = start + timedelta(hours=1)
        uid_source = f"{title}|{stamp(start)}|{event.get('location', '')}"
        uid = hashlib.sha256(uid_source.encode()).hexdigest()[:32] + "@tldrmail"
        lines += [
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"DTSTAMP:{now}",
            f"DTSTART:{stamp(start)}",
            f"DTEND:{stamp(end)}",
            f"SUMMARY:{escape(title)}",
        ]
        if event.get("location"):
            lines.append(f"LOCATION:{escape(event['location'])}")
        if event.get("description"):
            lines.append(f"DESCRIPTION:{escape(event['description'])}")
        lines.append("END:VEVENT")
        written += 1
    lines.append("END:VCALENDAR")
    return "\r\n".join(fold(line) for line in lines) + "\r\n", written, skipped


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("input", help="JSON file, or - for stdin")
    parser.add_argument("-o", "--output", default="tldrmail-events.ics")
    args = parser.parse_args()

    raw = sys.stdin.read() if args.input == "-" else open(args.input).read()
    events = load_events(json.loads(raw))
    calendar, written, skipped = build_calendar(events)
    with open(args.output, "w", newline="") as handle:
        handle.write(calendar)

    print(f"Wrote {written} event(s) to {args.output}")
    for title in skipped:
        print(f"Skipped (no valid start time): {title}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
