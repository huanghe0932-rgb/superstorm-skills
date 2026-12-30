"""Static, self-contained meeting report. Only the free slots and labels are shown."""
from datetime import datetime
from html import escape


STYLE = """
*{box-sizing:border-box}
body{margin:0;color:#162e39;background:#f3f5f5;font:15px/1.55 system-ui,"Microsoft YaHei",sans-serif}
main{width:min(1100px,94%);margin:30px auto}
header,section,details{background:white;border:1px solid #d8e2e3;border-radius:15px;margin:16px 0}
header{padding:25px 32px;color:white;background:#123244;border:0}
header b{color:#83e4cf;font-size:12px;letter-spacing:2.5px}
h1{font-size:clamp(23px,4vw,32px);margin:6px 0 4px;line-height:1.4}
header p{margin:0;color:#dce9ee;display:flex;gap:5px 22px;flex-wrap:wrap;overflow-wrap:anywhere}
h1 span{display:inline-block;font-size:.7em;font-weight:400;color:#dce9ee}
h2{font-size:18px;margin:0 0 10px}
small,footer,.muted{color:#49616c;font-size:13px;font-weight:400}
summary{padding:16px 24px;cursor:pointer;color:#006656;font-size:19px;font-weight:650}
summary small{margin-left:12px}
.scroll{overflow:auto;border-top:1px solid #d8e2e3;border-radius:0 0 15px 15px}
table{border-collapse:collapse;width:100%;text-align:left;font-variant-numeric:tabular-nums}
th,td{padding:10px 24px;border-bottom:1px solid #e6eded;vertical-align:middle}
thead th{background:#f5f9fa;overflow-wrap:anywhere;min-width:168px}
tr:last-child td,tbody tr:last-child th{border-bottom:0}
td{white-space:nowrap;font-weight:600}
table small{display:block}
tbody th{font-weight:500;white-space:nowrap}
.changed{color:#924414;background:#fff5e6}
.changed small,.flag{color:#924414}
.flag{font-size:12px;font-weight:500}
section{padding:18px 24px}
.line{display:flex;gap:10px 20px;flex-wrap:wrap;align-items:center;padding:5px 0}
.line time{font-variant-numeric:tabular-nums;width:100px}
.options{display:flex;gap:6px;flex-wrap:wrap;flex:1;min-width:min(100%,170px)}
.chip,.common{border-radius:6px;background:#eff3f5;padding:3px 10px;font-variant-numeric:tabular-nums}
.common{color:#075e53;background:#daf5ec;font-weight:650}
.empty{color:#923a1c}
footer{padding:0 4px 20px}
@media(max-width:650px){
main{margin:12px auto}header,section,summary{padding:16px}
h1 span{display:block;margin:4px 0}header p{font-size:13px;gap:3px 14px}
summary small{display:block;margin:4px 0 0}
table,tbody,tr,td,th{display:block}
thead{display:none}
tbody th{background:#ecf2f3}
td,th{padding:8px 15px}
td:before{content:attr(data-label);white-space:normal;overflow-wrap:anywhere;display:block;color:#49616c;font-size:13px}
.line{display:block}.options{margin-top:4px}
}
"""


def cell(item, last, day):
    start, end = (datetime.fromisoformat(item[key]) for key in ("start", "end"))
    label = escape(item["name"] + " · " + item["zone"])
    changed = last and item["start"][11:16] != last["start"][11:16]
    css = "changed" if changed else ""
    flag = ' <span class="flag">变动</span>' if changed else ""
    date = "" if item["start"][:10] == day else start.strftime("%Y-%m-%d · ")
    clock = start.strftime("%H:%M") + " – " + end.strftime("%H:%M")
    if end.date() != start.date():
        clock += " (+1)"
    return (f'<td class="{css}" data-label="{label}">{clock}{flag}'
            f'<small>{date}UTC{item["start"][16:]}</small></td>')


def series(slot, data, expanded):
    heads = "".join(f'<th scope="col">{escape(p["name"])}<small>{escape(p["zone"])}</small></th>'
                    for p in data["people"])
    rows = []
    previous = [None] * len(data["people"])
    for week, meeting in zip(data["weeks"], slot["occurrences"]):
        day = week["date"]
        cells = "".join(cell(item, last, day) for item, last in zip(meeting["local"], previous))
        utc = meeting["utc"]
        utc_date = "" if utc[:10] == day else utc[:10] + " "
        stamp = f'{utc_date}{utc[11:16]} UTC'
        rows.append(f'<tr><th scope="row">{day}<small>{stamp}</small></th>{cells}</tr>')
        previous = meeting["local"]
    return (
        f'<details{" open" if expanded else ""}><summary>{slot["time"]}'
        f'<small>{escape(data["anchor"])} · 固定开始时间 / Fixed start</small></summary>'
        '<div class="scroll"><table><thead><tr><th scope="col">基准日期<small>UTC start</small></th>'
        f'{heads}</tr></thead><tbody>{"".join(rows)}</tbody></table></div></details>'
    )


def render(data):
    common = {slot["time"] for slot in data["slots"]}
    weeks = data["weeks"]
    zone = escape(data["anchor"])
    weekday = datetime.fromisoformat(weeks[0]["date"]).weekday()
    day_name = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")[weekday]
    count = len(common)
    title = f'{count} 个固定开会时间' if common else "没有每周都合适的时间"
    parts = [f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>跨时区排期 · Meeting overlap</title><style>{STYLE}</style></head>
<body><main><header><b>MEETING OVERLAP　/　跨时区排期</b>
<h1>{title} <span>{count} weekly {"option" if count == 1 else "options"}</span></h1>
<p><span>{zone}</span><span>周{"一二三四五六日"[weekday]} {day_name}</span>
<span>{weeks[0]["date"]} → {weeks[-1]["date"]}</span><span>{len(weeks)} 周 · {data["minutes"]} min</span></p>
</header>"""]
    if common:
        parts.append('<div class="muted">均为当地时间。橙色标记与上周不同的开始时间，(+1) 表示次日结束。'
                     ' Local times · Orange marks changed starts · (+1) ends next day.</div>')
    else:
        names = " · ".join(f'{escape(p["name"])} ({escape(p["zone"])})' for p in data["people"])
        parts.append(f'<section>{names}<p>请逐周查看可选时间，或调整时长和起始间隔。'
                     ' Check individual weeks or try a shorter meeting or smaller step.</p></section>')
    parts.extend(series(slot, data, i == 0) for i, slot in enumerate(data["slots"]))
    parts.append(f'<section><h2>每周可选开始时间 · {zone}</h2>'
                 f'<small>Weekly starts · {data["step"]} min grid · ✓ 每周都合适 / all weeks</small>')
    for week in weeks:
        chips = "".join(f'<span class="common">✓ {t}</span>' if t in common
                        else f'<span class="chip">{t}</span>' for t in week["starts"])
        if not chips:
            chips = '<span class="empty">无可选时间 / No overlap</span>'
        parts.append(f'<div class="line"><time>{week["date"]}</time>'
                     f'<div class="options">{chips}</div></div>')
    parts.append('</section><footer>仅依据给定时段计算，未读取日历或发送邀请。'
                 ' Based on supplied hours only. No calendar access or invitations.</footer></main></body></html>')
    return "\n".join(parts)
