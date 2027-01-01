"""Standalone, printable ZIP filename review. No local source or destination paths."""

from html import escape
from unicodedata import category, normalize


_GUIDE = {
    "duplicate": ("重复条目", "核对各版本的内容，再决定保留或分别命名。"),
    "name_collision": ("同名风险", "给每个版本加上不同的编号，避免解压后相互覆盖。"),
    "folder_alias": ("目录名不一致", "确认是否要合并目录。同一目录请统一拼写，不同目录请分别命名。"),
    "file_folder": ("文件与目录同名", "为文件或目录换名，并更新引用它的路径。"),
    "reserved": ("Windows 保留名", "在名称主体前加上项目代号。仅改扩展名可能无效。"),
    "invalid_char": ("不兼容字符", "替换不兼容的字符，再检查是否产生重名。"),
    "trailing": ("末尾有空格或句点", "移除末尾的空格和句点，再核对是否与其他名称重复。"),
    "path_length": ("路径超长", "先缩短包内目录名或文件名，再加上接收目录复查总长度。"),
    "component_length": ("单段名称过长", "缩短超长的文件名或文件夹名。"),
    "unusual_path": ("路径格式异常", "改用从交付包根目录开始的相对路径，逐段核对目录名。"),
    "backslash": ("反斜杠", "重新打包时用正斜杠分隔目录。"),
    "symlink": ("符号链接", "核对收件方能否还原链接，并确认目标文件在交付范围内。"),
}

_STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#f3f5f3;color:#153732;font:15px/1.5 system-ui,"Microsoft YaHei",sans-serif}
main{max-width:1040px;margin:auto;padding:32px clamp(16px,4vw,44px)}
header{border-top:5px solid #136e5d;border-bottom:1px solid #b2c8c0;padding:15px 0}
header>div,footer{display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px}
header>div{font:700 13px/1.5 monospace;color:#136e5d;letter-spacing:.1em}
h1{font-size:clamp(24px,3vw,32px);margin:10px 0 15px}
dl{display:flex;margin:0;gap:4%}
dl div{min-width:0;flex:1}
dt,p,footer,.meta{color:#49605c;font-size:13px}
dd{margin:0;font-size:clamp(22px,3.5vw,36px);line-height:1.3;font-weight:650;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
.warn{color:#a03d19}
.meta{margin:12px 0 20px}
article{display:grid;grid-template-columns:max-content minmax(0,1fr) minmax(0,1fr);gap:14px;align-items:start;
  margin:12px 0;padding:18px;border:1px solid #d4dfdb;border-radius:10px;background:white}
.num{padding:0 5px;font:bold 15px/27px monospace;background:#ffebd9;color:#903714;text-align:center;border-radius:6px}
h2{font-size:17px;line-height:27px;margin:0 0 4px}
p{margin:5px 0 0;overflow-wrap:anywhere}
ul{list-style:none;margin:0;padding:0;background:#eff5f2;border-radius:7px}
li{display:flex;gap:12px;padding:8px 12px;break-inside:avoid}
li+li{border-top:1px solid #d3e2dc}
small{color:#156956;font-weight:bold}
code{font:14px/1.5 Consolas,monospace;white-space:break-spaces;overflow-wrap:anywhere;min-width:0}
mark{color:#96380f;background:#ffe6c8;border-radius:3px}
footer{border-top:1px solid #c9d8d1;margin-top:22px;padding-top:13px}
@media(max-width:700px){article{grid-template-columns:max-content minmax(0,1fr);gap:10px;padding:13px}
  ul{grid-column:1/-1}dt span{display:block}dt{font-size:12px}}
@media print{body{background:white}main{max-width:none;padding:0}article{break-inside:avoid}
  header,.meta{break-after:avoid}article,ul{border-color:#899e98}mark{border:1px dotted}}
"""


def _text(value, *, path=False):
    """Expose control and direction marks, keeping file names isolated from labels."""
    show_marks = path and normalize("NFC", value) != value
    result = []
    for char in str(value):
        if char == " ":
            result.append("<mark>␠</mark>" if path else " ")
        elif (category(char) in {"Cc", "Cf", "Cs", "Zl", "Zp", "Zs"}
              or (show_marks and category(char).startswith("M"))):
            result.append(f"<mark>U+{ord(char):04X}</mark>")
        else:
            result.append(escape(char))
    return "".join(result)


def _finding(number, item):
    title, action = _GUIDE.get(item["code"], ("需要复核", "请核对以下路径。"))
    members = "".join(
        f'<li><small>#{int(m["index"])}</small><code><bdi dir="ltr">'
        f'{_text(m["path"], path=True) or "<mark>空 / Empty</mark>"}</bdi></code></li>'
        for m in item["members"]
    )
    return f"""<article><span class="num">{number:02}</span>
<div><h2>{title}</h2>{action}<p lang="en">{_text(item['detail'])}</p></div>
<ul>{members}</ul></article>"""


def render(report: dict) -> str:
    """Show the scanner's findings with one-based member numbers."""
    findings = report.get("findings", [])
    count = int(report.get("entries", 0))
    affected = int(report.get("affected", 0))
    prefix = int(report.get("prefix_units", 0))
    limit = int(report.get("max_path", 259))
    source = "ZIP" if report.get("source") == "zip" else "MANIFEST"
    scope = (f"含目标目录前缀 {prefix} · Includes {prefix} prefix units" if prefix
             else "仅计相对路径 · Relative paths only")
    rows = "".join(_finding(i, f) for i, f in enumerate(findings, 1))
    if not rows:
        message = ("本次未发现命名问题 · No naming issues found" if count
                   else "没有可检查的条目 · No entries to check")
        rows = f"<h2>{message}</h2>"
    return f"""<!doctype html>
<html lang="zh-Hans"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>文件名交付检查 · ZIP Name Check</title><style>{_STYLE}</style></head>
<body><main>
<header><div><span>ZIP NAME CHECK</span><span>{source} / WINDOWS</span></div>
<h1>文件名交付检查</h1>
<dl><div><dt>检查条目 <span>Entries</span></dt><dd>{count:,}</dd></div>
<div><dt>涉及条目 <span>Affected</span></dt><dd class="{'warn' if affected else ''}">{affected:,}</dd></div>
<div><dt>复核项 <span>Findings</span></dt><dd>{len(findings):,}</dd></div></dl></header>
<div class="meta">路径预算 · Path limit {limit} UTF-16 units &nbsp; / &nbsp; {scope}</div>
{rows}
<footer><span># 条目序号 · Entry number　<mark>␠</mark> 空格 · Space　<mark>U+</mark> 字符编码 · Code point</span>
<span>仅核对名称，未解压 · Names only, no extraction</span></footer>
</main></body></html>"""
