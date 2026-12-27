---
name: supplier-quote-diff
description: "Compare successive CSV supplier quotes or product price lists by SKU. Flag price changes, missing or new items, duplicate codes and incompatible terms. Use for 供应商报价单对比 or 采购调价核对, with optional offline HTML."
---

# Supplier Quote Diff

Identify the earlier and later quotes and the stable item ID and unit price headers. Confirm the order if unclear. For Excel workbooks, first export the relevant sheet as CSV with text IDs and numeric price values. Check that the export preserved leading zeros. The checker cannot recover lost digits or evaluate formulas.

Run `scripts/compare_quotes.py` relative to this skill directory with Python 3.11+. The first path is the old quote. Use absolute paths outside the sample. It prints JSON and optionally writes a new HTML file.

```sh
python scripts/compare_quotes.py examples/old.csv examples/new.csv --html review.html
python scripts/compare_quotes.py old.csv new.csv --sku 货号 --price 单价 --check 税率 --check 起订量
```

- Both files need the same selected headers, in any order. Defaults are `sku` and `price`. Headers ignore case and surrounding spaces. Item IDs preserve case and leading zeros after trimming. Use one quote per SKU. Keep repeated IDs for review, including tier pricing.
- Check that prices refer to the same currency, quantity, unit and tax basis. Common headers such as `currency`, `unit`, `pack_size`, `币种`, `单位` and `规格` are checked automatically. Inspect the returned `checks` list. Use repeated `--check COLUMN` for other terms. Blank or different values block comparison. If essential terms are absent, disclose the assumption or request comparable data. Never infer a conversion.
- Inputs default to comma-separated UTF-8 with optional BOM. Use `--delimiter semicolon` or `--delimiter tab` and `--encoding gb18030` as needed for both files. Accept nonnegative decimal prices with a dot, up to 16 integer and 8 fractional digits. Symbols, thousands separators and blank prices require review.

On exit 0, summarize changes and exceptions separately. Each distinct nonempty SKU counts once. Each blank SKU row is a separate exception. Use `old_lines` and `new_lines` for one-based starting lines in the original files. Report new price minus old price and percentage relative to the old price. A zero old price has no percentage. Missing items alone do not establish discontinuation. Exit 2 means the comparison failed, even if a previous report exists.

Keep supplier data local. The report includes SKUs and prices, so give the requester a local file link when possible. Do not upload it or update inventory as part of this check.
