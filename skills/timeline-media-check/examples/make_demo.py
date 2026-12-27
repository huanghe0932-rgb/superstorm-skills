"""Create a fresh, synthetic delivery folder. The three files are empty."""
import argparse
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="New local directory to create")
    root = parser.parse_args().directory
    if str(root).replace("\\", "/").startswith("//"):
        parser.error("Choose a local path.")
    try:
        root.mkdir()
        for subdir, name in (("Card A", "C0001.MP4"), ("Card B", "C0001.MP4"),
                             ("Graphics", "Title.png")):
            (root / subdir).mkdir()
            (root / subdir / name).touch(exist_ok=False)
    except OSError:
        parser.error("Use a new, writable local directory. Existing files are never replaced.")


if __name__ == "__main__":
    main()
