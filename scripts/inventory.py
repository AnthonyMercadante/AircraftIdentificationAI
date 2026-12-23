"""List every tracked file with its kind, accession number and exact copies.

The input is the file list GitHub returns, so nobody has to download the archive:

    gh api "repos/OWNER/REPO/git/trees/main?recursive=1" > tree.json
    python scripts/inventory.py tree.json docs/manifest.csv
"""

from __future__ import annotations

import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

from archive_catalog.accession import AccessionError, parse_scan_name

SCAN = re.compile(r"(19|20)\d\d[.-]\d+[.-]\d")  # The museum's file naming, readable or not.
IMAGES = {".jpg", ".jpeg", ".png", ".tif", ".tiff"}


def kind(path: str) -> str:
    suffix = PurePosixPath(path).suffix.lower()
    if suffix in {".pt", ".pth"}:
        return "model weights"
    if path.startswith("runs/") or path == "test_results.json":
        return "training output"
    if suffix == ".xlsx":
        return "catalog workbook"
    if suffix == ".blend":
        return "3D model"
    if path.startswith("split_dataset/"):
        return "training split"
    if path.startswith("dataset/labels/") or "/labels/" in path or "annotations" in path:
        return "labels"
    if suffix in IMAGES:
        return "museum scan" if SCAN.match(PurePosixPath(path).name) else "other image"
    if path.startswith(".idea/"):
        return "editor settings"
    return "labels" if suffix == ".txt" and path != "requirements.txt" else "code and documents"


def number(path: str) -> str:
    try:
        return str(parse_scan_name(PurePosixPath(path).stem).number)
    except AccessionError:
        return ""


def main(source: str, target: str) -> None:
    tree = json.loads(Path(source).read_text(encoding="utf-8"))
    files = [item for item in tree["tree"] if item["type"] == "blob"]
    copies: dict[str, list[str]] = defaultdict(list)
    for item in files:
        if item["size"]:  # Empty label files are not copies of each other.
            copies[item["sha"]].append(item["path"])
    counts: Counter[str] = Counter()
    sizes: Counter[str] = Counter()
    with Path(target).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["path", "kind", "bytes", "git_blob", "accession", "identical_files"])
        for item in sorted(files, key=lambda entry: entry["path"]):
            path, name = item["path"], kind(item["path"])
            counts[name] += 1
            sizes[name] += item["size"]
            found = number(path) if PurePosixPath(path).suffix.lower() in IMAGES else ""
            same = len(copies.get(item["sha"], [path]))
            writer.writerow([path, name, item["size"], item["sha"], found, same])
    print("| Kind | Files | Size |\n| --- | ---: | ---: |")
    for name, count in counts.most_common():
        print(f"| {name} | {count:,} | {sizes[name] / 1e6:,.0f} MB |")
    groups = [paths for paths in copies.values() if len(paths) > 1]
    by_id = {item["sha"]: item["size"] for item in files}
    extra = sum((len(paths) - 1) * by_id[blob] for blob, paths in copies.items())
    more = sum(len(paths) - 1 for paths in groups)
    print(f"\n{len(groups)} groups of identical files, {more} extra copies, {extra / 1e9:.2f} GB.")


if __name__ == "__main__":
    main(*sys.argv[1:3])
