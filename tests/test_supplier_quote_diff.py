"""End-to-end tests using only synthetic price lists."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SKILL = Path(__file__).resolve().parents[1] / "skills" / "supplier-quote-diff"
SCRIPT = SKILL / "scripts" / "compare_quotes.py"


class QuoteDiffTest(unittest.TestCase):
    def setUp(self):
        self.sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(self.sandbox.cleanup)
        self.work = Path(self.sandbox.name)
        self.old = self.work / "old 旧.csv"
        self.new = self.work / "new 新.csv"
        self.page = self.work / "review.html"

    def compare(self, old, new, *options, error=False, encoding="utf-8"):
        for path, text in ((self.old, old), (self.new, new)):
            path.write_bytes(text.encode(encoding))
        before = [(p.read_bytes(), p.stat().st_mtime_ns) for p in (self.old, self.new)]
        proc = subprocess.run([sys.executable, "-B", SCRIPT, self.old, self.new, *options],
                              capture_output=True, cwd=self.work, timeout=10)
        self.assertEqual(before, [(p.read_bytes(), p.stat().st_mtime_ns)
                                  for p in (self.old, self.new)])
        self.assertEqual(proc.returncode, 2 if error else 0, proc.stderr)
        if error:
            self.assertEqual(proc.stdout, b"")
            self.assertNotIn(b"Traceback", proc.stderr)
            self.assertNotIn(b"confidential", proc.stderr)
            return
        self.assertEqual(proc.stderr, b"")
        return json.loads(proc.stdout)

    def test_full_example(self):
        a, b = [(SKILL / "examples" / name).read_text(encoding="utf-8")
                for name in ("old.csv", "new.csv")]
        result = self.compare(a, b, "--html", self.page)
        self.assertEqual(result["summary"], dict(increased=2, decreased=1, unchanged=1,
                                                review=3, old_only=1, new_only=1))
        rows = {r["sku"]: r for r in result["items"]}
        self.assertEqual(rows["0012"]["percent"], "-10.00")
        self.assertEqual(rows["12"]["status"], "unchanged")
        self.assertEqual(rows["MUG"]["delta"], "0.20")
        self.assertEqual(rows["MUG"]["percent"], "2.50")
        self.assertEqual(rows["LABEL"]["delta"], "0.20")
        self.assertIsNone(rows["LABEL"]["percent"])
        self.assertEqual(rows["CORD"]["old_lines"], [8, 9])
        self.assertIsNone(rows["CORD"]["old_price"])
        self.assertEqual(rows["TEA"]["reasons"], ["changed:unit"])
        self.assertEqual(rows["CLIP"]["reasons"], ["changed:currency"])
        self.assertEqual(rows["TRAY"]["status"], "new_only")
        self.assertEqual(rows["INK"]["status"], "old_only")
        page = self.page.read_text(encoding="utf-8")
        self.assertIn("-10.00%", page)
        self.assertIn("0012", page)
        self.assertNotIn(str(self.work), page)

    def test_ids_are_text_and_prices_are_decimal(self):
        report = self.compare(" SKU ,Price\n 001 ,0.10\n1,1.0\nA,2\na,32\n",
                              "PRICE,sku\n1.00,1\n0.30,001\n3,A\n32.0016,a\n",
                              encoding="utf-8-sig")
        rows = {r["sku"]: r for r in report["items"]}
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows["001"]["delta"], "0.20")
        self.assertEqual(rows["1"]["status"], "unchanged")
        self.assertEqual(rows["A"]["percent"], "50.00")
        self.assertEqual(rows["a"]["percent"], "0.01")

    def test_duplicate_on_either_side_is_never_paired(self):
        report = self.compare("sku,price\nA,1\nB,1\nB,2\n", "sku,price\nA,1\nA,2\n")
        self.assertEqual(report["summary"]["review"], 2)
        self.assertEqual([r["reasons"] for r in report["items"]],
                         [["duplicate_new"], ["duplicate_old"]])
        for r in report["items"]:
            self.assertIsNone(r["delta"])
            self.assertIsNone(r["percent"])

    def test_missing_ids_not_joined_and_physical_lines(self):
        a = 'sku,price,notes\r\nA,2,"two\r\nlines"\r\n,3,x\r\n\r\nZ,1,x\r\n'
        b = "sku,price\n ,3\nZ,2\nA,2\n"
        rows = self.compare(a, b)["items"]
        self.assertEqual(len(rows), 4)
        self.assertEqual([(r["old_lines"], r["new_lines"]) for r in rows[:2]],
                         [([4], []), ([], [2])])
        self.assertEqual(rows[2]["old_lines"], [6])
        self.assertEqual(rows[0]["reasons"], ["missing_sku"])

    def test_invalid_prices_are_exceptions_even_on_one_side(self):
        values = ["", "-2", "NaN", "1e5", "¥2", '"1,100"', "1.000000001", "TBD", "=1+1"]
        a = "sku,price\n" + "".join(f"{i},{v}\n" for i, v in enumerate(values))
        result = self.compare(a, "sku,price\n0,2\n")
        self.assertEqual(result["summary"]["review"], len(values))
        for r in result["items"]:
            self.assertEqual(r["reasons"], ["invalid_old_price"])
            self.assertIsNone(r["delta"])

    def test_extreme_valid_prices(self):
        item = self.compare("sku,price\nX,0.00000001\n",
                            "sku,price\nX,9999999999999999.99999999\n")["items"][0]
        self.assertEqual(item["delta"], "9999999999999999.99999998")
        self.assertEqual(item["percent"], "99999999999999999999999800.00")

    def test_chinese_gb18030_extra_checks_and_missing_value(self):
        head = "货号;单价;币种;税率;规格\n"
        report = self.compare(head + "乙;10;元;13%;箱\n甲;3;元;9%;包\n",
                              head + "乙;11;元;9%;箱\n甲;3;;9%;包\n", "--delimiter",
                              "semicolon", "--sku", "货号", "--price", "单价", "--check",
                              "税率", "--encoding", "gb18030", encoding="gb18030")
        rows = {r["sku"]: r for r in report["items"]}
        self.assertEqual(rows["乙"]["reasons"], ["changed:税率"])
        self.assertEqual(rows["甲"]["reasons"], ["missing:币种"])
        self.assertIsNone(rows["乙"]["percent"])

    def test_pack_change_in_tab_delimited_files(self):
        head = "sku\tprice\tpack_size\n"
        row = self.compare(head + "A\t10\t6\n", head + "A\t12\t12\n",
                           "--delimiter", "tab")["items"][0]
        self.assertEqual(row["reasons"], ["changed:pack_size"])
        self.assertIsNone(row["delta"])

    def test_bad_input_stops_before_creating_a_report(self):
        for bad in ["", "sku,price\n", "sku,price,SKU\nX,2,Y", "sku,price,\nX,2,y",
                    "sku,cost\nX,1", "sku,price,unit\nX,1,m", "sku,price\nX,1,2",
                    'sku,price\n"confidential,1\n', "sku,price\nX,\x001"]:
            with self.subTest(bad=bad):
                self.compare(bad, "sku,price\nX,2", "--html", self.page, error=True)
                self.assertFalse(self.page.exists())

    def test_report_escapes_markup_omits_other_fields_and_never_overwrites(self):
        csv = 'sku,price,notes\n<script>bad()</script>,4,confidential\n'
        self.compare(csv, csv, "--html", self.page)
        doc = self.page.read_text(encoding="utf-8")
        self.assertIn("&lt;script&gt;", doc)
        self.assertNotIn("<script>", doc)
        self.assertNotIn("confidential", doc)
        self.assertIn("default-src 'none'", doc)
        self.compare(csv, csv, "--html", self.page, error=True)
        self.assertEqual(doc, self.page.read_text(encoding="utf-8"))
        self.compare(csv, csv, "--html", self.old, error=True)


if __name__ == "__main__":
    unittest.main()
