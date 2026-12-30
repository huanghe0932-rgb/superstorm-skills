---
name: meeting-overlap
description: Find meeting starts that fit local working hours across time zones for one date or a weekly series. Check daylight saving shifts, overnight hours, split shifts and days off. 跨时区排期、每周例会、夏令时错位。
---

# Meeting overlap

Use the first participant's time zone to anchor the date, weekday and recurring start. Confirm the anchor, first meeting date, number of weeks, duration and working windows when unclear. Use explicit IANA time zones instead of ambiguous abbreviations like CST. Use team labels rather than personal details where possible.

## Run locally

Copy [the sample](examples/team.json) to a new UTF-8 JSON file and replace the synthetic entries with the agreed constraints. Keep both scripts together. Use Python 3.11+ with an IANA time zone database. If the system lacks one, as on many Windows setups, the Python environment needs the [tzdata package](https://pypi.org/project/tzdata/).

From this skill directory, run the example with a fresh output name.

```sh
python scripts/meeting_overlap.py examples/team.json --html review.html
```

For real input, pass the selected file instead. Omit `--html` for JSON only. Keep reports private since they show local working patterns. The script works offline and never reads calendars, books meetings or sends invitations.

## Input rules

- `start_date` is the first meeting date in the anchor zone, YYYY-MM-DD, starting in 2000–2099. `weeks` is 1–12 including the first date. Use 1 for a single day.
- `minutes` is the full duration, 1–480. `step` is the candidate start interval from local midnight, one of 5, 10, 15, 20, 30 or 60 minutes. A coarse grid may miss short windows.
- `people` lists 2–20 entries, anchor first. Each needs a distinct `name`, a `zone` such as `Asia/Shanghai` or `UTC`, ISO weekdays `days` (Monday 1 through Sunday 7) and 1–12 local intervals `hours` applying to each listed day.
- For lunch breaks use separate intervals like `["09:00-12:00","13:00-17:00"]`. A shift like `22:00-02:00` belongs to the weekday it starts. Use `00:00-24:00` for a full day.
- Optional `off` lists excluded local dates, for example `["2026-03-09"]`. It blocks only those calendar dates, including any overnight spill into them. Holidays, appointments and travel are never inferred.

## Interpret results

`slots` contains only starts that work every week. Each occurrence gives UTC and each person's local date, time and offset. End times may equal closing time. The tool skips missing or repeated anchor starts and meetings crossing an offset change in any zone, including at the exact end.

Show the anchor and duration, plus local dates and times wherever the clock or date changes. If `slots` is empty, inspect `weeks[].starts` for one-off options in the anchor zone. Call out a blocked date or conflicting weeks before suggesting any relaxed constraints. An empty result is valid. Input errors and existing report paths exit with code 2.

The sample has one fixed London start, 14:00, over five Mondays. New York starts at 09:00, then 10:00 for three weeks, then 09:00. Shanghai shifts from 22:00 to 21:00 on the last date.
