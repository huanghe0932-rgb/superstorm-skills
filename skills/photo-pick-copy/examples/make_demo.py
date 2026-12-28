"""Create a fresh synthetic shoot. Files are text placeholders, not real photographs."""

import argparse
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    root = args.folder
    try:
        root.mkdir()
        for name in (
            "RAW/Card A/IMG_0001.CR3",
            "RAW/Card A/IMG_0001.xmp",
            "RAW/Card B/IMG_0001.CR3",
            "RAW/Card B/IMG_0001.CR3.xmp",
            "RAW/Card B/IMG_0012.CR3",
            "RAW/Card B/IMG_12.CR3",
            "RAW/傍晚/灯光 07.NEF",
            "RAW/傍晚/灯光 07.XMP",
            "Shortlist/IMG_0012.jpg",
            "Shortlist/精选/灯光 07.jpeg",
        ):
            path = root / name
            path.parent.mkdir(exist_ok=True, parents=True)
            with path.open("x", encoding="utf-8") as f:
                f.write(f"Synthetic file for selection tests only: {name}\n")
        for name, first, last in (
            ("picks.txt", "IMG_0001.jpg", "IMG_0099.jpg\n"),
            ("resolved.txt", "Card B/IMG_0001.jpg", ""),
        ):
            with (root / name).open("x", encoding="utf-8") as f:
                f.write(f"{first}\nIMG_0012.JPG\n灯光 07.jpeg\nimg_0012\n{last}")
    except OSError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
