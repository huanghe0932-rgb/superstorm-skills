"""Preview client JPEG selections and copy only unambiguous RAWs into a new folder."""

import argparse
from collections import Counter, defaultdict
from contextlib import nullcontext
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import unicodedata

from pick_report import render


RAW = {".3fr", ".arw", ".cr2", ".cr3", ".crw", ".dng", ".erf", ".fff", ".iiq",
       ".mos", ".mrw", ".nef", ".nrw", ".orf", ".pef", ".raf", ".raw", ".rw2",
       ".rwl", ".sr2", ".srf", ".srw", ".x3f"}
JPEG = {".jpeg", ".jpg"}
REVIEW = ("missing", "ambiguous", "empty", "sidecar_conflict")
BLOCK = 1024 * 1024


def key(value):
    return unicodedata.normalize("NFC", value).casefold()


def linked(info):
    return (stat.S_ISLNK(info.st_mode) or
            bool(getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT))


def local(raw):
    if raw.replace("\\", "/").startswith("//") or "://" in raw:
        raise ValueError("Choose a local path.")
    path = Path(os.path.abspath(raw))
    if os.name == "nt" and (str(path).startswith("\\\\") or
                            any(":" in part for part in path.parts[1:])):
        raise ValueError("Choose a local file or folder.")
    for parent in reversed(path.parents):
        if linked(parent.lstat()):
            raise ValueError("A parent directory is a link or reparse point.")
    return path


def metadata(path):
    info = path.lstat()
    if linked(info):
        raise ValueError("Links and reparse points are not accepted.")
    return info


def walk(root, stats):
    pending = [root]
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                info = entry.stat(follow_symlinks=False)
                if linked(info):
                    stats["skipped_links"] += 1
                elif stat.S_ISDIR(info.st_mode):
                    pending.append(Path(entry.path))
                elif stat.S_ISREG(info.st_mode):
                    yield Path(entry.path).relative_to(root), info


def read_picks(path, folder, stats):
    if folder:
        names = sorted(p.as_posix() for p, _ in walk(path, stats)
                       if p.suffix.lower() in JPEG)
        for line, name in enumerate(names, 1):
            # Client review folders need not reproduce the original card layout.
            yield line, name, None, Path(name).stem, None
    else:
        with path.open(encoding="utf-8-sig") as stream:
            for line, raw in enumerate(stream, 1):
                name = raw.rstrip("\r\n")
                if not name.strip():
                    continue
                parts = name.replace("\\", "/").split("/")
                anchored = parts[0] == "."
                if anchored:
                    parts = parts[1:]
                if (not parts or any(p in ("", ".", "..") or p != p.strip() for p in parts)
                        or any(ord(c) < 32 or c in ':*?"<>|' for c in name)):
                    raise ValueError(f"Line {line}: use one filename or card-relative path.")
                last = Path(parts[-1])
                suffix = last.suffix.lower()
                stem = last.stem if suffix in JPEG or suffix in RAW else last.name
                if not stem or stem in (".", ".."):
                    raise ValueError(f"Line {line}: invalid photo name.")
                directory = "/".join(parts[:-1]) or ("." if anchored else None)
                yield line, name, directory, stem, suffix if suffix in RAW else None


def signature(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def build_plan(picks, root, folder, with_xmp):
    stats = dict(skipped_links=0)
    requests = list(read_picks(picks, folder, stats))
    if not requests:
        raise ValueError("No JPEG selections or nonblank pick lines found.")

    originals, sidecars = defaultdict(list), defaultdict(list)
    xmp_owners = Counter()
    info = {}
    for p, st in walk(root, stats):
        ext = p.suffix.lower()
        if ext in RAW:
            originals[key(p.stem)].append(p)
            if with_xmp:
                # A.CR3.xmp could belong to A.CR3 or A.CR3.NEF in the same folder.
                for base in (p.stem, p.name):
                    xmp_owners[p.parent, key(base)] += 1
        elif with_xmp and ext == ".xmp":
            sidecars[p.parent, key(p.stem)].append(p)
        else:
            continue
        info[p] = st

    rows, first, files = [], {}, {}
    for line, pick, directory, stem, extension in requests:
        group = originals.get(key(stem), ())
        matches = sorted((p for p in group
                          if (directory is None or key(p.parent.as_posix()) == key(directory))
                          and (extension is None or p.suffix.lower() == extension)),
                         key=lambda p: p.as_posix())
        xmp = []
        duplicate = None
        if not matches:
            state = "missing"
        elif len(matches) > 1:
            state = "ambiguous"
        else:
            raw = matches[0]
            if with_xmp:
                for base in (raw.stem, raw.name):
                    xmp.extend(sidecars.get((raw.parent, key(base)), ()))
                xmp.sort(key=lambda p: p.as_posix())
            if not info[raw].st_size:
                state = "empty"
            elif len(xmp) > 1 or any(not info[p].st_size or xmp_owners[p.parent, key(p.stem)] != 1
                                     for p in xmp):
                state = "sidecar_conflict"
            elif raw in first:
                state, duplicate = "duplicate", first[raw]
            else:
                state = "matched"
                first[raw] = line
                for p in [raw, *xmp]:
                    # Windows DirEntry.stat() can return zero device and file IDs.
                    selected = metadata(root / p)
                    if signature(selected)[2:] != signature(info[p])[2:]:
                        raise ValueError("Selection changed during the scan.")
                    files[p] = signature(selected)
        rows.append(dict(line=line, pick=pick, status=state, duplicate_of=duplicate,
                         candidates=[p.as_posix() for p in matches],
                         sidecars=[p.as_posix() for p in xmp]))

    counts = Counter(item["status"] for item in rows)
    stats.update(mode="preview", input_kind="folder" if folder else "list",
                 with_xmp=with_xmp, files=len(files), bytes=sum(s[2] for s in files.values()),
                 summary={s: counts[s] for s in ("matched", *REVIEW, "duplicate")}, items=rows)
    return stats, files


def new_path(raw, roots):
    path = local(raw)
    if any(path.is_relative_to(root) for root in roots):
        raise ValueError("Choose an output outside the input folders.")
    if os.path.lexists(path):
        raise ValueError("Output already exists. Choose a new name.")
    if not stat.S_ISDIR(metadata(path.parent).st_mode):
        raise ValueError("Create the parent directory first.")
    return path


def verify_source(path, expected):
    st = metadata(local(path.as_posix()))
    if not stat.S_ISREG(st.st_mode) or signature(st) != expected:
        raise ValueError("Source changed. Recheck the selection.")


def write_copy(source, target, expected):
    verify_source(source, expected)
    digest = hashlib.sha256()
    with source.open("rb") as src, target.open("xb") as dest:
        if signature(os.fstat(src.fileno())) != expected:
            raise ValueError("Source changed while opening.")
        while chunk := src.read(BLOCK):
            digest.update(chunk)
            dest.write(chunk)
    verify_source(source, expected)
    with target.open("rb") as verify:
        if target.stat().st_size != expected[2] or hashlib.file_digest(verify, "sha256").digest() != digest.digest():
            raise OSError("Copy verification failed.")


def copy_picks(root, dest, files):
    # Reserve a fresh directory. Keep a visible warning after interrupted writes.
    for p, expected in files.items():
        verify_source(root / p, expected)
    dest.mkdir(mode=0o700)
    marker = dest / "INCOMPLETE.txt"
    with marker.open("x", encoding="utf-8") as f:
        f.write("Copy interrupted or in progress. Do not deliver this folder.\n")
    for p, expected in files.items():
        target = dest / p
        target.parent.mkdir(parents=True, exist_ok=True)
        local(target.as_posix())
        write_copy(root / p, target, expected)
    marker.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("picks", help="UTF-8 list or folder of selected JPEGs")
    parser.add_argument("raw_root", help="Local directory of original photos")
    parser.add_argument("--with-xmp", action="store_true", help="Include neighboring XMP files when present")
    parser.add_argument("--html", metavar="NEW.html", help="New offline Chinese report")
    parser.add_argument("--copy-to", metavar="NEW_DIR", help="Copy only if all picks are resolved")
    args = parser.parse_args()
    copying = False
    try:
        root, picks = local(args.raw_root), local(args.picks)
        if not stat.S_ISDIR(metadata(root).st_mode):
            raise ValueError("Choose a folder of RAW originals.")
        mode = metadata(picks).st_mode
        folder = stat.S_ISDIR(mode)
        if not folder and not stat.S_ISREG(mode):
            raise ValueError("Choose a JPEG folder or a plain text list.")
        roots = (root, picks) if folder else (root,)
        dest = new_path(args.copy_to, roots) if args.copy_to is not None else None
        page = new_path(args.html, roots) if args.html is not None else None
        if page and (page.suffix.lower() != ".html" or page == dest):
            raise ValueError("Select a distinct .html report path.")
        report, files = build_plan(picks, root, folder, args.with_xmp)
        blocked = any(report["summary"][s] for s in REVIEW)
        with (page.open("x", encoding="utf-8") if page else nullcontext()) as out:
            if dest and not blocked:
                copying = True
                copy_picks(root, dest, files)
                copying = False
                report["mode"] = "copied"
            if out:
                out.write(render(report))
        print(json.dumps(report, ensure_ascii=True))
        if dest and blocked:
            print("No copies made. Resolve all flagged selections first.", file=sys.stderr)
            return 3
        return 0
    except (OSError, ValueError) as exc:
        if copying:
            print("Copy incomplete. Inspect the new folder before retrying.", file=sys.stderr)
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
