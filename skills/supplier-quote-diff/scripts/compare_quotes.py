"""Compare two supplier CSV price lists offline, matching on an exact text SKU."""

import argparse
import csv
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP, localcontext
import json
from pathlib import Path
import re
import sys


AUTO_CHECKS = (
    "currency", "currency_code", "unit", "uom", "pack", "pack_size", "pack size",
    "币种", "货币", "单位", "计价单位", "包装规格", "规格",
)
STATUSES = ("review", "increased", "decreased", "new_only", "old_only", "unchanged")
PRICE = re.compile(r"[0-9]{1,16}(?:\.[0-9]{1,8})?")


@dataclass
class Row:
    line: int
    price: Decimal | None
    checks: dict[str, str]


@dataclass
class Sheet:
    groups: dict[str, list[Row]]
    unkeyed: list[Row]
    checks: list[str]


def field_name(value):
    return value.strip().casefold()


def read_sheet(path, side, args):
    groups, unkeyed = {}, []
    with path.open("r", encoding=args.encoding, newline="") as stream:
        reader = csv.reader(stream, delimiter=args.delimiter, strict=True)
        header = [field_name(v) for v in next(reader, [])]
        if not header or "" in header or len(header) != len(set(header)):
            raise ValueError(f"{side} CSV requires unique, nonblank headers.")
        checks = list(dict.fromkeys([c for c in AUTO_CHECKS if c in header] + args.check))
        if not {args.sku, args.price, *checks}.issubset(header):
            raise ValueError(f"{side} CSV is missing a selected header. Check column names and delimiter.")
        if args.sku == args.price or {args.sku, args.price}.intersection(checks):
            raise ValueError("Use different columns for SKU, price and comparison checks.")
        while True:
            line = reader.line_num + 1
            record = next(reader, None)
            if record is None:
                break
            if not record:
                continue
            if len(record) != len(header):
                raise ValueError(f"{side} CSV line {line} has the wrong number of fields.")
            fields = dict(zip(header, (s.strip() for s in record)))
            if any("\0" in s for s in fields.values()):
                raise ValueError(f"{side} CSV line {line} contains a null character.")
            sku, raw = fields[args.sku], fields[args.price]
            price = Decimal(raw) if PRICE.fullmatch(raw) else None
            row = Row(line, price, {k: fields[k] for k in checks})
            if sku:
                groups.setdefault(sku, []).append(row)
            else:
                unkeyed.append(row)
    if not (groups or unkeyed):
        raise ValueError(f"{side} CSV contains no data rows.")
    return Sheet(groups, unkeyed, checks)


def only_price(rows):
    if len(rows) == 1 and rows[0].price is not None:
        return format(rows[0].price, "f")
    return None


def compare_item(sku, old, new, checks):
    reasons = [] if sku else ["missing_sku"]
    for side, rows in (("old", old), ("new", new)):
        if len(rows) > 1:
            reasons.append(f"duplicate_{side}")
        if any(row.price is None for row in rows):
            reasons.append(f"invalid_{side}_price")
    for name in checks:
        if any(not row.checks[name] for row in old + new):
            reasons.append(f"missing:{name}")
        elif len(old) == len(new) == 1 and old[0].checks[name] != new[0].checks[name]:
            reasons.append(f"changed:{name}")

    delta = percent = None
    if reasons:
        status = "review"
    elif not old:
        status = "new_only"
    elif not new:
        status = "old_only"
    else:
        before, after = old[0].price, new[0].price
        # 24 significant input digits, plus room for percentages on tiny bases.
        with localcontext() as ctx:
            ctx.prec = 60
            diff = after - before
            delta = format(diff, "f")
            if before:
                rate = (diff * 100 / before).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                percent = format(rate.copy_abs() if rate == 0 else rate, "f")
        status = "increased" if diff > 0 else "decreased" if diff < 0 else "unchanged"

    return dict(sku=sku, status=status, old_lines=[r.line for r in old],
                new_lines=[r.line for r in new], old_price=only_price(old),
                new_price=only_price(new), delta=delta, percent=percent, reasons=reasons)


def compare(args):
    old = read_sheet(args.old, "Old", args)
    new = read_sheet(args.new, "New", args)
    if set(old.checks) != set(new.checks):
        raise ValueError("Check headers differ. Align currency, unit and pack columns in both exports.")
    buckets = {key: [] for key in STATUSES}
    for sku in sorted(old.groups.keys() | new.groups.keys()):
        item = compare_item(sku, old.groups.get(sku, []), new.groups.get(sku, []), old.checks)
        buckets[item["status"]].append(item)
    # Missing IDs cannot be matched even when they occur in both files.
    for row in old.unkeyed:
        buckets["review"].append(compare_item("", [row], [], old.checks))
    for row in new.unkeyed:
        buckets["review"].append(compare_item("", [], [row], old.checks))
    return dict(checks=old.checks, summary={k: len(v) for k, v in buckets.items()},
                items=[item for bucket in buckets.values() for item in bucket])


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("old", type=Path, help="Earlier quote")
    parser.add_argument("new", type=Path, help="Later quote")
    parser.add_argument("--sku", type=field_name, default="sku", help="Item ID header (sku)")
    parser.add_argument("--price", type=field_name, default="price", help="Unit price header (price)")
    parser.add_argument("--check", type=field_name, action="append", default=[],
                        help="Extra column that must match, e.g. tax_basis (repeatable)")
    parser.add_argument("--delimiter", choices=("comma", "semicolon", "tab"), default="comma")
    parser.add_argument("--encoding", choices=("utf-8-sig", "gb18030"), default="utf-8-sig")
    parser.add_argument("--html", type=Path, help="Also create a new local .html report")
    args = parser.parse_args()
    args.delimiter = {"comma": ",", "semicolon": ";", "tab": "\t"}[args.delimiter]
    try:
        report = compare(args)
        if args.html:
            if args.html.suffix.lower() != ".html":
                raise ValueError("Choose an output name ending in .html.")
            from quote_html import render
            page = render(report)
            with args.html.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(page)
    except FileExistsError:
        parser.error("Output already exists. Choose a new .html filename.")
    except (OSError, UnicodeError, csv.Error):
        parser.error("Check file access, CSV quoting and encoding. No valid report was produced.")
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(report, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
