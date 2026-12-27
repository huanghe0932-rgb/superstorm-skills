---
name: pptx-media-check
description: "Check a PPTX file or handoff folder for missing audio and video before presenting on another computer. Locate linked or embedded media by slide and object. Use for 演示前检查、PPT 换电脑视频丢失、课件音频断链排查."
---

# PowerPoint media check

Use the bundled Python 3.11+ script offline. Point it at the actual delivery folder if the presentations share a media directory. For a single file, its parent folder is the boundary. Keep original files untouched. Use a new report path and keep the output local because slide object names and filenames can identify client work.

From this skill directory, replace the example paths with the requested local paths.

```sh
python scripts/check_pptx.py "my presentation.pptx"
python scripts/check_pptx.py "event folder" --html review.html
```

The command prints JSON with `decks`, `summary` and `items`. Optional HTML is a printable Chinese report. Exit 0 means a report was generated, including any warnings. Exit 2 means invalid input, no suitable files or a report path error. Do not rely on an earlier report after a failed run.

Report the deck, slide number, object name and action for each exception. Count slides in presentation order, including hidden slides. An object can have multiple references. A damaged deck or slide can produce an error entry instead of a media count.

| Status | 建议处理 · What to do |
| --- | --- |
| `missing` | 补齐缺件。Locate missing or empty media, then relink or re-embed in a copy. |
| `invalid` | 人工复核。A reference, slide or deck could not be checked. Keep it on the review list. |
| `outside` | 确认交付范围。The path leaves the folder or crosses a link. Check whether the intended handoff includes that media. |
| `absolute` / `remote` | 换机前核实。Local absolute paths and network targets were left unverified. Confirm availability and permissions on the presentation computer. |
| `relative` / `embedded` | 在演示机试播。A nonempty file was found inside the delivery folder or PPTX archive. |

Scan scope is audio/video references on listed slides of local, unencrypted `.pptx` files. The checker skips Office lock files and linked folders during traversal. It does not play media, fetch URLs, follow shared paths, verify codecs, inspect slide masters, scan embedded documents or check ordinary hyperlinks. Do not guarantee playback. A zero count only describes supported references that were found.

For a reproducible structural test, create a new directory and output name.

```sh
python examples/make_demo.py demo
python scripts/check_pptx.py demo --html demo-report.html
```

The fixture uses placeholder bytes and minimal XML solely for testing. In slide order, the JSON shows `embedded`, `relative`, `missing`, `outside`, `absolute` and `remote`. The HTML puts missing and unverifiable items first. No playable presentation or real audio/video is included.
