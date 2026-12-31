"""Render a WAV gap scan as a standalone, printable listening guide."""

_KINDS = {
    "leading": "片头 · Start",
    "internal": "中段 · Middle",
    "trailing": "片尾 · End",
    "whole": "全段 · Whole",
}


def _clock(frames, rate):
    seconds, ms = divmod((frames * 1000 + rate // 2) // rate, 1000)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02}.{ms:03}"


def _timeline(regions, frames, rate):
    """Coalesce subpixel gaps in dense scans. The table keeps every interval."""
    bars = []
    if frames:
        last = -1
        for region in regions:
            left = int(region["start_frame"]) / frames
            right = int(region["end_frame"]) / frames
            if (left - last) * 2048 < 1:
                bars[-1][1] = right
            else:
                bars.append([left, right])
            last = right
    markers = "".join(
        f'<i style="left:{left:.6%};width:{right - left:.6%}"></i>'
        for left, right in bars
    )
    ticks = "".join(
        f"<span>{_clock(frames * i, rate * 4)}</span>" for i in range(5)
    )
    scale = f'<div class="track">{markers}</div><div class="ticks">{ticks}</div>'
    if len(bars) < len(regions):
        scale += '<div class="note">相邻标记已合并，请以清单为准。<br>Nearby markers are grouped. See the table for individual intervals.</div>'
    return scale


def _row(number, region, rate):
    start, end = int(region["start_frame"]), int(region["end_frame"])
    return f"""<tr>
<th scope="row">{number:03}</th><td>{_KINDS[region["kind"]]}</td>
<td data-label="开始 Start">{_clock(start, rate)}</td>
<td data-label="结束 End">{_clock(end, rate)}</td>
<td data-label="时长 Duration">{_clock(end - start, rate)}</td>
<td data-label="试听起点 Listen from">{_clock(max(0, start - rate), rate)}</td>
</tr>"""


def render_html(report: dict) -> str:
    """Use only scanner numbers and known labels. Never embed the source path."""
    rate, frames = int(report["sample_rate"]), int(report["frames"])
    regions = report["regions"]
    quiet = int(report["quiet_frames"])
    channel = report["channel"]
    selected = "全部声道 · All channels" if channel == "all" else f"声道 · Channel {int(channel)}"
    table = ""
    if regions:
        rows = "".join(_row(i, item, rate) for i, item in enumerate(regions, 1))
        table = f"""<table aria-label="听审清单 · Listening guide">
<thead><tr><th>#</th><th>位置 · Position</th><th>开始 · Start</th>
<th>结束 · End</th><th>时长 · Duration</th><th>试听起点 · Listen from</th></tr></thead>
<tbody>{rows}</tbody></table>"""
    else:
        table = """<div class="empty"><b>没有符合条件的片段 · No matches</b>
<p>所选声道中没有持续足够久的低电平区间。可缩短最短时长或提高阈值后重试。<br>
No quiet stretch met the duration requirement on the selected channel(s).
Try a shorter minimum or a higher threshold.</p></div>"""

    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>长静音检查 · WAV Silence Map</title><style>{_CSS}</style></head>
<body><main>
<header>
<div class="brand"><b>WAV SILENCE MAP</b><span>{rate:,} Hz · {int(report['sample_width_bits'])} bit · {int(report['channels'])} ch</span></div>
<h1>长静音检查 <small lang="en">Quiet intervals</small></h1>
<dl>
<div><dt>候选片段 · Candidates</dt><dd>{len(regions):,}</dd></div>
<div><dt>候选总时长 · Combined</dt><dd>{_clock(quiet, rate)}</dd></div>
<div><dt>录音时长 · Recording</dt><dd>{_clock(frames, rate)}</dd></div>
</dl>
<div class="legend">候选位置 · Candidate locations</div>
{_timeline(regions, frames, rate)}
</header>
<div class="settings"><span>{selected}</span>
<span>阈值 · Threshold <b>{float(report['threshold_dbfs']):g} dBFS</b></span>
<span>最短时长 · Minimum <b>{int(report['min_ms']):,} ms</b></span></div>
<h2>听审清单 <small lang="en">Listening guide</small></h2>
<p>从候选片段前 1 秒开始试听，最早从录音开头开始。低电平区间仍可能有人声，剪辑前请听完整段。<br>
<span lang="en">Listen from one second before each interval or from the start of the recording.
Quiet audio may contain speech. Review each interval before editing.</span></p>
{table}
<footer>时间四舍五入到毫秒，结束位置不计入片段。精确帧位置见 JSON。<br>
<span lang="en">Times are rounded to milliseconds. End points are exclusive. See JSON for exact frames.</span></footer>
</main></body></html>"""


_CSS = """
*{box-sizing:border-box}
body{margin:0;background:#f2f5f6;color:#122838;font:15px/1.55 system-ui,"Microsoft YaHei",sans-serif}
main{max-width:1120px;margin:auto;padding:clamp(12px,4vw,42px)}
header{background:#102638;color:#fff;padding:clamp(18px,4vw,38px);border-radius:20px 20px 0 0}
.brand,.ticks,.settings{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px}
.brand{color:#c2d7e1;font-size:13px}
.brand b{letter-spacing:.14em;color:#62ebc9}
h1,h2{line-height:1.3;letter-spacing:.015em}
h1{font-size:clamp(26px,4vw,38px);margin:24px 0}
small{font-size:.63em;font-weight:500;color:inherit;opacity:.85;display:inline-block}
dl{display:flex;flex-wrap:wrap;gap:16px 26px;margin:0 0 30px}
dl div{flex:1 1 auto}
dt,.legend{color:#d4e3eb;font-size:13px}
dd,.ticks,td[data-label],tbody th{font-variant-numeric:tabular-nums}
dd{font-weight:650;font-size:clamp(21px,3vw,31px);margin:1px 0 0}
dl div:first-child dd{color:#62ebc9}
.legend:before{content:"";display:inline-block;width:10px;height:10px;background:#62ebc9;margin-right:8px;border-radius:2px}
.track{position:relative;height:32px;overflow:hidden;margin:10px 0 6px;border-radius:4px;
background:repeating-linear-gradient(90deg,#698191 0 1px,transparent 1px 5%),#324a5e}
.track i{position:absolute;height:100%;min-width:1px;background:#62ebc9}
.ticks{position:relative;font-size:12px;color:#d4e3eb}
.note{margin-top:10px;font-size:13px}
.ticks span:not(:first-child,:last-child){position:absolute;left:50%;transform:translateX(-50%)}
.ticks span:nth-child(2){left:25%}.ticks span:nth-child(4){left:75%}
.settings{background:#fff;border-radius:0 0 16px 16px;padding:16px 24px;font-size:14px}
h2{margin:32px 0 8px;font-size:24px}
p,footer{color:#455d6b;font-size:14px;margin:0 0 20px}
table,.empty{width:100%;border-spacing:0;background:#fff;text-align:left;border-radius:12px;overflow:hidden}
th,td{padding:14px 12px;white-space:nowrap}
thead{background:#dfe8ed;font-size:13px}
tbody tr+tr>*{border-top:1px solid #dae4e9}
tbody th{color:#516875}
td:last-child{color:#006350;font-weight:700;background:#e1f7f0}
tbody tr:hover{background:#f2faf9}
.empty{padding:22px}.empty p{margin:6px 0 0}
footer{margin:22px 0;font-size:13px}
@media screen and (max-width:940px){
  .settings{justify-content:flex-start;gap:6px 20px;padding:14px}
  table,tbody{display:block;background:transparent}
  thead{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
  tr{display:grid;grid-template-columns:auto 1fr;background:#fff;margin-bottom:12px;border-radius:12px;overflow:hidden}
  td,th{padding:9px 12px}
  tbody tr+tr>*{border:0}
  tbody th,td:nth-child(2){background:#dfe8ed;font-weight:700}
  td[data-label]{grid-column:1/-1;display:flex;justify-content:space-between;flex-wrap:wrap;gap:4px}
  td:before{content:attr(data-label);font-size:13px}
}
@media screen and (max-width:640px){.ticks span:nth-child(even){display:none}}
@media screen and (max-width:400px){.ticks span:nth-child(3){display:none}}
@media print{
  @page{margin:12mm}
  body,header{background:white;color:black}
  main{padding:0}
  header{padding:0 0 12px}
  header *,dl div:first-child dd,.brand b{color:black}
  .track,.legend:before,.track i{print-color-adjust:exact;-webkit-print-color-adjust:exact}
  .track{background:#e1e6ed;border:1px solid #555}
  .legend:before,.track i{background:#333}
  .settings{padding:0;font-size:9pt}
  h1,h2{margin:10px 0}
  dd{font-size:16pt}
  table{overflow:visible}
  th,td,thead{padding:6px 2px;font-size:9pt}
  tr,header{break-inside:avoid}
  h2,p{break-after:avoid}
}
"""
