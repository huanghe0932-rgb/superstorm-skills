"""Render the pick list as a private, self-contained HTML report."""

from html import escape
from pathlib import PureWindowsPath


LABELS = {
    "matched": "已匹配", "duplicate": "重复选择", "missing": "未找到原片",
    "ambiguous": "原片重名", "empty": "空文件", "sidecar_conflict": "XMP 冲突",
}
REVIEW = {"missing", "ambiguous", "empty", "sidecar_conflict"}

STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#f4f5f1;color:#152e30;font:15px/1.6 system-ui,"Microsoft YaHei",sans-serif;
font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
main{max-width:1100px;margin:auto;padding:clamp(16px,4vw,52px)}
header{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:6px;
border-top:4px solid #16675c;padding:18px 0}
h1{margin:0;font-size:clamp(24px,4vw,32px);letter-spacing:.03em}
p{margin:4px 0}header p,footer,small,th{color:#526564;font-size:14px}
section{padding:16px 20px;background:#133f3d;color:white;border-radius:8px}
h2{font-size:19px;margin:0}section p{color:#cce8de;margin-bottom:0}
aside{margin-top:14px;border-left:3px solid #b45e24;padding:6px 14px;background:#fff6e8;color:#723914}
code,bdi{font:14px/1.6 ui-monospace,Consolas,monospace;white-space:pre-wrap}
dl{display:flex;flex-wrap:wrap;gap:12px 28px;margin:20px 0}
dl div{display:flex;align-items:baseline;gap:10px}dd{margin:0;font-size:22px;font-weight:650}
table{width:100%;border-collapse:collapse;background:white;table-layout:fixed}
th,td{padding:12px 14px;border-bottom:1px solid #d8e1dd;text-align:left;vertical-align:top}
thead th{background:#e2e9e5}thead th:first-child{width:12%}thead th:nth-child(2){width:29%}
thead th:nth-child(3){width:20%}
tbody th{font-weight:500}small,bdi{display:block}small bdi{font-size:13px}
strong{color:#994122}.matched strong{color:#006858}.duplicate strong{color:#526564}
footer{margin-top:16px}
@media screen and (max-width:760px){
table,tbody{display:block;background:transparent}thead{display:none}
tr{display:grid;grid-template-columns:1fr auto;background:white;border-radius:8px;padding:14px;
gap:6px;margin-bottom:12px}
td,th{min-width:0;border:0;padding:0}tbody th:before{content:attr(data-label) " "}
td:nth-child(3){grid-row:1;grid-column:2;text-align:right}
td:nth-child(2),td:nth-child(4){grid-column:1/-1}
td:nth-child(4){border-top:1px solid #d8e1dd;padding-top:7px}
td:nth-child(4):before{content:"原片与附件";display:block;font-size:13px;color:#526564}
}
@media print{
main{padding:0}body,section,section p,aside{background:white;color:#111}
body,th,small,bdi,small bdi,code{font-size:10pt}section{padding:8px 0;border-block:1px solid}
tr,section,aside,dl{break-inside:avoid}td,th{padding:6px}thead{display:table-header-group}
}
"""


def filename(value):
    path = PureWindowsPath(value)
    if path.anchor or ".." in path.parts or "://" in value:
        value = path.name
    return f"<bdi>{escape(value)}</bdi>"


def row(item, number_label):
    state = item["status"]
    label = LABELS[state]
    paths = "".join(filename(p) for p in item["candidates"])
    paths += "".join(f"<small>{filename(p)}</small>" for p in item["sidecars"])
    if state == "duplicate" and item["duplicate_of"] is not None:
        unit = "行" if number_label == "行号" else "项"
        label += f'<small>同第 {int(item["duplicate_of"])} {unit}</small>'
    return (f'<tr class="{state}"><th scope="row" data-label="{number_label}">{int(item["line"])}</th>'
            f'<td>{filename(item["pick"])}</td><td><strong>{label}</strong></td>'
            f'<td>{paths or "—"}</td></tr>')


def render(report):
    """Return a printable report, keeping the original line references visible."""
    counts = report["summary"]
    blocked = sum(counts.get(key, 0) for key in REVIEW)
    folder = report["input_kind"] == "folder"
    number_label = "序号" if folder else "行号"
    source = "JPEG 文件夹" if folder else "选片清单"
    scope = "RAW 与随附 XMP" if report["with_xmp"] else "仅 RAW"
    if blocked:
        heading = f"有 {blocked} 项待核对，整批未复制"
    elif report["mode"] == "copied":
        heading = "复制完成"
    else:
        heading = "选片预览，尚未复制"

    size = int(report["bytes"])
    volume = f"{size:,} 字节"
    for exponent, suffix in ((30, "GiB"), (20, "MiB"), (10, "KiB")):
        if size >= 2 ** exponent:
            volume = f"{size / 2 ** exponent:,.1f} {suffix}"
            break
    tips = []
    if counts.get("ambiguous"):
        tips.append("请核对同名原片，在选片清单中写明相对于原片根目录的路径，"
                    "例如 <code>Card A/IMG_0001.CR3</code>。")
    if counts.get("missing"):
        tips.append("请确认选片文件名与原片对应，并检查存储卡是否已导入。")
    if counts.get("empty") or counts.get("sidecar_conflict"):
        tips.append("请检查空文件和 XMP 归属。同目录多份同名原片共用一份 XMP 时也需核对。")
    if report["skipped_links"]:
        tips.append(f'扫描跳过了 {int(report["skipped_links"])} 个链接或重解析点。')
    notice = "<aside>" + "".join(f"<p>{tip}</p>" for tip in tips) + "</aside>" if tips else ""
    totals = "".join(f'<div><dt>{label}</dt><dd>{int(counts.get(key, 0))}</dd></div>'
                     for key, label in LABELS.items() if counts.get(key) or key == "matched")
    ordered = sorted(report["items"], key=lambda item: item["status"] not in REVIEW)
    rows = "".join(row(item, number_label) for item in ordered)
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>选片与原片对照</title><style>{STYLE}</style></head>
<body><main>
<header><h1>选片与原片对照</h1><p>{source} · 共 {len(ordered)} 项 · {scope}</p></header>
<section><h2>{heading}</h2><p>已匹配的文件去重后共 {int(report["files"])} 个，合计 {volume}</p></section>
{notice}<dl>{totals}</dl>
<table aria-label="选片对照明细"><thead><tr><th>{number_label}</th><th>客户选片</th><th>核对结果</th>
<th>原片与附件</th></tr></thead><tbody>{rows}</tbody></table>
<footer>按文件名核对，未比对画面。重复选择只计一次。报告含文件名，请妥善保管。</footer>
</main></body></html>"""
