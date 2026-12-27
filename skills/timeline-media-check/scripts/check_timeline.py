"""Read an xmeml timeline and compare media names with one local delivery tree."""

import argparse
from collections import defaultdict
from html import escape
import json
import os
from pathlib import Path
import re
import stat
import unicodedata
from urllib.parse import unquote, urlsplit
from xml.etree.ElementTree import TreeBuilder
from xml.parsers import expat


STATES = {
    "missing": "未找到同名文件",
    "ambiguous": "同名冲突",
    "unresolved": "引用待核查",
    "candidate": "单个候选",
    "path_match": "路径相符",
}
MAX_XML_BYTES = 64 * 1024 * 1024
MAX_SHOWN = 20


def local_path(raw):
    if raw.replace("\\", "/").startswith("//") or "://" in raw:
        raise argparse.ArgumentTypeError("Choose a local path.")
    return Path(raw)


def is_link(info):
    return (stat.S_ISLNK(info.st_mode) or
            getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def parse_xml(path):
    if is_link(path.lstat()) or not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError("Select a regular local XML file.")
    with path.open("rb") as f:
        data = f.read(MAX_XML_BYTES + 1)
    if len(data) > MAX_XML_BYTES:
        raise ValueError("XML exceeds 64 MiB. Export a smaller sequence.")

    def check_doctype(name, system, public, internal):
        if name != "xmeml" or internal or system is not None or public is not None:
            raise ValueError("Only the plain xmeml doctype is supported.")

    # Accept Premiere's <!DOCTYPE xmeml> while refusing custom DTDs and entities.
    tree = TreeBuilder()
    parser = expat.ParserCreate()
    parser.StartDoctypeDeclHandler = check_doctype
    parser.StartElementHandler = tree.start
    parser.EndElementHandler = tree.end
    parser.CharacterDataHandler = tree.data
    parser.Parse(data, True)
    root = tree.close()
    if root.tag != "xmeml":
        raise ValueError("Expected Final Cut Pro 7 XML (xmeml).")
    return root


def key(value):
    return unicodedata.normalize("NFC", value).casefold()


def inventory(root):
    """Scan regular files under the supplied root. XML paths never enter filesystem APIs."""
    info = root.lstat()
    if is_link(info) or not stat.S_ISDIR(info.st_mode):
        raise ValueError("Select a local media directory, not a link.")
    by_name = defaultdict(list)
    skipped = 0
    pending = [root]
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                info = entry.stat(follow_symlinks=False)
                if is_link(info):
                    skipped += 1
                elif stat.S_ISDIR(info.st_mode):
                    pending.append(Path(entry.path))
                elif stat.S_ISREG(info.st_mode):
                    relative = Path(entry.path).relative_to(root).as_posix()
                    by_name[key(entry.name)].append(relative)
    for paths in by_name.values():
        paths.sort()
    return by_name, skipped


def original_path(raw):
    value = raw.replace("\\", "/")
    if value.lower().startswith("file:"):
        parts = urlsplit(value)
        if parts.netloc.lower() not in ("localhost", "") or parts.query or parts.fragment:
            return ""
        value = unquote(parts.path, errors="strict").replace("\\", "/")
        if re.match(r"^/[a-zA-Z]:/", value):
            value = value[1:]
    elif re.match(r"^[a-zA-Z][\w+.-]*:", value) and not re.match(r"^[a-zA-Z]:/", value):
        return ""
    if (value.startswith("//") or value.endswith("/") or ".." in value.split("/")
            or any(ord(char) < 32 for char in value)):
        return ""
    return value


def file_sources(root):
    """Collect definitions first, including forward references and project master clips."""
    paths, names = defaultdict(set), defaultdict(set)
    for node in root.iter("file"):
        ident = node.get("id") or node
        path = node.findtext("pathurl", "").strip()
        name = node.findtext("name", "").strip()
        if path:
            paths[ident].add(path)
        if name:
            names[ident].add(name)
    return paths, names


def source(clip, paths, names):
    files = clip.findall("file")
    if len(files) != 1:
        return "", "no_single_file"
    ident = files[0].get("id") or files[0]
    values = paths.get(ident) or names.get(ident, set())
    if len(values) != 1:
        return "", "conflicting_definitions" if values else "missing_definition"
    try:
        value = original_path(next(iter(values)))
    except ValueError:
        value = ""
    return (value, "") if value else ("", "unsupported_path")


def frame(clip, tag):
    value = clip.findtext(tag, "").strip()
    return int(value) if re.fullmatch(r"-?[0-9]{1,12}", value) else None


def suffix_depth(src, relative):
    old = src.split("/")[:-1]
    new = relative.split("/")[:-1]
    depth = 0
    for a, b in zip(reversed(old), reversed(new)):
        if key(a) != key(b):
            break
        depth += 1
    return depth


def check(timeline, media_root):
    root = parse_xml(timeline)
    definitions = file_sources(root)
    items = []
    refs = defaultdict(set)
    for index, seq in enumerate(root.iter("sequence"), 1):
        sequence = seq.findtext("name") or seq.get("id") or f"Sequence {index}"
        for kind, prefix in (("video", "V"), ("audio", "A")):
            for number, track in enumerate(seq.findall(f"media/{kind}/track"), 1):
                for clip in track.findall("clipitem"):
                    path, reason = source(clip, *definitions)
                    name = key(path.split("/")[-1])
                    if path:
                        refs[name].add(path)
                    items.append(dict(sequence=sequence, track=f"{prefix}{number}",
                                      start_frame=frame(clip, "start"), end_frame=frame(clip, "end"),
                                      clip=clip.findtext("name") or clip.get("id") or "",
                                      source=path, reason=reason))
    if not items:
        raise ValueError("No video or audio clipitems in an xmeml sequence.")

    by_name, skipped = inventory(media_root)
    base = media_root.absolute().as_posix()
    summary = dict.fromkeys(STATES, 0)
    for item in items:
        src = item["source"]
        name = key(src.split("/")[-1])
        matches = by_name.get(name, [])
        if not src:
            state = "unresolved"
        elif not matches:
            state = "missing"
        elif len(matches) > 1 or len(refs[name]) > 1:
            state = "ambiguous"
            item["reason"] = "multiple_candidates" if len(matches) > 1 else "distinct_source_paths"
        elif src == base.rstrip("/") + "/" + matches[0] or ("/" in src and src == matches[0]):
            state = "path_match"
        else:
            state = "candidate"
        paths = matches[:MAX_SHOWN]
        item.update(status=state, candidates=paths, candidate_count=len(matches),
                    matching_parent_levels=[suffix_depth(src, p) for p in paths])
        summary[state] += 1
    return dict(summary=summary, items=items, skipped_links=skipped)


REASONS = {
    "no_single_file": "嵌套序列或无唯一文件引用",
    "missing_definition": "缺少文件定义",
    "conflicting_definitions": "同一文件 ID 对应多条来源",
    "unsupported_path": "网络路径或异常引用",
    "multiple_candidates": "交接目录含多个同名文件",
    "distinct_source_paths": "原片来自不同路径，交接目录仅一个同名文件",
}


def render(report):
    def show_frame(value):
        return str(value) if value is not None and value >= 0 else "？"

    cards = "".join(f'<article class="{k}">{v}<b>{report["summary"][k]}</b></article>'
                    for k, v in STATES.items())
    rows = []
    for it in report["items"]:
        choices = []
        for path, depth in zip(it["candidates"], it["matching_parent_levels"]):
            hint = f"末尾相符的目录层数为 {depth}"
            choices.append(f"<div><bdi>{escape(path)}</bdi><small>{hint}</small></div>")
        more = it["candidate_count"] - len(choices)
        if more:
            choices.append(f"<small>另有 {more} 个候选未展开</small>")
        state = it["status"]
        rows.append(
            f'<tr><th>{escape(it["sequence"])} · {it["track"]}'
            f'<small>{show_frame(it["start_frame"])} → {show_frame(it["end_frame"])} 帧</small></th>'
            f'<td>{escape(it["clip"])}<small><bdi>{escape(it["source"]) or "—"}</bdi></small></td>'
            f'<td class="{state}">{STATES[state]}<small>{REASONS.get(it["reason"], "")}</small></td>'
            f'<td>{"".join(choices) or "—"}</td></tr>')
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>剪辑交接检查</title><style>
*{{box-sizing:border-box}}body{{margin:0;background:#f4f7fa;color:#17364d;font:15px/1.55 system-ui,sans-serif}}
main{{max-width:1200px;margin:auto;padding:4vw 3vw}}h1{{border-top:4px solid #1d6175;padding-top:1rem}}
p,small{{color:#51657a}}small,b{{display:block}}b{{font-size:1.6em}}
section{{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:8px;margin:1.5rem 0}}
article,table{{background:white}}article{{padding:1em;border-radius:8px}}
aside{{overflow:auto}}table{{width:100%;min-width:780px;border-collapse:collapse;table-layout:fixed}}
th,td{{text-align:left;padding:12px;vertical-align:top;border-bottom:1px solid #dce4eb;overflow-wrap:anywhere}}
thead{{background:#dae8f0}}.missing,.unresolved{{color:#a63321}}.ambiguous{{color:#8e5300}}
@media screen and (max-width:840px){{
table,tbody,tr,th,td{{display:block;min-width:0}}thead{{display:none}}table{{background:transparent}}
tr{{background:white;border-radius:8px;margin:0 0 12px;padding:0 14px}}
td,th{{padding:10px 0}}td:last-child{{border:0}}
td::before{{display:block;color:#51657a;font-size:.83em;margin-bottom:3px}}
td:nth-child(2)::before{{content:"片段与原路径"}}td:nth-child(3)::before{{content:"检查结果"}}
td:nth-child(4)::before{{content:"交接目录内的候选"}}td:nth-child(3){{font-weight:600}}
td small{{font-weight:400}}
}}
div+div{{margin-top:8px}}@page{{size:landscape}}@media print{{main{{padding:0}}tr{{break-inside:avoid}}
table{{min-width:0}}aside{{overflow:visible}}body{{font-size:10pt}}}}
</style></head><body><main><h1>剪辑交接检查</h1>
<p>按时间线片段统计，跳过 {report["skipped_links"]} 个链接或重解析点。文件名及目录仅供定位，请对照原片与参考画面确认。</p>
<section>{cards}</section><aside><table><thead><tr><th>序列与轨道</th><th>片段与原路径</th>
<th>检查结果</th><th>交接目录内的候选</th></tr></thead><tbody>{"".join(rows)}</tbody></table></aside>
<p>帧位置为序列内的起止边界，问号表示未指定或受转场影响。未读取媒体内容，未修改任何链接。</p>
</main></body></html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("timeline", type=local_path)
    parser.add_argument("media_root", type=local_path)
    parser.add_argument("--html", type=local_path, help="Create a fresh .html report")
    args = parser.parse_args()
    try:
        result = check(args.timeline, args.media_root)
        if args.html:
            if args.html.suffix.lower() != ".html":
                parser.error("Choose an output ending in .html.")
            page = render(result)
            with args.html.open("x", encoding="utf-8") as stream:
                stream.write(page)
    except FileExistsError:
        parser.error("Report already exists. Choose a new name.")
    except (OSError, expat.ExpatError, LookupError, ValueError, UnicodeError):
        parser.error("Check local paths, permissions and Final Cut Pro 7 XML (xmeml) input.")
    print(json.dumps(result, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
