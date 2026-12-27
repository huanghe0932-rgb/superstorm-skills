---
name: shopify-translation-check
description: "Check one Shopify translation CSV export against one or more returned parts before reimport. Flag missing or blank translations, conflicts, edited originals and glossary differences. Use for Shopify 商品翻译回填核对、多语言回稿检查、选项名称和选项值查漏。"
---

# Shopify Translation Check

Compare a single original [Shopify translation export](https://help.shopify.com/en/manual/international/languages/csv-translations) with all returned CSV parts for the same assignment. Confirm which file is the original if unclear. A native product catalog CSV with handles and variant columns requires a different workflow.

## Run locally · 本地核对

Run from this skill directory with Python 3.11+ and the standard library. Use absolute paths for real files. Supply the original first, followed by one or more returned files. Both options are optional.

```sh
python scripts/check_translations.py examples/original.csv examples/return-a.csv examples/return-b.csv --glossary examples/terms.csv --html review.html
```

The synthetic example has seven original rows. Two pass. One each is missing, blank, conflicting, edited at source or inconsistent with the glossary. The French export includes a value but lacks an option name, producing one additional scope reminder.

示例中德语的 `Size` 回填为 `Maß`，与约定的 `Größe` 不符。瑞士市场的 `Grösse` 单独核对。法语原表只有选项值，需先确认导出范围，不能据此判定译员漏交名称。

## Input rules

- Read comma-separated UTF-8 with optional BOM and exact English headers in any order. The native layout is `Type,Identification,Field,Locale,Market,Status,Default content,Translated content`. Omit `Market` for an empty market. `Status` and other extra columns are ignored.
- Match `Type`, `Identification`, `Field`, `Locale` and `Market` exactly, including case, spaces and leading zeros. Blank market matches only blank market. Keep `PRODUCT_OPTION` names separate from `PRODUCT_OPTION_VALUE` values. Include all relevant parts for this export in one run. Unrelated parts may appear as unexpected entries.
- Use a merchant-approved glossary like [terms.csv](examples/terms.csv) with `Type,Locale,Market,Default content,Translated content`. Market is optional under the same rule. Match the whole original cell within its type, locale and market across IDs and fields. No partial matches or language fallback. Original and glossary keys must be unique within their files.

## Review

Exit 0 means the check ran, including when issues exist. Read JSON from stdout. `summary.ok` counts original keys without issues. `items` contains findings only. Multiple findings can refer to one key. Cite the file, one-based physical starting line (including the header) and return part number where relevant. Exit 2 means an input, argument or output error. Read stderr before retrying.

- Separate `missing` keys from `blank` translations, including whitespace. Review `unexpected` keys for edited IDs or another export. `conflict` means distinct nonblank translations for one key. `duplicate` marks repeated identical source and translation pairs.
- Verify `source_changed` against the export. Only nonblank returns with unmodified source text can yield `glossary_mismatch`. The check does not assess translation quality or freshness.
- Report `scope` separately for each locale and market without any populated `PRODUCT_OPTION` / `name` source. Its line 1 refers to the export header. This check cannot identify individual option names missing from the original.

Keep input and results local. The helper reads the CSVs without changing them and makes no network requests. `--html` creates a new Chinese report and refuses to overwrite files. JSON and HTML include source text and translations. Share the local path with the requester and leave any store import to a separate decision.
