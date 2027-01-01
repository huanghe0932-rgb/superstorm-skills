"""Check ZIP member names for common Windows handoff problems without extracting files."""

import argparse
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import stat
import sys
import unicodedata
from zipfile import BadZipFile, ZipFile

from name_report import render


RESERVED = re.compile(r"(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])", re.I | re.ASCII)
INVALID = re.compile(r'[\x00-\x1f<>:"|?*]')
MAX_ENTRIES = 20000
MAX_BYTES = 4_000_000


def units(text):
    return len(text.encode("utf-16-le")) // 2


def device(part):
    return RESERVED.fullmatch(part.partition(".")[0].rstrip(" "))


def destination_units(value):
    if value is None:
        return 0
    path = value.replace("/", "\\")
    if path.endswith("\\"):
        path = path[:-1]
    if re.match(r"^[A-Za-z]:(\\|$)", path) and len(value) >= 3:
        parts = path[3:].split("\\") if len(path) > 2 else []
    elif path.startswith("\\\\") and path.count("\\") >= 3:
        parts = path[2:].split("\\")
    else:
        raise ValueError("Choose a full Windows drive or UNC folder for --destination.")
    for part in parts:
        if not part or INVALID.search(part) or device(part) or part.endswith((" ", ".")):
            raise ValueError("Use an ordinary Windows folder without empty or invalid segments.")
    return units(path) + 1


def entries(path, manifest):
    if not path.is_file():
        raise ValueError("Choose a readable file.")
    if manifest:
        with path.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("Manifest exceeds 4 MB.")
        names = json.loads(raw.decode("utf-8-sig"))
        if not isinstance(names, list) or not all(isinstance(s, str) for s in names):
            raise ValueError("Manifest must be a JSON array of path strings.")
        for name in names:
            yield name, name.endswith(("/", "\\")), False
    else:
        with ZipFile(path) as archive:
            for info in archive.infolist():
                # Preserve a backslash or NUL even when zipfile sanitizes filename.
                name = info.orig_filename
                mode = info.external_attr >> 16 if info.create_system == 3 else 0
                folder = name.endswith(("/", "\\")) or stat.S_ISDIR(mode)
                yield name, folder or bool(info.external_attr & 0x10), stat.S_ISLNK(mode)


@dataclass
class Node:
    children: dict = field(default_factory=dict)
    files: list = field(default_factory=list)
    folders: list = field(default_factory=list)
    spellings: set = field(default_factory=set)


def key(part):
    return unicodedata.normalize("NFC", part.rstrip(" .").casefold())


def analyze(source, manifest, prefix, limit):
    root = Node()
    nodes = []
    exact = {}
    members = []
    affected = set()
    findings = []
    chars = parts_seen = reported = 0

    def flag(code, ids, detail):
        nonlocal reported
        reported += sum(len(members[i - 1]["path"]) for i in ids)
        if reported > 4_000_000 or len(findings) >= 50000:
            raise ValueError("Too many findings for a single report.")
        affected.update(ids)
        findings.append({"code": code, "detail": detail,
                         "members": [members[i - 1] for i in ids]})

    for i, (raw, folder, link) in enumerate(entries(source, manifest), 1):
        chars += len(raw.encode("utf-8"))
        slash = raw.replace("\\", "/")
        path = slash.removesuffix("/")
        parts = path.split("/")
        parts_seen += len(parts)
        if i > MAX_ENTRIES or chars > MAX_BYTES or parts_seen > 150000:
            raise ValueError("Input exceeds the entry, name or segment budget.")
        members.append({"index": i, "path": raw})
        exact.setdefault(raw, []).append(i)
        if link:
            flag("symlink", [i], "ZIP entry marked as a Unix symbolic link. Review separately.")
        if "\\" in raw:
            flag("backslash", [i], "A backslash can be read as a separator or as a literal.")
        if any(INVALID.search(part) for part in parts):
            flag("invalid_char", [i], "A component contains a Windows-reserved character.")
        if any(part not in (".", "..") and part.endswith((" ", ".")) for part in parts):
            flag("trailing", [i], "A component ends in a space or period.")
        if any(device(part) for part in parts):
            flag("reserved", [i], "A component uses a Windows device name, even with an extension.")
        widest = max(map(units, parts))
        if widest > 255:
            flag("component_length", [i], f"Longest component measures {widest} UTF-16 units (over 255).")
        length = prefix + units(path)
        if length > limit:
            flag("path_length", [i], f"Path measures {length} UTF-16 units, {length - limit} over budget.")

        if ("\x00" in raw or re.match(r"^[a-zA-Z]:", path)
                or any(not part.rstrip(" .") for part in parts)):
            flag("unusual_path", [i], "Ambiguous or non-relative path omitted from normalized matching.")
            continue
        node = root
        for level, part in enumerate(parts, 1):
            canonical = key(part)
            if canonical not in node.children:
                node.children[canonical] = Node()
                nodes.append(node.children[canonical])
            node = node.children[canonical]
            if level == len(parts) and not folder:
                node.files.append(i)
            else:
                node.folders.append(i)
                node.spellings.add(part)

    for group in exact.values():
        if len(group) > 1:
            flag("duplicate", group, "Identical archive name at multiple entry numbers.")
    for node in nodes:
        if node.files and node.folders:
            flag("file_folder", node.files + node.folders, "A file occupies a required folder path.")
        if len(node.spellings) > 1:
            flag("folder_alias", node.folders, "Different directory spellings may merge into one folder.")
        if len({members[i - 1]["path"] for i in node.files}) > 1:
            flag("name_collision", node.files, "Distinct file names may resolve to the same target.")
    return {"source": "manifest" if manifest else "zip", "entries": len(members),
            "affected": len(affected), "prefix_units": prefix, "max_path": limit,
            "findings": findings}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("source", type=Path, help="ZIP file or JSON list with --manifest")
    parser.add_argument("--manifest", action="store_true", help="Read a UTF-8 JSON array instead of a ZIP")
    parser.add_argument("--destination", help="Planned absolute Windows folder, used only for length")
    parser.add_argument("--max-path", type=int, default=259, help="UTF-16 units excluding terminator (default 259)")
    parser.add_argument("--html", type=Path, help="Create a new local HTML report")
    args = parser.parse_args()
    try:
        if not 1 <= args.max_path <= 32766:
            raise ValueError("Choose a path budget between 1 and 32766.")
        dest = args.html
        if dest and (dest.suffix.lower() != ".html" or device(dest.name)
                     or ":" in dest.name or not dest.parent.is_dir()):
            raise ValueError("Choose a new .html file in an existing folder.")
        prefix = destination_units(args.destination)
        report = analyze(args.source, args.manifest, prefix, args.max_path)
        if dest:
            page = render(report)
            with dest.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(page)
    except FileExistsError:
        parser.error("Report already exists. Choose a new output file.")
    except (OSError, BadZipFile, UnicodeError, NotImplementedError, RecursionError, json.JSONDecodeError):
        parser.error("Cannot read input or create report. Check format, encoding and file access.")
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(report, ensure_ascii=True))
    return 1 if report["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
