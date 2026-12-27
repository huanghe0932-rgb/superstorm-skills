"""Exercise the public CLI against local synthetic xmeml and empty media."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SKILL = Path(__file__).resolve().parents[1] / "skills" / "timeline-media-check"
CHECK = SKILL / "scripts" / "check_timeline.py"
EXAMPLES = SKILL / "examples"


class TimelineCheck(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.xml = self.base / "timeline.xml"
        self.media = self.base / "媒体 root"
        self.media.mkdir()
        self.html = self.base / "报告.html"

    def invoke(self, *args, code=0):
        result = subprocess.run(
            [sys.executable, "-B", *args], cwd=SKILL, capture_output=True, timeout=15,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        if code:
            self.assertFalse(result.stdout)
            self.assertNotIn(b"Traceback", result.stderr)
        return result.stdout

    def scan(self, *args):
        return json.loads(self.invoke(CHECK, self.xml, self.media, *args))

    def write_clips(self, *clips):
        rows = "".join(f"<clipitem>{c}</clipitem>" for c in clips)
        self.xml.write_text(
            f"<xmeml><sequence><media><video><track>{rows}</track></video></media>"
            "</sequence></xmeml>", encoding="utf-8"
        )

    def test_demo_report_and_fresh_paths(self):
        folder = self.base / "new demo"
        self.invoke(EXAMPLES / "make_demo.py", folder)
        self.invoke(EXAMPLES / "make_demo.py", folder, code=2)
        self.assertEqual(len(list(folder.glob("*/*"))), 3)
        self.assertTrue(all(p.stat().st_size == 0 for p in folder.glob("*/*")))
        args = (CHECK, EXAMPLES / "timeline.xml", folder, "--html", self.html)
        result = json.loads(self.invoke(*args))
        self.assertEqual(result["summary"], {
            "missing": 1, "candidate": 1, "ambiguous": 2, "path_match": 0, "unresolved": 0,
        })
        a, b, c, d = result["items"]
        self.assertEqual([a["track"], b["track"], c["track"], d["track"]], ["V1", "V1", "V2", "A1"])
        self.assertEqual((b["start_frame"], b["end_frame"]), (75, 150))
        self.assertEqual(a["candidates"], ["Card A/C0001.MP4", "Card B/C0001.MP4"])
        self.assertEqual(a["matching_parent_levels"], [1, 0])
        self.assertEqual(b["matching_parent_levels"], [0, 1])
        self.assertIn("采访.wav", self.html.read_text(encoding="utf-8"))
        self.html.write_text("keep", encoding="utf-8")
        self.invoke(*args, code=2)
        self.assertEqual(self.html.read_text(encoding="utf-8"), "keep")

    def test_file_reference_forward_and_path_types(self):
        photo = self.media / "图 片.png"
        photo.touch()
        (self.media / "Day").mkdir()
        (self.media / "Day" / "1.mov").touch()
        (self.media / "Café.mov").touch()
        self.write_clips(
            '<file id="x"/><start>-1</start>',
            f'<file id="x"><pathurl>{photo.as_uri()}</pathurl></file>',
            '<file><pathurl>Day/1.mov</pathurl></file>',
            '<file><pathurl>file://localhost/C%3A/reel/Cafe%CC%81.MOV</pathurl></file>',
        )
        rows = self.scan()["items"]
        self.assertEqual([r["status"] for r in rows], ["path_match"] * 3 + ["candidate"])
        self.assertEqual((rows[0]["start_frame"], rows[0]["end_frame"]), (-1, None))
        self.assertEqual(rows[0]["source"], photo.as_posix())
        self.assertEqual(rows[3]["source"], "C:/reel/Cafe\u0301.MOV")
        self.assertEqual(rows[3]["candidates"], ["Café.mov"])

    def test_ambiguous_even_with_one_delivered_copy(self):
        (self.media / "shot.mov").touch()
        self.write_clips(*[
            f"<file><pathurl>{card}/shot.mov</pathurl></file>" for card in ("A", "B")
        ])
        for row in self.scan()["items"]:
            self.assertEqual(row["status"], "ambiguous")
            self.assertEqual(row["reason"], "distinct_source_paths")

    def test_unknown_sources_network_and_conflicts(self):
        (self.media / "x.wav").touch()
        self.write_clips(
            "<name>x.wav</name>", '<file id="absent"/>',
            '<file id="c"><name>x.wav</name></file>', '<file id="c"><name>y.wav</name></file>',
            "<file><pathurl>file://host/share/x.wav</pathurl></file>",
            "<file><pathurl>https://invalid.example/x.wav</pathurl></file>",
            "<file><pathurl>../x.wav</pathurl></file>",
            "<file><pathurl>file:///a/%2e%2e/x.wav</pathurl></file>",
        )
        result = self.scan()
        self.assertEqual(result["summary"]["unresolved"], 8)
        self.assertFalse(any(row["candidates"] for row in result["items"]))

    def test_scope_and_escaping(self):
        outside = self.base / "outside.jpg"
        outside.write_bytes(b"preserve")
        self.write_clips(
            f"<name>&lt;script&gt;alert(1)&lt;/script&gt;</name><file><pathurl>{outside.as_uri()}</pathurl></file>",
            "<file><name>same.mov</name></file>",
        )
        (self.media / "same.mov").touch()
        result = self.scan("--html", self.html)
        self.assertEqual(result["summary"]["missing"], 1)
        self.assertEqual(result["summary"]["candidate"], 1)
        report = self.html.read_text(encoding="utf-8")
        self.assertIn("&lt;script&gt;", report)
        self.assertNotIn("<script>", report)
        self.assertEqual(outside.read_bytes(), b"preserve")

    def test_links_skipped(self):
        folder = self.base / "elsewhere"
        folder.mkdir()
        (folder / "other.wav").touch()
        try:
            (self.media / "alias").symlink_to(folder, target_is_directory=True)
        except OSError as exc:
            self.skipTest(f"Cannot create a local symlink: {exc}")
        self.write_clips("<file><name>other.wav</name></file>")
        result = self.scan()
        self.assertEqual(result["skipped_links"], 1)
        self.assertEqual(result["summary"]["missing"], 1)

    def test_bad_inputs(self):
        self.write_clips("<file><name>test.png</name></file>")
        valid = self.xml.read_text(encoding="utf-8")
        self.invoke(CHECK, self.xml, self.media, "--html", self.base / "bad.txt", code=2)
        self.invoke(CHECK, self.xml, self.xml, code=2)
        self.invoke(CHECK, self.xml, "//invalid.example/media", code=2)
        for xml in (
            "<xmeml", "<fcpxml/>", "<xmeml/>",
            '<!DOCTYPE xmeml SYSTEM "https://invalid.example/x.dtd">' + valid,
            '<!DOCTYPE xmeml [<!ENTITY test "test">]>' + valid,
        ):
            with self.subTest(xml=xml):
                self.xml.write_text(xml, encoding="utf-8")
                self.invoke(CHECK, self.xml, self.media, "--html", self.html, code=2)
                self.assertFalse(self.html.exists())


if __name__ == "__main__":
    unittest.main()
