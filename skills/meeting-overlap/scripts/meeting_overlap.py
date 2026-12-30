"""Find fixed local starts that fit every week of an international meeting."""
import argparse
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from functools import lru_cache
import json
from pathlib import Path
import re
import sys
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def unique_keys(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("Duplicate JSON field")
        result[key] = value
    return result


def parse_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Use YYYY-MM-DD for dates")
    return date.fromisoformat(value)


def clock(text):
    if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", text):
        raise ValueError("Hours must use HH:MM-HH:MM, e.g. 09:00-17:30")
    return int(text[:2]) * 60 + int(text[3:])


@dataclass
class Person:
    name: str
    zone: ZoneInfo
    shifts: list
    off: set

    def available(self, local):
        if local.date() in self.off:
            return False
        minute = local.hour * 60 + local.minute
        return any(a <= minute < b for a, b in self.shifts[local.weekday()])


def parse_person(row):
    required = {"name", "zone", "days", "hours"}
    if not isinstance(row, dict) or not required <= row.keys() <= required | {"off"}:
        raise ValueError("Use name, zone, days, hours and optionally off for each person")
    name, zone, days, hours = (row[k] for k in ("name", "zone", "days", "hours"))
    if not isinstance(name, str) or not name.isprintable() or not 1 <= len(name.strip()) <= 64:
        raise ValueError("Provide a printable label of 1 to 64 characters")
    if not isinstance(zone, str) or not re.fullmatch(r"UTC|[A-Za-z_]+(?:/[A-Za-z0-9_+-]+)+", zone):
        raise ValueError("Use UTC or an IANA zone such as Asia/Shanghai")
    try:
        tz = ZoneInfo(zone)
    except ZoneInfoNotFoundError:
        raise ValueError(f"Unknown or unavailable zone {zone}. Check spelling and installed tzdata.") from None
    if not isinstance(days, list) or not 1 <= len(days) <= 7 or any(
        type(d) is not int or not 1 <= d <= 7 for d in days
    ) or len(set(days)) != len(days):
        raise ValueError("Use unique ISO weekdays from 1 (Mon) to 7 (Sun)")
    if not isinstance(hours, list) or not 1 <= len(hours) <= 12:
        raise ValueError("Provide 1 to 12 working intervals")
    shifts = [[] for _ in range(7)]
    for item in hours:
        if not isinstance(item, str) or item.count("-") != 1:
            raise ValueError("Use HH:MM-HH:MM for each interval")
        left, right = item.split("-")
        start, end = clock(left), 1440 if right == "24:00" else clock(right)
        if start == end:
            raise ValueError("Empty interval. For a whole day use 00:00-24:00")
        for day in days:
            if end < start:
                shifts[day - 1].append((start, 1440))
                shifts[day % 7].append((0, end))
            else:
                shifts[day - 1].append((start, end))
    off = row.get("off", [])
    if not isinstance(off, list):
        raise ValueError("off must be a list of local dates")
    return Person(name.strip(), tz, shifts, {parse_date(d) for d in off})


def anchor_start(wall, tz):
    # A gap or fold has no unique start. Attaching tzinfo alone silently chooses one.
    first = wall.replace(tzinfo=tz, fold=0)
    if first.utcoffset() != first.replace(fold=1).utcoffset():
        return None
    return first.astimezone(UTC)


def day_options(day, people, minutes, step):
    @lru_cache(maxsize=2048)
    def everyone_free(instant):
        return all(p.available(instant.astimezone(p.zone)) for p in people)

    duration = timedelta(minutes=minutes)
    ticks = [timedelta(minutes=m) for m in range(minutes)]
    result = {}
    for offset in range(0, 1440, step):
        wall = datetime.combine(day, time.min) + timedelta(minutes=offset)
        start = anchor_start(wall, people[0].zone)
        if start is None or not all(everyone_free(start + tick) for tick in ticks):
            continue
        end = start + duration
        # Exclude even a change at the exact end, avoiding misleading wall-clock lengths.
        if any(start.astimezone(p.zone).utcoffset() != end.astimezone(p.zone).utcoffset()
               for p in people):
            continue
        result[wall.strftime("%H:%M")] = start
    return result


def occurrence(start, people, minutes):
    end = start + timedelta(minutes=minutes)
    return {
        "utc": start.strftime("%Y-%m-%dT%H:%MZ"),
        "local": [
            {"name": p.name, "zone": p.zone.key,
             "start": start.astimezone(p.zone).isoformat(timespec="minutes"),
             "end": end.astimezone(p.zone).isoformat(timespec="minutes")}
            for p in people
        ],
    }


def plan(spec):
    if not isinstance(spec, dict) or set(spec) != {"start_date", "weeks", "minutes", "step", "people"}:
        raise ValueError("Expected start_date, weeks, minutes, step and people")
    day = parse_date(spec["start_date"])
    if not 2000 <= day.year <= 2099:
        raise ValueError("Start year must be in 2000-2099")
    count, minutes, step = spec["weeks"], spec["minutes"], spec["step"]
    if type(count) is not int or not 1 <= count <= 12:
        raise ValueError("weeks must be 1 to 12")
    if type(minutes) is not int or not 1 <= minutes <= 480:
        raise ValueError("minutes must be 1 to 480")
    if type(step) is not int or step not in (5, 10, 15, 20, 30, 60):
        raise ValueError("step must be 5, 10, 15, 20, 30 or 60 minutes")
    if not isinstance(spec["people"], list) or not 2 <= len(spec["people"]) <= 20:
        raise ValueError("Provide 2 to 20 participants with the anchor first")
    people = [parse_person(p) for p in spec["people"]]
    if len({p.name.casefold() for p in people}) != len(people):
        raise ValueError("Use distinct participant labels")

    dates = [day + timedelta(weeks=i) for i in range(count)]
    options = [day_options(d, people, minutes, step) for d in dates]
    common = sorted(set.intersection(*(set(o) for o in options)))
    return {
        "anchor": people[0].zone.key,
        "people": [{"name": p.name, "zone": p.zone.key} for p in people],
        "minutes": minutes, "step": step,
        "weeks": [{"date": d.isoformat(), "starts": list(o)} for d, o in zip(dates, options)],
        "slots": [
            {"time": t, "occurrences": [occurrence(o[t], people, minutes) for o in options]}
            for t in common
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("team", type=Path, help="UTF-8 JSON with local availability")
    parser.add_argument("--html", type=Path, help="write an offline report to a new file")
    args = parser.parse_args()
    try:
        with args.team.open("rb") as stream:
            raw = stream.read(262145)
        if len(raw) > 262144:
            raise ValueError("Schedule exceeds 256 KiB")
        result = plan(json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_keys))
        if args.html:
            from meeting_report import render
            report = render(result)
            with args.html.open("x", encoding="utf-8") as target:
                target.write(report)
        print(json.dumps(result, separators=(",", ":")))
    except (OSError, ValueError, RecursionError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
