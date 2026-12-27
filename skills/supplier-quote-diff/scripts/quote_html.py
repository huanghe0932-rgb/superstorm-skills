"""Render a self-contained, read-only supplier quote comparison."""

from html import escape


_STATES = {
    "increased": ("涨价", "Higher"),
    "decreased": ("降价", "Lower"),
    "new_only": ("仅新表", "New only"),
    "old_only": ("仅旧表", "Old only"),
    "unchanged": ("价格不变", "Unchanged"),
    "review": ("待核对", "Review"),
}
_REASONS = {
    "duplicate_old": "旧表货号重复 / Duplicate in old",
    "duplicate_new": "新表货号重复 / Duplicate in new",
    "invalid_old_price": "旧价无效 / Invalid old price",
    "invalid_new_price": "新价无效 / Invalid new price",
    "missing_sku": "缺少货号 / Missing SKU",
    "missing": "缺少值 / Missing",
    "changed": "取值不同 / Changed",
}
_CSS = """
*{box-sizing:border-box}
body{margin:0;color:#173432;background:#f3f6f3;font:15px/1.5 system-ui,sans-serif}
main{max-width:1200px;margin:auto;padding:4vw 3vw}
h1{font-size:clamp(1.6rem,4vw,2.4rem);margin:0;letter-spacing:.02em}
header{border-top:4px solid #006955;padding-top:20px}
header small{letter-spacing:.13em;text-transform:uppercase;color:#006955;font-weight:700}
p,footer{font-size:.88rem;color:#48605b;overflow-wrap:anywhere}
section{display:grid;grid-template-columns:repeat(6,1fr);gap:8px;margin:24px 0}
article,div{background:white;border:1px solid #d6e2dd;border-radius:10px}
article{padding:12px;font-weight:600}
strong{display:block;font-size:1.6rem;line-height:1.25;margin-top:10px}
small{display:block;font-weight:400;font-size:.8em;color:#526660}
.increased{color:#a0351b}.decreased{color:#006955}.review{color:#8b5500}
div{overflow-x:auto}
table{border-collapse:collapse;width:100%;min-width:800px}
th,td{padding:14px 12px;border-bottom:1px solid #e1eae6;text-align:left;vertical-align:top}
thead{background:#e4eee9}
td:nth-child(n+3):nth-child(-n+6),thead th:nth-child(n+3):nth-child(-n+6){text-align:right}
td:nth-child(2){white-space:nowrap;font-weight:600}
tbody th,td:last-child,td small{overflow-wrap:anywhere;max-width:18em}
tbody th{white-space:pre-wrap}
bdi{unicode-bidi:isolate}
td bdi{white-space:nowrap;font: .94em ui-monospace,monospace}
footer{margin-top:16px}
@media(max-width:800px){section{grid-template-columns:repeat(3,1fr)}}
@media(max-width:420px){section{grid-template-columns:repeat(2,1fr)}}
@page{size:landscape;margin:12mm}
@media print{
 body{background:white;font-size:10pt}main{padding:0}header{padding-top:6px}
 div{overflow:visible;border:0}table{min-width:0;table-layout:fixed}
 th,td{padding:6px;overflow-wrap:anywhere}td bdi{white-space:normal}
 section{grid-template-columns:repeat(6,1fr);margin:12px 0}article{padding:6px}
 tr,article{break-inside:avoid}p,footer{font-size:9pt}
}
"""


def _text(value):
    return escape(str(value))


def _reason(reason):
    code, sep, column = reason.partition(":")
    label = _REASONS.get(code, _text(code))
    return f"{label} · {_text(column)}" if sep else label


def _number(value, suffix=""):
    return "—" if value is None else f"<bdi>{_text(value)}{suffix}</bdi>"


def _price(value, lines):
    location = ", ".join(_text(n) for n in lines)
    note = f"<small>行 / L {location}</small>" if location else ""
    return f"<td>{_number(value)}{note}</td>"


def _row(item):
    status = item["status"]
    label, en = _STATES[status]
    sku = _text(item["sku"]) or "<small>空白 / Blank</small>"
    reasons = "<br>".join(map(_reason, item["reasons"]))
    return (
        f'<tr><th scope="row"><bdi>{sku}</bdi></th>'
        f'<td class="{_text(status)}">{label}<small>{en}</small></td>'
        + _price(item["old_price"], item["old_lines"])
        + _price(item["new_price"], item["new_lines"])
        + f'<td>{_number(item["delta"])}</td><td>{_number(item["percent"], "%")}</td>'
        + f'<td>{reasons}</td></tr>'
    )


def render(report: dict) -> str:
    """Return HTML with all input values confined to escaped text."""
    cards = "".join(
        f'<article class="{key}">{zh}<small>{en}</small>'
        f'<strong>{_text(report["summary"][key])}</strong></article>'
        for key, (zh, en) in _STATES.items()
    )
    checks = " · ".join(map(_text, report["checks"])) or "无 / None"
    columns = [("货号", "SKU"), ("状态", "Status"), ("旧价", "Old price"),
               ("新价", "New price"), ("差额", "New − old"), ("涨跌幅", "Change"),
               ("核对原因", "Review notes")]
    headings = "".join(f'<th scope="col">{zh}<small>{en}</small></th>' for zh, en in columns)
    rows = "".join(map(_row, report["items"])) or '<tr><td colspan="7">无记录 / No items</td></tr>'
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>供应商报价对比 · Supplier quote comparison</title><style>{_CSS}</style></head>
<body><main><header><small>Supplier quote comparison</small><h1>供应商报价对比</h1>
<p>可比性核对列 / Matching terms · {checks}</p></header>
<section>{cards}</section>
<div role="region" aria-label="报价明细 / Quote details" tabindex="0">
<table><thead><tr>{headings}</tr></thead><tbody>{rows}</tbody></table></div>
<footer>价格下方为原表行号。旧价为零时不计算涨跌幅。「仅旧表」表示新表未列出该货号，请向供应商确认供货状态。
<small>Line numbers refer to the source files. No percentage is calculated for a zero old price.
An item absent from the new quote may still be available.</small></footer>
</main></body></html>"""
