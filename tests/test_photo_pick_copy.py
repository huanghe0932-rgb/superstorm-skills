"""Exercise the photo selection CLI with synthetic files on local disks."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "skills/photo-pick-copy/scripts/pick_photos.py"


def contents(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


class PhotoPickCopyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.raw = self.base / "原片 RAW"
        self.raw.mkdir()
        self.picks = self.base / "picks.txt"
        self.dest = self.base / "selected"
        self.html = self.base / "review.html"

    def add(self, name, data=b"photo"):
        path = self.raw / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def invoke(self, *args, code=0):
        before = contents(self.raw)
        result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", SCRIPT, self.picks, self.raw, *args],
            cwd=self.base, capture_output=True, timeout=15,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertNotIn(b"Traceback", result.stderr)
        self.assertEqual(contents(self.raw), before)
        if code != 2:
            return json.loads(result.stdout)

    def test_preview_uses_complete_names_and_original_line_numbers(self):
        self.add("Café.NEF")
        self.add("0012.cr3")
        self.add("IMG_12.ARW")
        self.add("12.jpg")
        self.picks.write_text("\nCAFE\u0301.JPEG\n\n0012\n12\ncafé\n", encoding="utf-8-sig")
        before = contents(self.base)
        data = self.invoke()
        self.assertEqual(data["mode"], "preview")
        rows = {r["line"]: r for r in data["items"]}
        self.assertEqual(set(rows), {2, 4, 5, 6})
        self.assertEqual(rows[2]["candidates"], ["Café.NEF"])
        self.assertEqual(rows[4]["candidates"], ["0012.cr3"])
        self.assertEqual(rows[5]["status"], "missing")
        self.assertEqual(rows[6]["status"], "duplicate")
        self.assertEqual(rows[6]["duplicate_of"], 2)
        self.assertEqual(contents(self.base), before)

    def test_card_paths_disambiguate_files_and_keep_each_sidecar_once(self):
        selected = {"Card A/17.CR3": b"a", "Card B/17.CR3": b"b",
                    "Card A/17.xmp": b"edits", "Card B/17.CR3.XMP": b"other"}
        for path, payload in selected.items():
            self.add(path, payload)
        self.add("Card C/17.CR3")
        self.add("Card C/17.xmp")
        self.picks.write_text("Card B\\17.jpg\nCard A/17.jpg\nCard B/17\n", encoding="utf-8")
        data = self.invoke("--with-xmp", "--copy-to", self.dest)
        self.assertEqual(data["mode"], "copied")
        self.assertEqual(data["summary"]["matched"], 2)
        self.assertEqual(data["summary"]["duplicate"], 1)
        self.assertEqual(data["files"], len(selected))
        self.assertEqual(data["bytes"], sum(map(len, selected.values())))
        self.assertEqual(contents(self.dest), selected)

    def test_jpeg_subfolders_do_not_filter_the_raw_tree(self):
        self.picks = self.base / "proofs"
        (self.picks / "favorites").mkdir(parents=True)
        for name in ["favorites/b.JpEg", "a.JPG", "unselected.png", "notes.txt"]:
            (self.picks / name).write_bytes(b"preview")
        self.add("one/a.RAF")
        self.add("two/b.RW2")
        self.add("two/b.xmp")
        self.add("unselected.DNG")
        proofs = contents(self.picks)
        data = self.invoke("--copy-to", self.dest)
        self.assertEqual(data["summary"]["matched"], 2)
        self.assertEqual(contents(self.dest), {"one/a.RAF": b"photo", "two/b.RW2": b"photo"})
        self.assertEqual(contents(self.picks), proofs)

    def test_each_problem_blocks_the_entire_copy(self):
        self.add("ok.NEF")
        self.add("A/twin.CR2")
        self.add("B/twin.CR2")
        self.add("zero.ORF", b"")
        self.add("edit.ARW")
        self.add("edit.xmp")
        self.add("edit.ARW.xmp")
        for pick, status in [("lost", "missing"), ("twin", "ambiguous"), ("zero", "empty"),
                             ("edit", "sidecar_conflict"), ("A/ok.jpg", "missing")]:
            with self.subTest(pick=pick):
                self.picks.write_text(f"ok\n{pick}\n", encoding="utf-8")
                data = self.invoke("--with-xmp", "--copy-to", self.dest, code=3)
                self.assertEqual(data["summary"][status], 1)
                self.assertEqual(data["summary"]["matched"], 1)
                self.assertFalse(self.dest.exists())

    def test_jpeg_folder_never_guesses_a_card_from_a_subfolder(self):
        self.add("A/same.CR3")
        self.add("B/same.CR3")
        self.picks = self.base / "proofs"
        (self.picks / "A").mkdir(parents=True)
        (self.picks / "A/same.jpg").write_bytes(b"jpeg")
        data = self.invoke("--copy-to", self.dest, "--html", self.html, code=3)
        row, = data["items"]
        self.assertEqual(row["status"], "ambiguous")
        self.assertCountEqual(row["candidates"], ["A/same.CR3", "B/same.CR3"])
        self.assertFalse(self.dest.exists())
        html = self.html.read_text(encoding="utf-8")
        self.assertIn("same.CR3", html)
        self.assertNotIn(str(self.base), html)

    def test_invalid_pick_lists_do_not_create_outputs(self):
        self.add("ok.DNG")
        for value in ["\n\n", "ok\n../escape.jpg", r"..\escape.jpg", "/outside.jpg",
                      str(self.raw / "ok.jpg")]:
            with self.subTest(value=value):
                self.picks.write_text(value, encoding="utf-8")
                self.invoke("--copy-to", self.dest, "--html", self.html, code=2)
                self.assertFalse(self.dest.exists())
                self.assertFalse(self.html.exists())

    def test_reject_existing_outputs_and_copy_into_source(self):
        self.add("ok.ARW")
        self.picks.write_text("ok.jpg", encoding="utf-8")
        self.invoke("--copy-to", self.raw / "selected", code=2)
        self.assertFalse((self.raw / "selected").exists())
        self.html.write_bytes(b"prior report")
        self.invoke("--copy-to", self.dest, "--html", self.html, code=2)
        self.assertFalse(self.dest.exists())
        self.assertEqual(self.html.read_bytes(), b"prior report")
        self.dest.mkdir()
        self.invoke("--copy-to", self.dest, code=2)
        self.assertFalse(list(self.dest.iterdir()))

    def test_xmp_must_belong_to_just_one_original_even_if_the_other_is_not_picked(self):
        for name in ("A.CR3", "A.CR3.NEF", "A.CR3.xmp", "B.NEF", "B.DNG", "B.xmp"):
            self.add(name)
        self.picks.write_text("A.CR3\nB.NEF\n", encoding="utf-8")
        data = self.invoke("--with-xmp", "--copy-to", self.dest, code=3)
        self.assertEqual(data["summary"]["sidecar_conflict"], 2)
        self.assertFalse(self.dest.exists())
        self.invoke("--copy-to", self.dest)
        self.assertEqual(set(contents(self.dest)), {"A.CR3", "B.NEF"})

    def test_root_choice_copy_multiple_blocks_and_escape_names(self):
        payload = bytes(range(256)) * 8201
        self.add("A&B.CR3", payload)
        self.add("second/A&B.NEF")
        self.picks.write_text("./A&B.jpg", encoding="utf-8")
        data = self.invoke("--copy-to", self.dest, "--html", self.html)
        self.assertEqual((data["mode"], data["files"], data["bytes"]), ("copied", 1, len(payload)))
        self.assertEqual(contents(self.dest), {"A&B.CR3": payload})
        report = self.html.read_text(encoding="utf-8")
        self.assertIn("A&amp;B.CR3", report)
        self.assertNotIn("A&B.CR3", report)

    def test_demo_can_be_reproduced_with_fresh_paths_only(self):
        demo = SCRIPT.parents[1] / "examples" / "make_demo.py"
        cmd = [sys.executable, "-B", demo, self.base / "demo"]
        subprocess.run(cmd, cwd=self.base, check=True, timeout=10)
        self.raw = self.base / "demo" / "RAW"
        self.picks = self.raw.parent / "picks.txt"
        data = self.invoke("--with-xmp")
        self.assertEqual([row["status"] for row in data["items"]],
                         ["ambiguous", "matched", "matched", "duplicate", "missing"])
        before = contents(self.raw.parent)
        self.assertEqual(subprocess.run(cmd, capture_output=True, timeout=10).returncode, 2)
        self.assertEqual(contents(self.raw.parent), before)
        self.picks = self.raw.parent / "resolved.txt"
        report = self.invoke("--with-xmp", "--copy-to", self.dest)
        self.assertEqual(report["files"], 5)
        self.assertEqual(report["summary"]["matched"], 3)
        for name, data in contents(self.dest).items():
            self.assertEqual(data, before["RAW/" + name])
            self.assertFalse(name.startswith("Card A/"))

    def test_link_to_outside_file_never_counts_as_an_original(self):
        self.add("ok.RAF")
        other = self.base / "other.RAF"
        other.write_bytes(b"outside")
        try:
            (self.raw / "link.RAF").symlink_to(other)
        except OSError:
            self.skipTest("Symbolic links unavailable")
        self.picks.write_text("ok\nlink.jpg", encoding="utf-8")
        data = self.invoke("--copy-to", self.dest, code=3)
        self.assertEqual(data["summary"]["missing"], 1)
        self.assertFalse(self.dest.exists())


if __name__ == "__main__":
    unittest.main()
