"""Make ten seconds of synthetic stereo test noise with known quiet intervals."""

import argparse
import random
import struct
import wave
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New .wav path")
    target = parser.parse_args().output
    if target.suffix.lower() != ".wav" or ":" in target.name or target.is_reserved():
        parser.error("Choose a new .wav file.")
    rng = random.Random(42)
    rate = 16000
    # Stop time in tenths of a second, then peak amplitudes for left and right.
    spans = [
        (12, 0, 0), (22, 1800, 1800), (36, 0, 1800), (41, 1800, 1800),
        (57, 18, 18), (62, 1800, 1800), (66, 0, 0), (86, 1800, 1800), (100, 0, 0),
    ]
    try:
        with target.open("xb") as stream, wave.open(stream, "wb") as audio:
            audio.setparams((2, 2, rate, 0, "NONE", "not compressed"))
            start = 0
            for stop, left, right in spans:
                frames = bytearray()
                for i in range(start * rate // 10, stop * rate // 10):
                    # Fix both edges of every span so the label times are exact.
                    edge = i in (start * rate // 10, stop * rate // 10 - 1)
                    l = left if edge else rng.randint(-left, left)
                    r = right if edge else rng.randint(-right, right)
                    frames.extend(struct.pack("<hh", l, r))
                audio.writeframesraw(frames)
                start = stop
    except OSError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
