"""End-to-end, local-only checks for the Shopify translation CSV skill."""

import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SKILL = Path(__file__).resolve().parents[1] / "skills" / "shopify-translation-check"
SCRIPT = SKILL / "scripts" / "check_translations.py"
SAMPLES = SKILL / "examples"
HEADERS = ("Type", "Identification", "Field", "Locale", "Market",
           "Status", "Default content", "Translated content")
TERMS = ("Type", "Locale", "Default content", "Translated content")
OPTION = "PRODUCT_OPTION"
VALUE = "PRODUCT_OPTION_VALUE"


def entry(ident="0012", source="Size", translation="", locale="de", market="", kind=OPTION):
    return (kind, ident, "name", locale, market, "", source, translation)


class ShopifyTranslationCheck(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work = Path(work.name)

    def table(self, name, rows, headers=HEADERS):
        path = self.work / name
        with path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(headers)
            writer.writerows(rows)
        return path

    def invoke(self, *args, error=False):
        result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(SCRIPT), *map(str, args)],
            cwd=self.work, capture_output=True, encoding="utf-8", timeout=20,
        )
        self.assertEqual(result.returncode, 2 if error else 0, result.stderr)
        if error:
            self.assertEqual(result.stdout, "")
            self.assertTrue(result.stderr)
            return
        self.assertEqual(result.stderr, "")
        return json.loads(result.stdout)

    def test_examples_and_traceability(self):
        files = [SAMPLES / name for name in ("original.csv", "return-a.csv", "return-b.csv")]
        report = self.invoke(*files, "--glossary", SAMPLES / "terms.csv", "--html", "review.html")
        self.assertEqual(report["summary"], {
            "missing": 1, "blank": 1, "conflict": 1, "source_changed": 1,
            "glossary_mismatch": 1, "scope": 1, "duplicate": 0, "unexpected": 0, "ok": 2,
        })
        items = {item["status"]: item for item in report["items"]}
        self.assertEqual(items["missing"]["original"]["line"], 5)
        self.assertEqual(items["scope"]["locale"], "fr")
        self.assertEqual(items["glossary_mismatch"]["term"]["translation"], "Größe")
        self.assertEqual(items["conflict"]["type"], VALUE)
        self.assertEqual([(r["file"], r["line"]) for r in items["conflict"]["returns"]],
                         [("return-a.csv", 3), ("return-b.csv", 2)])
        html = (self.work / "review.html").read_text(encoding="utf-8")
        for value in ("0012", "return-a.csv", "return-b.csv", "第 3 行", "Größe", "术语不符"):
            self.assertIn(value, html)

    def test_no_cross_market_locale_type_field_or_identifier_matching(self):
        rows = [entry(), entry(ident="12"), entry(locale="fr"), entry(market="CH"),
                entry(kind=VALUE), (OPTION, "0012", "other", "de", "", "", "Size", "")]
        original = self.table("orig.csv", rows)
        translations = ["Größe", "Größe", "Taille", "Grösse", "Wert", "Größe"]
        returned = [(*row[:-1], t) for row, t in zip(rows, translations)]
        back = self.table("back.csv", [tuple(reversed(row)) for row in reversed(returned)],
                          tuple(reversed(HEADERS)))
        terms = self.table("terms.csv", [(OPTION, "de", "Size", "Größe")], TERMS)
        report = self.invoke(original, back, "--glossary", terms)
        self.assertEqual(report["items"], [])
        self.assertEqual(report["summary"]["ok"], 6)

    def test_missing_market_is_not_a_wildcard(self):
        original = self.table("orig.csv", [entry(market="AT")])
        back = self.table("back.csv", [(OPTION, "0012", "name", "de", "Size", "Größe")],
                          ("Type", "Identification", "Field", "Locale", "Default content",
                           "Translated content"))
        report = self.invoke(original, back)
        self.assertEqual([(i["status"], i["market"]) for i in report["items"]],
                         [("missing", "AT"), ("unexpected", "")])

    def test_blank_duplicate_and_changed_source_are_independent(self):
        original = self.table("orig.csv", [entry()])
        back = self.table("back.csv", [entry(translation=" \t"), entry(translation=" \t"),
                                       entry(source="Size ", translation="Taille")])
        terms = self.table("terms.csv", [(OPTION, "de", "Size", "Größe")], TERMS)
        report = self.invoke(original, back, "--glossary", terms)
        self.assertEqual({i["status"] for i in report["items"]}, {"blank", "duplicate", "source_changed"})
        self.assertEqual(report["summary"]["ok"], 0)

    def test_line_numbers_escaping_and_no_overwrite(self):
        payload = '<img src="https://example.invalid/x" onerror="bad()">\n&商店'
        original = self.table("a&b.csv", [entry(source=payload), entry(ident="13")])
        back = self.table("back.csv", [entry(source=payload, translation="<script>bad()</script>"),
                                       entry(ident="13")])
        prior = [p.read_bytes() for p in (original, back)]
        report = self.invoke(original, back, "--html", "new.html")
        issue = report["items"][0]
        self.assertEqual(issue["original"]["line"], 4)
        self.assertEqual(issue["returns"][0]["line"], 4)
        self.assertEqual(prior, [p.read_bytes() for p in (original, back)])
        self.invoke(original, back, "--html", "new.html", error=True)
        self.invoke(original, back, "--html", "new.csv", error=True)
        self.assertFalse((self.work / "new.csv").exists())
        # Force untrusted strings into the HTML and verify plain-text rendering.
        empty = self.table("empty.csv", [])
        before = (self.work / "new.html").read_bytes()
        self.invoke(original, empty, "--html", "new.html", error=True)
        self.assertEqual(before, (self.work / "new.html").read_bytes())
        output = self.invoke(original, empty, "--html", "missing.html")
        self.assertEqual(output["summary"]["missing"], 2)
        self.invoke(original, back, self.table("other.csv", [entry(translation="Other")]),
                    "--html", "escaped.html")
        page = (self.work / "escaped.html").read_text(encoding="utf-8")
        for safe in ("&lt;img", "&lt;script&gt;", "a&amp;b.csv", "&amp;商店", "default-src 'none'"):
            self.assertIn(safe, page)
        for unsafe in ("<script", "<img", str(self.work)):
            self.assertNotIn(unsafe, page)

    def test_errors_exit_two_without_writing_report(self):
        original = self.table("orig.csv", [entry()])
        bad_encoding = self.work / "bad-encoding.csv"
        bad_encoding.write_bytes(b"\xff\xfe")
        for bad in (self.table("short.csv", [entry()[:-1]]),
                    self.table("empty-id.csv", [entry(ident=" ")]),
                    self.table("repeated.csv", [], (*HEADERS, "Locale")),
                    self.table("missing.csv", [], HEADERS[:-1]), bad_encoding, "no-file.csv"):
            with self.subTest(file=bad):
                self.invoke(original, bad, "--html", "error.html", error=True)
                self.assertFalse((self.work / "error.html").exists())
        self.invoke(original, error=True)
        self.invoke(self.table("none.csv", []), original, error=True)
        self.invoke(self.table("ambiguous.csv", [entry(), entry()]), original, error=True)
        repeated = self.table("terms.csv", [(OPTION, "de", "Size", "A"), (OPTION, "de", "Size", "B")], TERMS)
        self.invoke(original, original, "--glossary", repeated, error=True)


if __name__ == "__main__":
    unittest.main()
