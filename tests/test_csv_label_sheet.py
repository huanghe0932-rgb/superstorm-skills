"""Exercise the standalone label tool with synthetic UTF-8 input."""
from html.parser import HTMLParser
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SKILL = Path(__file__).resolve().parents[1] / "skills" / "csv-label-sheet"
SCRIPT = SKILL / "scripts" / "label_sheet.py"


class Sheet(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.positions = []
        self.numbers = []
        self.proof = False
        self.feed(text)

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        self.proof = "proof" in attrs.get("class", "").split()
        if "data-slot" in attrs:
            self.positions.append((int(attrs["data-page"]), int(attrs["data-slot"])))

    def handle_data(self, data):
        if self.proof and data.strip().isdigit():
            self.numbers.append(int(data))


class LabelSheetTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        work = Path(tmp.name)
        self.config = work / "layout.json"
        self.items = work / "清单 2.csv"
        self.out = work / "labels.html"
        self.layout = dict(paper_mm=[150, 100], grid=[3, 2], origin_mm=[5, 5],
                           pitch_mm=[48, 46], label_mm=[44, 42], lines=["SKU", "name"],
                           copies="qty", skip=[2, 6])
        self.items.write_text("SKU,name,qty\n0008,Towel,3\n0012,Cloth,5\n", encoding="utf-8-sig")

    def invoke(self, *, proof=False, error=False):
        self.config.write_text(json.dumps(self.layout), encoding="utf-8")
        args = ["--proof"] if proof else ["--csv", str(self.items)]
        before = self.items.read_bytes() if self.items.exists() else None
        result = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), str(self.config), str(self.out), *args],
            cwd=self.config.parent, capture_output=True, encoding="utf-8", timeout=10,
        )
        if before is not None:
            self.assertEqual(self.items.read_bytes(), before)
        self.assertEqual(result.returncode, 2 if error else 0, result.stderr)
        if error:
            self.assertNotIn("PRIVATE", result.stderr + result.stdout)
            self.assertNotIn("Traceback", result.stderr)
            return
        return json.loads(result.stdout), self.out.read_text(encoding="utf-8")

    def test_first_sheet_only_and_leading_zeros(self):
        info, html = self.invoke()
        self.assertEqual((info["labels"], info["pages"]), (8, 2))
        self.assertEqual(Sheet(html).positions,
                         [(1, 1), (1, 3), (1, 4), (1, 5), (2, 1), (2, 2), (2, 3), (2, 4)])
        self.assertEqual((html.count("0008"), html.count("0012")), (3, 5))

    def test_exact_page_end(self):
        self.items.write_text("qty,SKU,name\n4,0010,Item\n0,0012,PRIVATE\n", encoding="utf-8")
        info, html = self.invoke()
        self.assertEqual((info["pages"], info["zero_rows"]), (1, 1))
        self.assertNotIn("PRIVATE", html)
        self.assertEqual(len(Sheet(html).positions), 4)

    def test_proof_does_not_need_data(self):
        self.items.unlink()
        info, html = self.invoke(proof=True)
        self.assertEqual((info["pages"], info["labels"]), (1, 0))
        self.assertEqual(Sheet(html).numbers, list(range(1, 7)))
        self.assertNotIn("Towel", html)

    def test_literal_html_and_unselected_columns(self):
        del self.layout["copies"]
        self.items.write_text('SKU,name,private\n012,"<b>A,B & {{title}}</b>",PRIVATE\n',
                              encoding="utf-8")
        info, html = self.invoke()
        self.assertEqual(info["labels"], 1)
        self.assertIn("&lt;b&gt;A,B &amp; {{title}}&lt;/b&gt;", html)
        self.assertNotIn("<b>A", html)
        self.assertNotIn("PRIVATE", html)

    def test_bad_layout(self):
        original = self.layout.copy()
        for change in (dict(grid=[0, 2]), dict(grid=[True, 1]), dict(pitch_mm=[43, 46]),
                       dict(paper_mm=[130, 100]), dict(origin_mm=[0, -1]), dict(skp=[3]),
                       dict(skip=[0]), dict(skip=[7]), dict(skip=[1, 1]), dict(skip=[True]),
                       dict(skip=list(range(1, 7))), dict(lines=[]), dict(copies=None)):
            with self.subTest(change=change):
                self.layout = original | change
                self.invoke(error=True)
                self.assertFalse(self.out.exists())

    def test_invalid_rows_never_write_partial_output(self):
        for row in ("PRIVATE,Item,", "PRIVATE,Item,-1", "PRIVATE,Item,2.5", "PRIVATE,x,5001",
                    "PRIVATE,Item,1,2", ",,1", 'PRIVATE,"open,2', 'PRIVATE,"a\nb",1'):
            with self.subTest(row=row):
                self.items.write_text("SKU,name,qty\n123,Good,1\n" + row, encoding="utf-8")
                self.invoke(error=True)
                self.assertFalse(self.out.exists())

    def test_bad_csv_or_empty_job(self):
        for data in (b"", b"SKU,name,qty\nPRIVATE,x,0", b"SKU,name,qty\nPRIVATE,\xff,1",
                     b"SKU,name,qty, SKU\nPRIVATE,a,1,2", b"SKU,qty\nPRIVATE,1"):
            with self.subTest(data=data):
                self.items.write_bytes(data)
                self.invoke(error=True)
                self.assertFalse(self.out.exists())

    def test_existing_file_is_protected(self):
        self.out.write_bytes(b"original")
        self.invoke(error=True)
        self.assertEqual(self.out.read_bytes(), b"original")


if __name__ == "__main__":
    unittest.main()
