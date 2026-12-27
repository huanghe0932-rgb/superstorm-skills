"""Exercise synthetic OOXML media references entirely in a temporary directory."""

import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile


SKILL = Path(__file__).resolve().parents[1] / "skills" / "pptx-media-check"
SCRIPT = SKILL / "scripts" / "check_pptx.py"
DEMO = SKILL / "examples" / "make_demo.py"
CHECK = runpy.run_path(str(SCRIPT))["check"]
WRITE_DEMO = runpy.run_path(str(DEMO))["write_demo"]
DECK = "ppt/presentation.xml"
RELS = "ppt/slides/_rels/slide2.xml.rels"
SLIDE = "ppt/slides/slide2.xml"


def run(script, *args, code=0):
    result = subprocess.run([sys.executable, "-B", script, *args], capture_output=True, timeout=15)
    if result.returncode != code or b"Traceback" in result.stderr:
        raise AssertionError((result.returncode, result.stderr))
    return result.stdout


class PptxMediaTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.folder = self.root / "交付 包"
        self.deck = self.folder / "show.pptx"
        self.report = self.root / "result.html"
        WRITE_DEMO(self.folder)

    def modified(self, edits):
        """Build a fresh test package. A None replacement removes an entry."""
        result = self.folder / "variant.PPTX"
        with ZipFile(self.deck) as source, ZipFile(result, "x") as dest:
            for key in source.namelist():
                value = source.read(key)
                if key in edits:
                    if edits[key] is None:
                        continue
                    value = edits[key](value.decode("utf-8")).encode("utf-8")
                dest.writestr(key, value)
        return result

    def test_reproducible_demo_and_no_overwrites(self):
        sample = self.root / "demo"
        run(DEMO, sample)
        files = [f for f in sample.rglob("*") if f.is_file()]
        before = {f: (f.stat().st_mtime_ns, f.read_bytes()) for f in files}
        data = json.loads(run(SCRIPT, sample, "--html", self.report))
        self.assertEqual(data["decks"], 1)
        self.assertEqual(data["summary"], dict(embedded=1, relative=1, missing=1, outside=1,
                                               absolute=1, remote=1, invalid=0))
        self.assertEqual([i["slide"] for i in data["items"]], list(range(1, 7)))
        self.assertEqual([i["object"] for i in data["items"]],
                         ["开场片", "讲解", "片尾配乐", "外部片段", "原机素材", "线上演示"])
        self.assertEqual(data["items"][0]["status"], "embedded")
        self.assertEqual(data["items"][1]["target"], "media/demo voice.wav")
        html = self.report.read_text(encoding="utf-8")
        self.assertIn("片尾配乐", html)
        self.assertNotIn("example.invalid", html)
        self.assertNotIn("showcase", html)
        self.assertNotIn(str(self.root), html)
        run(SCRIPT, sample, "--html", self.report, code=2)
        run(DEMO, sample, code=2)
        self.assertEqual(self.report.read_text(encoding="utf-8"), html)
        self.assertEqual(before, {f: (f.stat().st_mtime_ns, f.read_bytes()) for f in files})

    def test_uses_presentation_order(self):
        altered = self.modified({DECK: lambda x: x.replace('r:id="r4"', 'r:id="swap"')
                                 .replace('r:id="r6"', 'r:id="r4"')
                                 .replace('r:id="swap"', 'r:id="r6"')})
        rows = CHECK(altered)["items"]
        self.assertEqual((rows[0]["slide"], rows[0]["object"]), (1, "片尾配乐"))
        self.assertEqual((rows[2]["slide"], rows[2]["object"]), (3, "开场片"))

    def test_no_false_positives_for_image_hyperlink_or_unused_relation(self):
        altered = self.modified({SLIDE: lambda x: x.replace('<a:audioFile r:link="rFile"/>',
                                '<a:blip r:link="rPreview"/><a:hlinkClick r:id="rLink"/>'),
                                 RELS: lambda x: x.replace("</Relationships>",
                                '<Relationship Id="rPreview" Type="a/image" Target="../media/poster.jpg"/>'
                                '<Relationship Id="rLink" Type="a/hyperlink" Target="file:///clip.mp4" '
                                'TargetMode="External"/></Relationships>')})
        rows = CHECK(altered)["items"]
        self.assertEqual(len(rows), 5)
        self.assertFalse(any(r["slide"] == 2 for r in rows))

    def test_escaped_markup_and_redacted_network_location(self):
        altered = self.modified({SLIDE: lambda x: x.replace("讲解", "&lt;script&gt;bad()&lt;/script&gt;"),
                                 RELS: lambda x: x.replace("media/demo%20voice.wav",
                                                           "//files.invalid/x.wav?private=example")})
        payload = run(SCRIPT, altered, "--html", self.report)
        row = json.loads(payload)["items"][1]
        self.assertEqual(row["status"], "remote")
        self.assertNotIn(b"private", payload)
        doc = self.report.read_text(encoding="utf-8")
        self.assertIn("&lt;script&gt;", doc)
        self.assertNotIn("<script>", doc)
        self.assertNotIn("files.invalid", doc)

    def test_unresolved_reference_and_empty_embedded_file(self):
        altered = self.modified({RELS: None, "ppt/media/intro.mp4": lambda _: ""})
        rows = CHECK(altered)["items"]
        self.assertEqual(rows[0]["status"], "missing")
        self.assertEqual(rows[1]["status"], "invalid")
        self.assertEqual(rows[1]["object"], "讲解")

    def test_bulk_scan_keeps_valid_siblings_and_marks_invalid_packages(self):
        another = self.folder / "nested"
        WRITE_DEMO(another)
        (self.folder / "bad.PPTX").write_bytes(b"not a zip")
        (another / "~$lock.pptx").write_bytes(b"ignore me")
        self.modified({SLIDE: lambda _: "<broken>"})
        data = CHECK(self.folder)
        self.assertEqual(data["decks"], 4)
        self.assertEqual(data["summary"]["invalid"], 2)
        self.assertEqual(data["summary"]["embedded"], 3)
        self.assertTrue(any(r["deck"] == "nested/show.pptx" for r in data["items"]))

    def test_boundary_changes_when_explicitly_scanning_parent(self):
        side = self.root / "shared"
        side.mkdir()
        (side / "take.mp4").write_bytes(b"placeholder")
        self.assertEqual(CHECK(self.deck)["items"][3]["status"], "outside")
        self.assertEqual(CHECK(self.root)["items"][3]["status"], "relative")

    def test_unsafe_targets_are_never_probed(self):
        altered = self.modified({RELS: lambda x: x.replace("media/demo%20voice.wav",
                                                          "%2e%2e%5cprivate%5cnever.wav")})
        original = Path.lstat

        def monitor(path):
            self.assertNotIn("private", path.parts)
            self.assertNotIn("shared", path.parts)
            self.assertNotIn("trailer.mp4", path.parts)
            return original(path)

        with patch.object(Path, "lstat", monitor), patch("socket.create_connection",
                                                         side_effect=AssertionError("network")):
            self.assertEqual(CHECK(altered)["summary"]["outside"], 2)

    def test_windows_device_name_is_not_media(self):
        altered = self.modified({RELS: lambda x: x.replace("media/demo%20voice.wav", "media/NUL.wav")})
        self.assertEqual(CHECK(altered)["items"][1]["status"], "invalid")

    def test_symlink_is_not_followed(self):
        destination = self.root / "external"
        WRITE_DEMO(destination)
        try:
            (self.folder / "shortcut").symlink_to(destination, target_is_directory=True)
        except OSError:
            self.skipTest("Creating symbolic links is unavailable")
        altered = self.modified({RELS: lambda x: x.replace("media/demo%20voice.wav",
                                                          "shortcut/media/demo%20voice.wav")})
        self.assertEqual(CHECK(altered)["items"][1]["status"], "outside")
        self.assertEqual(CHECK(self.folder)["decks"], 2)

    def test_doctype_is_not_processed(self):
        altered = self.modified({DECK: lambda x: '<!DOCTYPE x [<!ENTITY y "sample">]>' + x})
        self.assertEqual(CHECK(altered)["summary"]["invalid"], 1)

    def test_bad_input_never_creates_a_report(self):
        empty = self.root / "empty"
        empty.mkdir()
        for bad in (empty, self.root / "absent.pptx", self.folder / "media" / "demo voice.wav"):
            self.assertEqual(run(SCRIPT, bad, "--html", self.report, code=2), b"")
            self.assertFalse(self.report.exists())
        run(SCRIPT, self.deck, "--html", self.root / "report.txt", code=2)
        self.assertFalse((self.root / "report.txt").exists())


if __name__ == "__main__":
    unittest.main()
