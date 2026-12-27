"""Read PowerPoint slide media references without opening any linked content."""

import argparse
from collections import Counter
from html import escape
import json
import ntpath
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import posixpath
import re
import stat
from urllib.parse import unquote
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZipFile
import zlib


LABELS = {
    "embedded": "已内嵌", "relative": "随包找到", "missing": "缺少文件",
    "outside": "目录范围外", "absolute": "本机绝对路径", "remote": "网络位置",
    "invalid": "无法核对",
}
TAGS = {"videoFile": "video", "quickTimeFile": "video", "audioFile": "audio",
        "wavAudioFile": "audio", "snd": "audio", "sndTgt": "audio", "media": "media"}
KINDS = {"video": "视频", "audio": "音频", "media": "音视频", "package": "文件"}
SHAPES = {"pic", "sp", "graphicFrame", "cxnSp", "grpSp"}
BAD_PACKAGE = (OSError, KeyError, ValueError, RuntimeError, ET.ParseError, BadZipFile,
               zlib.error, EOFError, LookupError, OverflowError)


def local_name(tag):
    return tag.rsplit("}", 1)[-1]


def reference(node):
    for key, value in node.attrib.items():
        if key.startswith("{") and local_name(key) in ("id", "embed", "link"):
            return value
    return None


def reparse(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def local_path(path):
    """Refuse UNC and links in caller-selected paths before enumerating a folder."""
    if str(path).replace("\\", "/").startswith("//"):
        raise ValueError
    path = Path(os.path.abspath(path))
    for parent in reversed(path.parents):
        if reparse(parent.lstat()):
            raise ValueError
    return path


def decks_in(path):
    info = path.lstat()
    if reparse(info):
        raise ValueError
    if stat.S_ISREG(info.st_mode) and path.suffix.lower() == ".pptx":
        return path.parent, [path]
    if not stat.S_ISDIR(info.st_mode):
        raise ValueError
    decks = []

    def fail(exc):
        raise exc

    for base, dirs, files in os.walk(path, onerror=fail, followlinks=False):
        dirs[:] = [d for d in dirs if not reparse((Path(base) / d).lstat())]
        for name in files:
            candidate = Path(base) / name
            if candidate.suffix.lower() != ".pptx" or name.startswith("~$"):
                continue
            entry = candidate.lstat()
            if stat.S_ISREG(entry.st_mode) and not reparse(entry):
                decks.append(candidate)
    if not decks:
        raise ValueError
    return path, sorted(decks)


def media_path(target):
    return unquote(re.split("[?#]", target, 1)[0], errors="strict").replace("\\", "/")


def reserved_name(part):
    if hasattr(ntpath, "isreserved"):
        return ntpath.isreserved(part)
    return PureWindowsPath(part).is_reserved()


def relative_target(path, deck, root):
    """Walk each component from the approved root without following links."""
    parts = list(deck.parent.relative_to(root).parts)
    for part in path.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if not parts:
                return "outside", "…/" + PurePosixPath(path).name
            parts.pop()
        elif (":" in part or "\x00" in part or part.endswith((" ", "."))
              or reserved_name(part)):
            return "invalid", "路径格式异常"
        else:
            parts.append(part)
    if not parts:
        return "invalid", "未指定文件"
    label = "/".join(parts)
    candidate = root
    try:
        for part in parts:
            candidate /= part
            info = candidate.lstat()
            if reparse(info):
                return "outside", label
        return ("relative" if stat.S_ISREG(info.st_mode) and info.st_size else "missing"), label
    except (FileNotFoundError, NotADirectoryError):
        return "missing", label
    except (OSError, ValueError):
        return "invalid", label


def inspect_target(rel, slide, archive, deck, root):
    raw = rel.get("Target", "")
    path = media_path(raw)
    mode = rel.get("TargetMode", "Internal")
    if not path or "\0" in path or mode not in ("External", "Internal"):
        return "invalid", "无效的媒体引用"
    if re.match(r"(?i)^file://[^/]", path) or path.startswith("//"):
        return "remote", "网络共享位置"
    if re.match(r"(?i)^(?:file:|/?[a-z]:)", path):
        return "absolute", "…/" + PurePosixPath(path).name
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", path):
        return "remote", "外部服务"
    if mode == "External":
        if path.startswith("/"):
            return "absolute", "…/" + PurePosixPath(path).name
        return relative_target(path, deck, root)

    member = posixpath.normpath(posixpath.join(posixpath.dirname(slide), path)).lstrip("/")
    if member == ".." or member.startswith("../"):
        return "invalid", "包内路径越界"
    info = archive.NameToInfo.get(member)
    return ("embedded" if info and info.file_size and not info.is_dir() else "missing"), member


def xml(archive, name, budget):
    part = archive.getinfo(name)
    budget[0] -= part.file_size
    if part.file_size > 8 * 1024**2 or budget[0] < 0:
        raise ValueError
    content = archive.read(part)
    if b"<!DOCTYPE" in content.replace(b"\0", b""):
        raise ValueError
    return ET.fromstring(content)


def relationships(archive, part, budget):
    folder, leaf = posixpath.split(part)
    name = posixpath.join(folder, "_rels", leaf + ".rels")
    if name not in archive.NameToInfo:
        return {}
    refs = {}
    for entry in xml(archive, name, budget):
        if local_name(entry.tag) == "Relationship":
            rid = entry.attrib["Id"]
            if not rid or rid in refs:
                raise ValueError
            refs[rid] = entry.attrib
    return refs


def media_objects(slide):
    """Keep preview images and ordinary hyperlinks out of the media inventory."""
    stack = [(slide, None)]
    while stack:
        node, shape = stack.pop()
        tag = local_name(node.tag)
        if tag in SHAPES:
            shape = node
        if tag in TAGS and (tag != "media" or reference(node)):
            yield shape, TAGS[tag], reference(node)
        stack.extend((child, shape) for child in reversed(node))


def inspect_slide(archive, part, budget, deck, root):
    slide = xml(archive, part, budget)
    if local_name(slide.tag) != "sld":
        raise ValueError
    links = relationships(archive, part, budget)
    found = {}
    for obj, kind, rid in media_objects(slide):
        link = links.get(rid)
        if not link:
            status, label = "invalid", "找不到媒体关系"
        else:
            media_type = link.get("Type", "").rsplit("/", 1)[-1]
            if media_type not in ("video", "audio", "media"):
                status, label = "invalid", "媒体关系类型不符"
            else:
                if kind == "media" and media_type != "media":
                    kind = media_type
                status, label = inspect_target(link, part, archive, deck, root)
        # PowerPoint often points videoFile and p14:media at the same file.
        key = (obj, status, link.get("Target") if link else rid)
        if key in found and kind == "media":
            continue
        prop = next((x for x in obj.iter() if local_name(x.tag) == "cNvPr"), None) if obj is not None else None
        obj_name = prop.get("name") if prop is not None else None
        found[key] = {"object": obj_name or "未命名媒体", "kind": kind, "status": status, "target": label}
    return list(found.values())


def failure(deck, number=None):
    return dict(deck=deck, slide=number, object="—", kind="package", status="invalid",
                target="无法解析，请检查文件或导出新副本")


def inspect_deck(deck, root):
    label = deck.relative_to(root).as_posix()
    items = []
    try:
        with ZipFile(deck) as archive:
            if len(archive.infolist()) > 50000 or len(archive.NameToInfo) != len(archive.infolist()):
                raise ValueError
            budget = [64 * 1024**2]
            main = "ppt/presentation.xml"
            presentation = xml(archive, main, budget)
            order = presentation.find("{*}sldIdLst")
            if local_name(presentation.tag) != "presentation" or order is None:
                raise ValueError
            refs = relationships(archive, main, budget)
            for number, slide in enumerate(order.findall("{*}sldId"), 1):
                try:
                    rel = refs[reference(slide)]
                    if not rel["Type"].endswith("/slide") or rel.get("TargetMode") == "External":
                        raise ValueError
                    part = posixpath.normpath(posixpath.join("ppt", media_path(rel["Target"]))).lstrip("/")
                    rows = inspect_slide(archive, part, budget, deck, root)
                    items.extend(dict(deck=label, slide=number, **row) for row in rows)
                except BAD_PACKAGE:
                    items.append(failure(label, number))
    except BAD_PACKAGE:
        return [failure(label)]
    return items


def check(path):
    root, files = decks_in(local_path(path))
    items = [item for deck in files for item in inspect_deck(deck, root)]
    totals = Counter(item["status"] for item in items)
    return dict(decks=len(files), summary={s: totals[s] for s in LABELS}, items=items)


def render(report):
    cards = "".join(f"<li class='{s}'>{title}<b>{report['summary'][s]}</b></li>"
                    for s, title in LABELS.items())
    rows = []
    priority = {"missing": 0, "invalid": 0, "outside": 1, "absolute": 1, "remote": 1}
    for item in sorted(report["items"], key=lambda it: priority.get(it["status"], 2)):
        values = [item["deck"], item["slide"] or "—", item["object"], KINDS[item["kind"]],
                  LABELS[item["status"]], item["target"]]
        cells = "".join(f"<td>{escape(str(value))}</td>" for value in values)
        rows.append(f"<tr class='{item['status']}'>{cells}</tr>")
    if not rows:
        rows.append('<tr><td colspan="6">在所检查的幻灯片中未发现受支持的音视频引用。</td></tr>')
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>演示文稿音视频检查</title>
<style>
*{{box-sizing:border-box}}body{{margin:auto;max-width:1240px;padding:4vw;background:#f5f7fb;
color:#203044;font:15px/1.6 system-ui,sans-serif}}h1{{margin:0;font-size:1.8rem}}
p{{color:#485b72}}ul{{list-style:none;padding:0;display:grid;
grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:8px}}
li{{border-top:3px solid currentColor;padding:12px;background:white}}b{{display:block;font-size:1.6rem}}
.missing,.invalid{{color:#aa2c22}}.outside,.absolute,.remote{{color:#864608}}
.embedded,.relative{{color:#006354}}div{{overflow:auto}}
table{{width:100%;min-width:740px;border-collapse:collapse;background:white;text-align:left}}
th,td{{padding:12px;border-bottom:1px solid #e7ebf1;overflow-wrap:anywhere;max-width:18em}}
th{{background:#223d59;color:white}}td{{color:#27384b}}td:nth-child(5){{color:inherit;font-weight:bold}}
@media screen and (max-width:820px){{
table,tbody,tr{{display:block;min-width:0}}thead{{display:none}}table{{background:transparent}}
tr{{padding:9px 12px;margin-bottom:12px;background:white;border-left:4px solid;border-radius:6px}}
td{{display:grid;grid-template-columns:6em minmax(0,1fr);padding:5px 0;max-width:none;border:0}}
td[colspan]{{display:block}}td::before{{color:#51657a;font-weight:400}}
td:first-child:not([colspan])::before{{content:"文稿"}}td:nth-child(2)::before{{content:"页码"}}
td:nth-child(3)::before{{content:"对象"}}td:nth-child(4)::before{{content:"类型"}}
td:nth-child(5)::before{{content:"结果"}}td:nth-child(6)::before{{content:"文件或说明"}}
}}
@media print{{body{{padding:0}}div{{overflow:visible}}table{{min-width:0}}tr{{break-inside:avoid}}
th{{color:#111;background:white}}}}
</style></head><body>
<h1>演示文稿音视频检查</h1>
<p>已扫描 {report["decks"]} 份 PPTX。优先显示缺件和无法核对的项目。页码按文稿中的实际顺序计，包含隐藏页。</p>
<ul>{cards}</ul>
<div><table><thead><tr><th>文稿</th><th>页码</th><th>对象</th><th>类型</th><th>结果</th><th>文件或说明</th>
</tr></thead><tbody>{''.join(rows)}</tbody></table></div>
<p>先补齐缺件和空文件，再核对绝对路径、范围外链接和网络依赖。无法核对的文件或页面需人工检查。
本工具只检查引用和文件是否存在。请在演示电脑上实际试播。</p>
</body></html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, metavar="PATH")
    parser.add_argument("--html", type=Path, metavar="NEW.html", help="Create a new offline Chinese report")
    args = parser.parse_args()
    try:
        report = check(args.path)
        if args.html:
            output = local_path(args.html)
            if output.suffix.lower() != ".html":
                parser.error("Choose a new .html file.")
            with output.open("x", encoding="utf-8") as handle:
                handle.write(render(report))
    except FileExistsError:
        parser.error("Report already exists. Use a new filename.")
    except (OSError, ValueError):
        parser.error("Choose a readable local PPTX file or folder, and a writable local report location.")
    print(json.dumps(report, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
