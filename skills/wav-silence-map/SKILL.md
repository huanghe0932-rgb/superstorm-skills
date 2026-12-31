---
name: wav-silence-map
description: Find sustained quiet intervals in a local PCM WAV across all channels or one microphone. Export Audacity region labels and an offline listening guide for podcast edits, interviews and recording checks. WAV 长静音、单声道断音排查、停顿时间码、Audacity 区间标签。
---

# WAV Silence Map

Use [the scanner](scripts/map_silence.py) with Python 3.11+ and the standard library. Keep [the HTML renderer](scripts/gap_report.py) beside it. Run from this skill folder with a local file and fresh output paths.

```sh
python scripts/map_silence.py "interview.wav" --min-ms 1000 --threshold-dbfs -45 --labels pauses.txt --html review.html
```

- Use the default `--channel all` to find pauses shared by every channel. For a split recording, run again with `--channel 1` or `--channel 2` and new output names. Numbers follow the channel order in the file.
- A single-channel interval can include shared pauses. Before calling it one-sided, check the other track over the same frames. Subtracting the two filtered lists can miss short shared pauses. Do not cut the whole recording based on one channel.
- The default is at least 1,000 continuous milliseconds with every selected sample at or below −45 dBFS in absolute amplitude. One louder sample breaks a run. Opposite polarities cannot cancel. If steady room noise hides real pauses, try a higher threshold such as −38. If quiet words get flagged, lower it or increase the minimum duration.
- Return the settings, count, combined duration and useful time ranges. Keep leading, internal, trailing and whole-file cases distinct. Low levels alone cannot identify a failed microphone or prove the absence of speech. Review from one second before each interval through its end before recommending cuts. The tool never edits or uploads audio.

## Outputs and limits

JSON goes to standard output. Divide frame counts by `sample_rate` for seconds. Intervals include `start_frame` and exclude `end_frame`. Only qualifying runs count toward `quiet_frames`. Optional `--html` creates a bilingual timeline and printable checklist rounded to milliseconds. Optional `--labels` writes UTF-8 tab-separated start seconds, end seconds and name. Import the TXT as labels in Audacity alongside the unchanged WAV starting at zero. An empty label file and an empty `regions` list mean no qualifying interval.

Accepts little-endian RIFF WAV with one data chunk, 1–8 channels, 8/16/24/32-bit integer PCM, including full-width PCM extensible headers. For float, compressed or RF64 sources, ask for a separate integer PCM export that preserves channel order and timing. Use a threshold from −120 to below 0 dBFS and an integer minimum of 1–86,400,000 ms. The scan stops above 10,000 qualifying regions. Invalid input or an existing output returns exit code 2.

## Reproduce a channel difference

```sh
python examples/make_demo.py demo.wav
python scripts/map_silence.py demo.wav --labels both.txt --html review.html
python scripts/map_silence.py demo.wav --channel 1 --labels left.txt
```

The [synthetic stereo example](examples/make_demo.py) has three common quiet intervals at 0–1.2, 4.1–5.7 and 8.6–10 seconds. Channel 1 adds 2.2–3.6 seconds while channel 2 is active. Both passes skip the 400 ms gap at 6.2 seconds.
