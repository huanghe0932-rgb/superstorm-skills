"""Locate sustained quiet PCM frames in a WAV without editing the recording."""

import argparse
import json
import os
import struct
import sys
from pathlib import Path

from gap_report import render_html

BLOCK = 32768
MAX_REGIONS = 10000
PCM_SUBTYPE = bytes.fromhex("01000000 0000 1000 8000 00aa00389b71")


def read_exact(stream, n):
    data = stream.read(n)
    if len(data) != n:
        raise ValueError("Truncated WAV. Check that the recording finished exporting.")
    return data


def pcm_header(stream):
    """Validate sample layout and data bounds before inspecting any audio."""
    riff, size, wave = struct.unpack("<4sI4s", read_exact(stream, 12))
    if riff != b"RIFF" or wave != b"WAVE":
        raise ValueError("Expected a little-endian RIFF WAVE file.")
    end = size + 8
    if end > os.fstat(stream.fileno()).st_size:
        raise ValueError("Truncated RIFF file.")
    fmt = data = None
    chunks = 0
    while stream.tell() < end:
        chunks += 1
        if chunks > 65536:
            raise ValueError("Too many WAV chunks.")
        if end - stream.tell() < 8:
            raise ValueError("Incomplete WAV chunk header.")
        tag, length = struct.unpack("<4sI", read_exact(stream, 8))
        offset = stream.tell()
        if offset + length > end:
            raise ValueError("WAV chunk exceeds the declared RIFF size.")
        if tag == b"fmt ":
            if fmt is not None or length < 16:
                raise ValueError("Expected a single PCM format header.")
            fmt = struct.unpack("<HHIIHH", read_exact(stream, 16))
            if fmt[0] == 0xFFFE:  # WAVE_FORMAT_EXTENSIBLE, common for 24-bit exports
                if length < 40:
                    raise ValueError("Incomplete extended WAV format.")
                extra, valid, _, subtype = struct.unpack("<HHI16s", read_exact(stream, 24))
                if not 22 <= extra <= length - 18 or valid != fmt[-1] or subtype != PCM_SUBTYPE:
                    raise ValueError("Expected full-width integer PCM in the extended header.")
                fmt = (1, *fmt[1:])
        elif tag == b"data":
            if data is not None:
                raise ValueError("Multiple audio chunks. Export a single PCM stream.")
            data = offset, length
        # RIFF chunks are aligned to two bytes. Some writers omit a final pad.
        stream.seek(offset + length + (length & 1))
    if fmt is None or data is None or not data[1]:
        raise ValueError("Missing WAV format or empty audio data.")
    encoding, channels, rate, byte_rate, align, bits = fmt
    if encoding != 1 or bits not in (8, 16, 24, 32):
        raise ValueError("Export as standard integer PCM WAV (8, 16, 24 or 32 bits).")
    if not 1 <= channels <= 8 or not 1 <= rate <= 768000:
        raise ValueError("Unsupported channel count or sample rate.")
    if align != channels * (bits // 8) or byte_rate != rate * align or data[1] % align:
        raise ValueError("Invalid PCM layout or incomplete sample frame.")
    stream.seek(data[0])
    return channels, rate, bits, align, data[1] // align


def quiet_flags(raw, bits, channels, channel, limit):
    # Shift 24-bit samples left by 8 to read signed values with struct's int32.
    if bits == 24:
        padded = bytearray(len(raw) // 3 * 4)
        for byte in range(3):
            padded[byte + 1::4] = raw[byte::3]
        raw = padded
        limit <<= 8
    center = 128 if bits == 8 else 0
    lo, hi = center - limit, center + limit
    code = {8: "B", 16: "h", 24: "i", 32: "i"}[bits]
    frames = struct.iter_unpack("<" + code * channels, raw)
    if channels == 1:
        return (lo <= sample <= hi for (sample,) in frames)
    if channel != "all":
        index = channel - 1
        return (lo <= row[index] <= hi for row in frames)
    if channels == 2:
        return (lo <= left <= hi and lo <= right <= hi for left, right in frames)
    return (min(row) >= lo and max(row) <= hi for row in frames)


def analyze(path, threshold_dbfs, min_ms, channel):
    regions = []
    with path.open("rb") as stream:
        channels, rate, bits, align, count = pcm_header(stream)
        if channel != "all" and not 1 <= channel <= channels:
            raise ValueError(f"Choose a channel from 1 to {channels}, or all.")
        limit = int((1 << (bits - 1)) * 10 ** (threshold_dbfs / 20))
        required = (rate * min_ms + 999) // 1000

        def record(start, end):
            if end - start < required:
                return
            if len(regions) >= MAX_REGIONS:
                raise ValueError("Over 10000 regions. Increase --min-ms or scan a shorter file.")
            if start == 0:
                kind = "whole" if end == count else "leading"
            else:
                kind = "trailing" if end == count else "internal"
            regions.append({"start_frame": start, "end_frame": end, "kind": kind})

        start = 0
        for offset in range(0, count, BLOCK):
            raw = read_exact(stream, min(count - offset, BLOCK) * align)
            flags = quiet_flags(raw, bits, channels, channel, limit)
            for index, quiet in enumerate(flags, offset):
                if not quiet:
                    if start != index:
                        record(start, index)
                    start = index + 1
        record(start, count)

    return {
        "sample_rate": rate, "channels": channels, "sample_width_bits": bits,
        "frames": count, "threshold_dbfs": threshold_dbfs, "min_ms": min_ms,
        "channel": channel, "quiet_frames": sum(r["end_frame"] - r["start_frame"] for r in regions),
        "regions": regions,
    }


def labels(report):
    rate = report["sample_rate"]
    for i, region in enumerate(report["regions"], 1):
        start, end = region["start_frame"] / rate, region["end_frame"] / rate
        yield f"{start:.9f}\t{end:.9f}\tQuiet {i:03d} ({region['kind']})\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("wav", type=Path, help="Integer PCM WAV to read")
    parser.add_argument("--threshold-dbfs", type=float, default=-45.0, help="Peak ceiling, default -45")
    parser.add_argument("--min-ms", type=int, default=1000, help="Minimum continuous quiet time, default 1000")
    parser.add_argument("--channel", default="all", help="One channel (1-based) or all (default)")
    parser.add_argument("--labels", type=Path, help="New Audacity label file (.txt)")
    parser.add_argument("--html", type=Path, help="New offline report (.html)")
    args = parser.parse_args()
    if not -120 <= args.threshold_dbfs < 0:
        parser.error("--threshold-dbfs must be at least -120 and below 0")
    if not 1 <= args.min_ms <= 86400000:
        parser.error("--min-ms must be between 1 and 86400000")
    if args.channel != "all" and args.channel not in tuple("12345678"):
        parser.error("--channel must be all or one channel number from 1 to 8")
    channel = args.channel if args.channel == "all" else int(args.channel)
    try:
        if not args.wav.is_file():
            raise ValueError("Input must be a local WAV file.")
        for dest, ext in ((args.labels, ".txt"), (args.html, ".html")):
            if dest is None:
                continue
            if dest.suffix.lower() != ext or ":" in dest.name or dest.is_reserved():
                raise ValueError(f"Choose a regular output filename ending in {ext}.")
            if not dest.parent.is_dir() or os.path.lexists(dest):
                raise ValueError(f"Use a new {ext} file in an existing folder.")
        report = analyze(args.wav, args.threshold_dbfs, args.min_ms, channel)
        page = render_html(report) if args.html else None
        if args.labels:
            with args.labels.open("x", encoding="utf-8", newline="\n") as out:
                out.writelines(labels(report))
        if args.html:
            with args.html.open("x", encoding="utf-8", newline="\n") as out:
                out.write(page)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    json.dump(report, sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    main()
