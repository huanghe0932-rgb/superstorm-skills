"""Build printable HTML labels or a numbered calibration sheet, offline."""
import argparse
import csv
import json
import math
import re
from html import escape
from pathlib import Path


class Invalid(Exception):
    """A diagnostic that never includes raw cell values."""


def unique_object(pairs):
    if len(pairs) != len(dict(pairs)):
        raise Invalid("Duplicate key in layout JSON.")
    return dict(pairs)


def load_layout(path):
    if not path.is_file() or path.stat().st_size > 65536:
        raise Invalid("Expected a layout file of at most 64 KiB.")
    data = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_object)
    required = {"paper_mm", "grid", "origin_mm", "label_mm", "pitch_mm", "lines"}
    if not isinstance(data, dict) or not required <= data.keys() <= required | {"skip", "copies"}:
        raise Invalid("Missing or unknown layout key. Compare with examples/a4.json.")
    for name in required - {"lines"}:
        pair = data[name]
        if not isinstance(pair, list) or len(pair) != 2:
            raise Invalid(f"{name} must be a pair in horizontal, vertical order.")
        for value in pair:
            if name == "grid":
                if type(value) is not int or not 1 <= value <= 100:
                    raise Invalid("Grid counts must be integers from 1 to 100.")
            elif (type(value) not in (int, float) or not 0 <= value <= 1500
                  or round(value, 3) != value):
                raise Invalid(f"Invalid {name}. Use millimetres with up to three decimals.")

    for i, axis in enumerate(("horizontal", "vertical")):
        start, step, size, count, paper = (
            data[k][i] for k in ("origin_mm", "pitch_mm", "label_mm", "grid", "paper_mm")
        )
        if size < 10 or step < size:
            raise Invalid(f"Check {axis} pitch and size. Each label side must be at least 10 mm.")
        if start + step * (count - 1) + size > paper + 1e-7:
            raise Invalid(f"Labels exceed the {axis} paper boundary.")
    capacity = math.prod(data["grid"])
    if capacity > 500:
        raise Invalid("At most 500 positions per sheet.")
    skip = data.setdefault("skip", [])
    if (not isinstance(skip, list) or len(skip) >= capacity
            or any(type(s) is not int or s < 1 or s > capacity for s in skip)
            or len(set(skip)) != len(skip)):
        raise Invalid("Use distinct one-based skip positions and leave at least one slot.")
    lines = data["lines"]
    if not isinstance(lines, list) or not 1 <= len(lines) <= 3:
        raise Invalid("Choose one to three CSV columns in lines.")
    names = lines + ([data["copies"]] if "copies" in data else [])
    if any(not isinstance(n, str) or not n.strip() or n != n.strip() for n in names):
        raise Invalid("Provide non-empty column names without surrounding spaces.")
    if len(set(lines)) != len(lines):
        raise Invalid("Duplicate display column.")
    return data


def read_labels(path, layout):
    """Expand only selected fields. Unselected values stay out of the document."""
    labels = []
    zero_rows = 0
    if not path.is_file() or path.stat().st_size > 8 * 1024**2:
        raise Invalid("Expected a CSV file of at most 8 MiB.")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(stream, strict=True)
        headers = [s.strip() for s in next(rows, [])]
        if not headers or not all(headers) or len(set(headers)) != len(headers):
            raise Invalid("CSV needs unique, non-empty headers.")
        copies = layout.get("copies")
        if not set(layout["lines"]).issubset(headers) or (copies and copies not in headers):
            raise Invalid("A selected column is absent from the CSV header.")
        for row in rows:
            if not row:
                continue
            at = f"CSV line {rows.line_num}"
            if len(row) != len(headers):
                raise Invalid(f"{at} has the wrong number of columns.")
            record = dict(zip(headers, row))
            raw = record[copies].strip() if copies else "1"
            if not re.fullmatch(r"[0-9]{1,9}", raw):
                raise Invalid(f"{at} needs a non-negative whole copy count.")
            count = int(raw)
            if not count:
                zero_rows += 1
                continue
            if count + len(labels) > 5000:
                raise Invalid(f"{at} would exceed 5,000 labels. Split the job.")
            values = [record[name].strip() for name in layout["lines"]]
            if not any(values):
                raise Invalid(f"{at} has no printable fields.")
            if any(len(v) > 200 or re.search(r"[\x00-\x1f\x7f]", v) for v in values):
                raise Invalid(f"{at} needs single-line text of up to 200 characters per field.")
            labels.extend([(rows.line_num, values)] * count)
    if not labels:
        raise Invalid("No labels to print. Review the CSV and copy counts.")
    return labels, zero_rows


def mm(value):
    return f"{value:.3f}".rstrip("0").rstrip(".") + "mm"


def build(layout, labels, proof):
    cols, rows = layout["grid"]
    capacity = cols * rows
    skip = set(layout["skip"])
    pages = 1 if proof else math.ceil((len(labels) + len(skip)) / capacity)
    if pages > 250:
        raise Invalid("More than 250 sheets. Split the job.")
    width, height = map(mm, layout["paper_mm"])
    lw, lh = map(mm, layout["label_mm"])
    x0, y0 = layout["origin_mm"]
    dx, dy = layout["pitch_mm"]
    template = Path(__file__).with_name("sheet.html.template").read_text(encoding="utf-8")
    mode = "校准样张 · Alignment proof" if proof else "标签预览 · Label sheets"
    parts = []
    remaining = iter(labels)
    for page in range(1, pages + 1):
        parts.append(f'<section><h2>第 {page} 页 / {pages}</h2><div class="sheet">')
        for slot in range(1, capacity + 1):
            row, col = divmod(slot - 1, cols)
            style = f"left:{mm(x0 + col * dx)};top:{mm(y0 + row * dy)}"
            used = page == 1 and slot in skip
            if proof:
                kind = "proof used" if used else "proof"
                parts.append(f'<div class="cell {kind}" style="{style}">{slot}</div>')
            elif used:
                parts.append(f'<div class="cell used" style="{style}"><span>跳过 {slot}</span></div>')
            else:
                label = next(remaining, None)
                if label is None:
                    continue
                line_no, fields = label
                text = "".join(f'<div dir="auto">{escape(s)}</div>' for s in fields if s)
                parts.append(
                    f'<div class="cell label" data-page="{page}" data-slot="{slot}" '
                    f'data-row="{line_no}" style="{style}"><div class="text">{text}</div></div>'
                )
        parts.append("</div></section>")
    # Substitute once, even when CSV data happens to look like a template token.
    summary = f"{pages} 页 · {cols} × {rows} 格 · {width} × {height}"
    note = "仅印编号与边框，斜线格为已用位置" if proof else f"{len(labels)} 枚标签 · 首张跳过 {len(skip)} 格"
    tokens = dict(width=width, height=height, lw=lw, lh=lh, title=mode, summary=summary,
                  note=note, sheets="\n".join(parts))
    return re.sub(r"\{\{(\w+)\}\}", lambda m: tokens[m[1]], template), pages


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("layout", type=Path)
    parser.add_argument("output", type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--proof", action="store_true", help="Print one numbered alignment grid")
    group.add_argument("--csv", type=Path, help="Read label data from this UTF-8 CSV file")
    args = parser.parse_args()
    try:
        if args.output.suffix.lower() != ".html":
            raise Invalid("Choose a new .html output.")
        layout = load_layout(args.layout)
        labels, zeros = ([], 0) if args.proof else read_labels(args.csv, layout)
        document, pages = build(layout, labels, args.proof)
        with args.output.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(document)
    except Invalid as exc:
        parser.error(str(exc))
    except FileExistsError:
        parser.error("Output already exists. Choose another filename.")
    except (ValueError, csv.Error, RecursionError):
        parser.error("Check JSON syntax, CSV quoting and UTF-8 encoding.")
    except OSError:
        parser.error("File operation failed. Check paths, access and disk space.")
    print(json.dumps(dict(pages=pages, labels=len(labels), zero_rows=zeros,
                          proof=args.proof, skipped_first_sheet=layout["skip"])))


if __name__ == "__main__":
    main()
