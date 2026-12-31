"""Check the silence mapper from a separate directory with synthetic PCM."""

import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import wave


SCRIPT = Path(__file__).resolve().parents[1] / "skills/wav-silence-map/scripts/map_silence.py"


class SilenceMapTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / "录音 01.wav"
        self.labels = self.root / "regions.txt"
        self.html = self.root / "review.html"

    def record(self, *runs, rate=8000, width=2):
        """Each run is a frame count followed by one signed sample per channel."""
        with wave.open(str(self.source), "wb") as stream:
            stream.setnchannels(len(runs[0]) - 1)
            stream.setsampwidth(width)
            stream.setframerate(rate)
            for count, *samples in runs:
                self.assertEqual(len(samples), stream.getnchannels())
                frame = b"".join(
                    bytes([n + 128]) if width == 1 else n.to_bytes(width, "little", signed=True)
                    for n in samples
                )
                stream.writeframesraw(frame * count)

    def invoke(self, *args, error=False):
        before = self.source.read_bytes()
        result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", SCRIPT, self.source.name, *args],
            cwd=self.root, capture_output=True, timeout=15,
        )
        self.assertEqual(self.source.read_bytes(), before)
        self.assertNotIn(b"Traceback", result.stderr)
        if error:
            self.assertNotEqual(result.returncode, 0)
            return
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def check_regions(self, report, expected):
        actual = [(r["start_frame"], r["end_frame"], r["kind"]) for r in report["regions"]]
        self.assertEqual(actual, expected)
        self.assertEqual(report["quiet_frames"], sum(end - start for start, end, _ in expected))

    def test_region_edges_and_audacity_labels(self):
        self.record((8000, 0), (4000, 900), (12000, 0), (4000, -900), (8000, 0))
        report = self.invoke("--labels", self.labels, "--html", self.html)
        self.check_regions(report, [(0, 8000, "leading"), (12000, 24000, "internal"),
                                    (28000, 36000, "trailing")])
        self.assertEqual((report["sample_rate"], report["frames"]), (8000, 36000))
        rows = self.labels.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(rows), 3)
        for row, times in zip(rows, [(0, 1), (1.5, 3), (3.5, 4.5)]):
            start, end, name = row.split("\t")
            self.assertEqual((float(start), float(end)), times)
            self.assertTrue(name.strip())
        html = self.html.read_text(encoding="utf-8")
        self.assertTrue(html.strip())
        self.assertNotIn(str(self.root), html)

    def test_signed_limits_and_unsigned_eight_bit_midpoint(self):
        for width in (1, 2, 3, 4):
            with self.subTest(width=width):
                scale = 1 << (width * 8 - 1)
                limit = scale // 10  # -20 dBFS
                self.record((8, -scale), (8, -limit - 1), (4, -limit),
                            (4, limit), (8, limit + 1), width=width)
                report = self.invoke("--threshold-dbfs", "-20", "--min-ms", "1")
                self.assertEqual(report["sample_width_bits"], width * 8)
                self.check_regions(report, [(16, 24, "internal")])

    def test_independent_channels_and_opposite_polarity(self):
        self.record((8000, 0, 900), (8000, 0, 0), (8000, -900, 0), (8000, 900, -900))
        report = self.invoke()
        self.assertEqual((report["channel"], report["channels"]), ("all", 2))
        self.check_regions(report, [(8000, 16000, "internal")])
        self.check_regions(self.invoke("--channel", "1"), [(0, 16000, "leading")])
        self.check_regions(self.invoke("--channel", "2"), [(8000, 24000, "internal")])

    def test_duration_rounds_up_and_a_single_peak_splits_runs(self):
        self.record((11, 0), (1, 900), (12, 0), rate=11025)
        self.check_regions(self.invoke("--min-ms", "1"), [(12, 24, "trailing")])

    def test_continuous_quiet_across_read_boundaries(self):
        self.record((160003, 0))
        self.check_regions(self.invoke(), [(0, 160003, "whole")])

    def test_extensible_pcm_with_padded_metadata(self):
        self.record((8000, 0, 0), (13, 0, -900000), width=3)
        wav = self.source.read_bytes()
        subtype = bytes.fromhex("01000000 0000 1000 8000 00aa00389b71")
        fmt = struct.pack("<IH", 40, 0xFFFE) + wav[22:36]
        fmt += struct.pack("<HHI", 22, 24, 3) + subtype
        junk = b"JUNK" + struct.pack("<I", 3) + b"abc\0"
        body = b"WAVEfmt " + fmt + junk + wav[36:]
        audio = b"RIFF" + struct.pack("<I", len(body)) + body
        self.source.write_bytes(audio)
        self.check_regions(self.invoke(), [(0, 8000, "leading")])
        self.source.write_bytes(audio.replace(subtype, b"\x03" + subtype[1:]))
        self.invoke(error=True)

    def test_demo_channel_comparison(self):
        demo = SCRIPT.parents[1] / "examples" / "make_demo.py"
        subprocess.run([sys.executable, "-B", demo, self.source], check=True, cwd=self.root)
        baseline = [(0, 19200, "leading"), (65600, 91200, "internal"), (137600, 160000, "trailing")]
        self.check_regions(self.invoke(), baseline)
        self.check_regions(self.invoke("--channel", "2"), baseline)
        self.check_regions(self.invoke("--channel", "1"),
                           baseline[:1] + [(35200, 57600, "internal")] + baseline[1:])

    def test_no_qualifying_run_has_empty_labels(self):
        self.record((7999, 0), (1, -1000), (7999, 0))
        self.check_regions(self.invoke("--labels", self.labels), [])
        self.assertEqual(self.labels.read_bytes(), b"")

    def test_invalid_options_leave_no_export(self):
        self.record((8000, 0))
        for option, value in [("--channel", "2"), ("--channel", "0"), ("--min-ms", "0"),
                              ("--threshold-dbfs", "nan"), ("--threshold-dbfs", "0"),
                              ("--threshold-dbfs", "-121")]:
            with self.subTest(option=option, value=value):
                self.invoke(option, value, "--html", self.html, error=True)
                self.assertFalse(self.html.exists())

    def test_damaged_audio_does_not_produce_partial_labels(self):
        self.record((16000, 0))
        for bad in (self.source.read_bytes()[:-2], b"Not a WAV file"):
            self.source.write_bytes(bad)
            self.invoke("--labels", self.labels, error=True)
            self.assertFalse(self.labels.exists())

    def test_existing_files_are_preserved(self):
        self.record((8000, 0))
        self.invoke("--labels", self.source, error=True)
        for option, path in [("--labels", self.labels), ("--html", self.html)]:
            path.write_bytes(b"keep")
            self.invoke(option, path, error=True)
            self.assertEqual(path.read_bytes(), b"keep")


if __name__ == "__main__":
    unittest.main()
