"""Black-box checks for weekly overlap using synthetic schedules."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SKILL = Path(__file__).resolve().parents[1] / "skills" / "meeting-overlap"
SCRIPT = SKILL / "scripts" / "meeting_overlap.py"


class MeetingOverlapTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name) / "团队 1.json"
        self.report = Path(tmp.name) / "review.html"
        self.host = dict(name="London", zone="Europe/London", days=[1], hours=["13:00-16:00"])
        self.guest = dict(name="New York", zone="America/New_York", days=[1], hours=["09:00-11:00"])
        self.team = dict(start_date="2026-03-02", weeks=1, minutes=30, step=30,
                         people=[self.host, self.guest])

    def invoke(self, *, html=False, error=False):
        original = json.dumps(self.team, ensure_ascii=False).encode("utf-8")
        self.source.write_bytes(original)
        args = ["--html", str(self.report)] if html else []
        result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(SCRIPT), str(self.source), *args],
            cwd=self.source.parent, capture_output=True, encoding="utf-8", timeout=15,
        )
        self.assertEqual(self.source.read_bytes(), original)
        self.assertEqual(result.returncode, 2 if error else 0, result.stderr)
        if error:
            self.assertNotIn("Traceback", result.stderr)
            return
        return json.loads(result.stdout)

    def test_shared_starts_during_different_dst_weeks(self):
        self.team["weeks"] = 3
        data = self.invoke()
        self.assertEqual([w["date"] for w in data["weeks"]],
                         ["2026-03-02", "2026-03-09", "2026-03-16"])
        early = ["13:00", "13:30", "14:00", "14:30"]
        self.assertEqual([w["starts"] for w in data["weeks"]],
                         [["14:00", "14:30", "15:00", "15:30"], early, early])
        self.assertEqual([s["time"] for s in data["slots"]], ["14:00", "14:30"])
        meetings = data["slots"][1]["occurrences"]
        self.assertEqual([m["local"][1]["start"] for m in meetings],
                         ["2026-03-02T09:30-05:00", "2026-03-09T10:30-04:00",
                          "2026-03-16T10:30-04:00"])
        self.assertEqual(meetings[1]["local"][1]["end"], "2026-03-09T11:00-04:00")

    def test_fixed_host_time_can_move_in_utc(self):
        self.team.update(weeks=2, people=[self.guest, self.host])
        slot = self.invoke()["slots"][0]
        self.assertEqual(slot["time"], "09:00")
        self.assertEqual([m["utc"] for m in slot["occurrences"]],
                         ["2026-03-02T14:00Z", "2026-03-09T13:00Z"])

    def test_off_date_removes_series_but_preserves_other_weeks(self):
        self.team["weeks"] = 2
        self.guest["off"] = ["2026-03-09"]
        data = self.invoke()
        self.assertTrue(data["weeks"][0]["starts"])
        self.assertEqual(data["weeks"][1]["starts"], [])
        self.assertEqual(data["slots"], [])

    def test_gap_inside_meeting_and_exact_end_boundary(self):
        self.host["hours"] = ["14:00-14:45", "14:50-15:45"]
        self.team.update(minutes=45, step=15)
        slots = self.invoke()["slots"]
        self.assertEqual([s["time"] for s in slots], ["14:00", "15:00"])

    def test_overnight_shift_and_actual_local_day_off(self):
        self.host.update(zone="Asia/Shanghai", hours=["07:00-09:00"])
        self.guest.update(zone="Europe/London", days=[7], hours=["22:00-02:00"])
        self.team["minutes"] = 60
        slots = self.invoke()["slots"]
        self.assertEqual([s["time"] for s in slots], ["07:00", "07:30", "08:00"])
        local = slots[1]["occurrences"][0]["local"][1]
        self.assertEqual(local["start"], "2026-03-01T23:30+00:00")
        self.assertEqual(local["end"], "2026-03-02T00:30+00:00")
        self.guest["off"] = ["2026-03-02"]
        self.assertEqual([s["time"] for s in self.invoke()["slots"]], ["07:00"])

    def test_fractional_offset_and_end_at_midnight(self):
        self.host.update(zone="Asia/Kathmandu", hours=["23:15-24:00"])
        self.guest.update(zone="Europe/London", hours=["17:30-18:15"])
        self.team.update(minutes=45, step=15)
        slots = self.invoke()["slots"]
        self.assertEqual([s["time"] for s in slots], ["23:15"])
        meeting = slots[0]["occurrences"][0]
        self.assertEqual(meeting["utc"], "2026-03-02T17:30Z")
        self.assertEqual(meeting["local"][0]["end"], "2026-03-03T00:00+05:45")

    def test_host_skips_missing_and_ambiguous_starts(self):
        self.host.update(zone="America/New_York", days=[7], hours=["00:00-04:00"])
        self.guest.update(zone="Europe/London", days=[7], hours=["00:00-12:00"])
        for date, expected in (
            ("2026-03-08", ["00:00", "00:30", "01:00", "03:00", "03:30"]),
            ("2026-11-01", ["00:00", "00:30", "02:00", "02:30", "03:00", "03:30"]),
        ):
            with self.subTest(date=date):
                self.team["start_date"] = date
                self.assertEqual(self.invoke()["weeks"][0]["starts"], expected)

    def test_guest_clock_change_at_exact_end(self):
        self.host.update(days=[7], hours=["06:00-08:00"])
        self.guest.update(days=[7], hours=["00:00-05:00"])
        self.team["start_date"] = "2026-03-08"
        self.assertEqual(self.invoke()["weeks"][0]["starts"], ["06:00", "07:00", "07:30"])

    def test_html_keeps_names_literal_and_paths_private(self):
        self.guest["name"] = "<b>客户 & Team</b>"
        self.invoke(html=True)
        html = self.report.read_text(encoding="utf-8")
        self.assertIn("&lt;b&gt;客户 &amp; Team&lt;/b&gt;", html)
        self.assertNotIn("<b>客户", html)
        self.assertNotIn(str(self.source.parent), html)

    def test_invalid_schedules_leave_no_report(self):
        original = self.team.copy()
        for change in (dict(weeks=13), dict(minutes=0), dict(step=7), dict(weeks=True),
                       dict(start_date="2026-02-29"), dict(people=[self.host])):
            with self.subTest(change=change):
                self.team = {**original, **change}
                self.invoke(html=True, error=True)
                self.assertFalse(self.report.exists())
        self.team = original
        for change in (dict(zone="Unknown/City"), dict(days=[0]), dict(hours=["11:00-24:01"]),
                       dict(off=["2026-09-31"])):
            with self.subTest(change=change):
                self.team["people"] = [self.host, {**self.guest, **change}]
                self.invoke(html=True, error=True)
                self.assertFalse(self.report.exists())

    def test_existing_report_is_not_replaced(self):
        self.report.write_bytes(b"prior selection")
        self.invoke(html=True, error=True)
        self.assertEqual(self.report.read_bytes(), b"prior selection")


if __name__ == "__main__":
    unittest.main()
