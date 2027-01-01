"""Exercise the public CLI with synthetic filenames and locally built archives."""

import json
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
import warnings
from zipfile import ZipFile, ZipInfo


SKILL = Path(__file__).resolve().parents[1] / "skills" / "zip-name-check"
CLI = SKILL / "scripts" / "check_names.py"


class ZipNamesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def scan(self, *args, status=1):
        proc = subprocess.run(
            [sys.executable, "-B", CLI, *args],
            cwd=self.root, capture_output=True, timeout=15,
        )
        self.assertEqual(proc.returncode, status, proc.stderr)
        if status == 2:
            self.assertFalse(proc.stdout)
            self.assertNotIn(b"Traceback", proc.stderr)
            self.assertNotIn(str(self.root).encode(), proc.stderr)
            return
        self.assertFalse(proc.stderr)
        result = json.loads(proc.stdout)
        ids = {m["index"] for f in result["findings"] for m in f["members"]}
        self.assertEqual(result["affected"], len(ids))
        return result

    def manifest(self, paths, *args, status=1):
        name = self.root / "paths.json"
        name.write_text(json.dumps(paths, ensure_ascii=False), encoding="utf-8-sig")
        return self.scan(name, "--manifest", *args, status=status)

    @staticmethod
    def groups(result):
        return {(f["code"], tuple(m["index"] for m in f["members"]))
                for f in result["findings"]}

    def test_example_matches_real_zip(self):
        source = SKILL / "examples" / "delivery.json"
        demo = self.scan(source, "--manifest", "--max-path", "60", "--html", "demo.html")
        page = (self.root / "demo.html").read_text(encoding="utf-8")
        self.assertIn("Café.svg", page)
        self.assertIn("U+0301", page)
        self.assertEqual(self.groups(demo), {
            ("name_collision", (1, 2)), ("name_collision", (4, 5)),
            ("reserved", (3,)), ("file_folder", (6, 7)), ("path_length", (9,)),
        })
        target = self.root / "交付.zip"
        with ZipFile(target, "x") as archive:
            for entry in json.loads(source.read_text(encoding="utf-8")):
                archive.writestr(entry, b"")
        real = self.scan(target, "--max-path", "60")
        self.assertEqual(real, dict(demo, source="zip"))
        self.assertEqual((real["affected"], real["entries"]), (8, 9))

    def test_duplicate_members_stay_distinct_without_reading_data(self):
        target = self.root / "photos.zip"
        with ZipFile(target, "x") as archive, warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            archive.writestr("file.txt", b"first-content")
            archive.writestr("file.txt", b"second-content")
            archive.writestr("File.txt", b"third")
        # Corrupt a payload but leave directory metadata intact.
        raw = target.read_bytes().replace(b"first-content", b"other-content")
        target.write_bytes(raw)
        result = self.scan(target, "--html", "review.html")
        self.assertEqual(self.groups(result), {
            ("duplicate", (1, 2)), ("name_collision", (1, 2, 3)),
        })
        self.assertEqual(raw, target.read_bytes())
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["photos.zip", "review.html"])
        self.assertNotIn("second-content", (self.root / "review.html").read_text(encoding="utf-8"))

    def test_directories_and_implicit_folder_aliases(self):
        result = self.manifest(["Assets/", "Assets/a", "assets/b", "art/Logo", "ART/logo/a"])
        self.assertEqual(self.groups(result), {
            ("folder_alias", (1, 2, 3)), ("folder_alias", (4, 5)), ("file_folder", (4, 5)),
        })
        self.manifest(["A/", "A/a", "B/a", ".gitignore", "CONCERT.jpg", "COM10", "COM0"],
                      status=0)

    def test_folder_metadata_and_symbolic_link(self):
        target = self.root / "bundle.zip"
        with ZipFile(target, "x") as archive:
            entry = ZipInfo("folder")
            entry.create_system = 3
            entry.external_attr = (stat.S_IFDIR | 0o755) << 16
            archive.writestr(entry, b"")
            archive.writestr("folder/leaf", b"")
            link = ZipInfo("shortcut")
            link.create_system = 3
            link.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(link, b"folder/leaf")
        self.assertEqual(self.groups(self.scan(target)), {("symlink", (3,))})

    def test_device_names_and_trailing_dots(self):
        result = self.manifest(["dir/cOn.txt.bak", "LPT²/x", "COM1 .ext", "nul", "one.", "One "])
        self.assertEqual(self.groups(result), {
            ("reserved", (1,)), ("reserved", (2,)), ("reserved", (3,)),
            ("reserved", (4,)), ("trailing", (5,)), ("trailing", (6,)),
            ("name_collision", (5, 6)),
        })

    def test_separator_variants_and_ambiguous_paths(self):
        names = ["", "x//y", "./q", "../a", "/art", "Z:notes", "foo\u0000bar"]
        result = self.manifest(names + ["x\\y", "x/y", "file?.pdf"])
        groups = self.groups(result)
        self.assertEqual({ids[0] for code, ids in groups if code == "unusual_path"}, set(range(1, 8)))
        self.assertIn(("backslash", (8,)), groups)
        self.assertIn(("name_collision", (8, 9)), groups)
        self.assertIn(("invalid_char", (10,)), groups)

    def test_path_budget_and_units(self):
        # Including the separator, Z:/ is three units and the emoji takes two.
        ok = self.manifest(["a/😀"], "--destination", "Z:/", "--max-path", "7", status=0)
        self.assertEqual(ok["prefix_units"], 3)
        result = self.manifest(["a/😀"], "--destination", "Z:/", "--max-path", "6")
        self.assertEqual(self.groups(result), {("path_length", (1,))})
        self.assertEqual(self.manifest(["a"], "--destination", "//host/share", status=0)
                         ["prefix_units"], len("//host/share/"))
        self.assertEqual(self.groups(self.manifest(["x" * 256])), {("component_length", (1,))})

    def test_html_and_privacy(self):
        hostile = '<img onerror="x">\u202e\n '
        html = self.root / "review.html"
        result = self.manifest([hostile], "--destination", "Z:/ClientName", "--html", html)
        page = html.read_text(encoding="utf-8")
        self.assertNotIn("<img", page)
        self.assertNotIn("\u202e", page)
        self.assertIn("U+202E", page)
        self.assertIn("&lt;img", page)
        self.assertNotIn("ClientName", page + json.dumps(result))
        self.assertNotIn(str(self.root), page)
        self.assertEqual(result["findings"][0]["members"][0]["path"], hostile)
        self.manifest(["ok"], "--html", html, status=2)
        self.assertEqual(html.read_text(encoding="utf-8"), page)

    def test_input_errors_do_not_write_reports(self):
        bad = self.root / "invalid.zip"
        bad.write_bytes(b"not a zip")
        for args in ([bad], [bad, "--manifest"], ["missing.zip"]):
            self.scan(*args, "--html", "out.html", status=2)
        for data in ({"unexpected": []}, ["ok", 1], ["ok"] * 20001):
            self.manifest(data, "--html", "out.html", status=2)
        self.assertFalse((self.root / "out.html").exists())

    def test_bad_options_and_empty_zip(self):
        for args in (["--max-path", "0"], ["--destination", "relative"],
                     ["--destination", "Z:/one/../two"], ["--html", "out.txt"]):
            self.manifest(["name"], *args, status=2)
        with ZipFile(self.root / "empty.zip", "x"):
            pass
        result = self.scan("empty.zip", "--html", "empty.html", status=0)
        self.assertEqual((result["entries"], result["affected"]), (0, 0))
        self.assertIn("No entries", (self.root / "empty.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
