"""Read a Shopify translation export and returned CSV parts without contacting a store."""

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from html import escape
from pathlib import Path
from typing import NamedTuple


class Key(NamedTuple):
    type: str
    identification: str
    field: str
    locale: str
    market: str


class Row(NamedTuple):
    file: str
    line: int
    source: str
    translation: str


LABELS = {
    "missing": "漏行",
    "blank": "空译",
    "conflict": "译文冲突",
    "source_changed": "原文改动",
    "glossary_mismatch": "术语不符",
    "unexpected": "原表外条目",
    "duplicate": "重复回稿",
    "scope": "导出范围提醒",
    "ok": "核对通过",
}


def read_csv(path, glossary=False):
    required = ["Type", "Locale", "Default content", "Translated content"]
    if not glossary:
        required.extend(["Identification", "Field"])
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle, strict=True)
        try:
            headers = next(reader, [])
            missing = [h for h in required if h not in headers]
            if missing:
                raise ValueError(f"{path.name}: missing columns {', '.join(missing)}")
            if any(not h.strip() for h in headers) or len(set(headers)) != len(headers):
                raise ValueError(f"{path.name}: duplicate or empty column name")
            while True:
                line = reader.line_num + 1
                cells = next(reader, None)
                if cells is None:
                    break
                if not cells:
                    continue
                if len(cells) != len(headers):
                    raise ValueError(f"{path.name}:{line}: wrong number of columns")
                record = dict(zip(headers, cells))
                for column in required:
                    if column in ("Default content", "Translated content") and not glossary:
                        continue
                    if not record[column].strip():
                        raise ValueError(f"{path.name}:{line}: empty {column}")
                key = Key(record["Type"], record.get("Identification", ""),
                          record.get("Field", ""), record["Locale"], record.get("Market", ""))
                yield key, Row(path.name, line, record["Default content"], record["Translated content"])
        except csv.Error as exc:
            raise ValueError(f"{path.name}:{reader.line_num}: {exc}") from exc
        except UnicodeDecodeError as exc:
            raise ValueError(f"{path.name}: expected UTF-8 CSV") from exc


def term_key(key, source):
    return key.type, key.locale, key.market, source


def read_unique(path, glossary=False):
    result = {}
    for key, row in read_csv(path, glossary):
        match = term_key(key, row.source) if glossary else key
        if match in result:
            raise ValueError(f"{path.name}:{row.line}: duplicate key from line {result[match].line}")
        result[match] = row
    if not result:
        raise ValueError(f"{path.name}: no data rows")
    return result


def check(original, returns, glossary=None):
    sources = read_unique(original)
    terms = read_unique(glossary, glossary=True) if glossary else {}
    received = defaultdict(list)
    for number, path in enumerate(returns, 1):
        for key, row in read_csv(path):
            # A part number disambiguates files with the same base name in different folders.
            received[key].append({"part": number, **row._asdict()})

    items = []
    counts = Counter(dict.fromkeys(LABELS, 0))
    locales = {}
    for key, source in sources.items():
        group = key.locale, key.market
        locales.setdefault(group, False)
        if key.type == "PRODUCT_OPTION" and key.field == "name" and source.source.strip():
            locales[group] = True

        rows = received.pop(key, [])
        statuses = []
        term = terms.get(term_key(key, source.source))
        if not rows:
            statuses.append("missing")
        else:
            nonempty = [r for r in rows if r["translation"].strip()]
            if len(nonempty) != len(rows):
                statuses.append("blank")
            if len({r["translation"] for r in nonempty}) > 1:
                statuses.append("conflict")
            if any(r["source"] != source.source for r in rows):
                statuses.append("source_changed")
            if term and any(r["source"] == source.source and r["translation"] != term.translation
                            for r in nonempty):
                statuses.append("glossary_mismatch")
            if len({(r["source"], r["translation"]) for r in rows}) < len(rows):
                statuses.append("duplicate")

        if not statuses:
            counts["ok"] += 1
        for status in statuses:
            item = {"status": status, **key._asdict(), "original": source._asdict(), "returns": rows}
            if status == "glossary_mismatch":
                item["term"] = term._asdict()
            items.append(item)

    for key, rows in received.items():
        items.append({"status": "unexpected", **key._asdict(), "original": None, "returns": rows})
    for (locale, market), has_name in locales.items():
        if not has_name:
            items.append({"status": "scope", "type": "PRODUCT_OPTION", "identification": "",
                          "field": "name", "locale": locale, "market": market,
                          "original": {"file": original.name, "line": 1}, "returns": []})
    counts.update(item["status"] for item in items)
    return {"summary": dict(counts), "items": items}


PAGE = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<title>Shopify 商品翻译核对</title>
<style>
*{box-sizing:border-box}body{margin:0 auto;max-width:1100px;padding:4vw;overflow-wrap:anywhere;color:#18324a;
background:#f3f6f9;font:16px/1.65 system-ui,"Microsoft YaHei",sans-serif}
h1{font-size:clamp(23px,4vw,34px);margin:0}h2{font-size:18px;margin:0 0 .45rem}
small,p{color:#455b70}p{margin:.35rem 0}section{display:flex;flex-wrap:wrap;gap:8px;margin:20px 0}
section span{background:#e1eaf1;padding:.4rem .75rem;border-radius:6px}
section b{margin-left:.5rem}article{background:white;padding:1.2rem;margin:1rem 0;
border-left:4px solid #bf5d25;border-radius:6px;overflow-wrap:anywhere;break-inside:avoid}
.scope{border-color:#367aaa}.ok{border-color:#147459}bdi{white-space:pre-wrap}
div{padding-top:.6rem;margin-top:.6rem;border-top:1px solid #e0e7ee}
</style>
</head><body><main><h1>Shopify 商品翻译核对</h1>
<p>按语言和市场分别核对。每个原表条目可触发多种提示，同类提示只计一次。</p>
"""


def text(value):
    return "<bdi>" + escape(value) + "</bdi>" if value.strip() else "（空）"


def render_row(label, row):
    return (f'<div><small>{label} · {text(row["file"])} · 第 {row["line"]} 行</small>'
            f'<br>原文　{text(row["source"])}<br>译文　{text(row["translation"])}</div>')


def render(report, original, returns, glossary):
    parts = [PAGE, f"<p>原表　{text(original.name)}</p>"]
    for number, path in enumerate(returns, 1):
        parts.append(f"<p>回稿 {number}　{text(path.name)}</p>")
    if glossary:
        parts.append(f"<p>术语表　{text(glossary.name)}</p>")
    parts.append("<section>")
    for status, count in report["summary"].items():
        parts.append(f"<span>{LABELS[status]}<b>{count}</b></span>")
    parts.append("</section>")
    if not report["items"]:
        parts.append('<article class="ok">本次核对未发现差异。译文含义仍需人工确认。</article>')
    types = {"PRODUCT_OPTION": "选项名称", "PRODUCT_OPTION_VALUE": "选项值"}
    for number, item in enumerate(report["items"], 1):
        status = item["status"]
        market = text(item["market"]) if item["market"] else "未指定"
        parts.append(f'<article class="{status}"><h2>{number:02d} · {LABELS[status]}</h2>'
                     f'<p>语言　{text(item["locale"])}　市场　{market}</p>')
        if status == "scope":
            parts.append("<p>原表该语言和市场下未见有原文的商品选项名称。"
                         "请确认导出范围，无法据此判断译员是否漏交选项名称。</p>")
        else:
            kind = types.get(item["type"], "资源")
            parts.append(f'<p>{kind}　{text(item["type"])}　ID　{text(item["identification"])}'
                         f'　字段　{text(item["field"])}</p>')
            if item["original"]:
                parts.append(render_row("原表", item["original"]))
            for row in item["returns"]:
                parts.append(render_row(f'回稿 {row["part"]}', row))
            if "term" in item:
                parts.append(render_row("术语表", item["term"]))
        parts.append("</article>")
    return "".join(parts) + "</main></body></html>"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path, metavar="ORIGINAL.csv")
    parser.add_argument("returns", type=Path, nargs="+", metavar="RETURN.csv")
    parser.add_argument("--glossary", type=Path, metavar="TERMS.csv")
    parser.add_argument("--html", type=Path, metavar="NEW.html", help="write a new offline Chinese report")
    args = parser.parse_args()
    csv.field_size_limit(16 * 1024 * 1024)
    try:
        report = check(args.original, args.returns, args.glossary)
        if args.html:
            if args.html.suffix.lower() != ".html":
                raise ValueError("--html requires a new .html file")
            page = render(report, args.original, args.returns, args.glossary)
            with args.html.open("x", encoding="utf-8") as out:
                out.write(page)
        json.dump(report, sys.stdout, ensure_ascii=True)
        print()
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
