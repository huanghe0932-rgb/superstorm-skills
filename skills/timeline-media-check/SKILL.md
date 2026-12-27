---
name: timeline-media-check
description: "Check Final Cut Pro 7 XML (xmeml) exported from Premiere Pro against a local delivery folder for missing media, duplicate camera filenames and relink candidates. 适用于剪辑工程交接、素材离线排查、同名卡冲突、导出中文离线报告。"
---

# Timeline Media Check

## Check a handoff

1. Obtain a Final Cut Pro 7 XML export and a single local media folder. If given a Premiere project, ask for a Final Cut Pro XML export. Use a dedicated delivery folder on a local disk. Do not mount shares, download media or follow paths from the XML.
2. Use Python 3.11+ with the standard library. Run from this skill directory with explicit paths to the user's files. Omit `--html` for JSON only. Choose a fresh local report path outside the media folder in an existing directory.

   ```sh
   python scripts/check_timeline.py "timeline.xml" "media" --html "handoff.html"
   ```

3. Read `summary` and `items` from stdout. Exit 0 means the scan completed, including any warnings. Exit 2 indicates an input, read or report error. Report counts per clip occurrence, including repeated audio/video uses. Give sequence, track, frame range, source and candidate paths for each issue. Disclose `skipped_links`. Keep the JSON and Chinese HTML private because source paths can reveal local information.
4. Prioritize missing and ambiguous clips. Request the missing camera card or recording, or compare with the editor's reference export before relinking. Never relink or change media or project files.

## Interpret results

- `missing` means no matching filename in the scanned folder. Renamed or transcoded footage can appear missing.
- `ambiguous` means multiple matching files or multiple original paths for a single delivered name. Pair each visible candidate with its `matching_parent_levels` count of consecutive matching parent folders, starting nearest the file. At most 20 candidates are shown per clip. Read `candidate_count` for the total.
- `unresolved` means no usable unique file reference. Inspect `reason` and check the editor's project.
- `candidate` means one matching name after Unicode normalization and case folding. `path_match` additionally requires matching path text, absolute or relative with a directory component. Neither verifies the footage. No decoding, content, timecode, duration or proxy validation is performed.

Only `sequence/media/{video,audio}/track/clipitem` in xmeml up to 64 MiB is supported. Plain `<!DOCTYPE xmeml>` is allowed. Modern FCPXML, EDL, project files and custom DTDs are unsupported. Nested sequences are scanned in their own frame coordinates. `start_frame` and `end_frame` are original sequence boundaries. Treat negative transition values and nulls as unknown. The scan skips symlinks and Windows reparse points.

## Try a synthetic example

```sh
python examples/make_demo.py demo-media
python scripts/check_timeline.py examples/timeline.xml demo-media --html report.html
```

Use fresh paths for each run. Three empty placeholders produce two ambiguous camera clips, one title candidate and one missing interview recording.
