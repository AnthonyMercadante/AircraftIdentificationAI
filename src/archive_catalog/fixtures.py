"""Draw a small, invented archive so the whole workflow can run without museum material.

Every number, person, place and event is made up. The pictures are simple shapes with typed
captions, and the same inputs always give the same files.
"""

from __future__ import annotations

import csv
import json
import random
from pathlib import Path

from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFont

CREDIT = "Invented for the archive-catalog demo"
SHEETS = {
    "Box 1": [
        ("1901.5.1", "Visitors beside a float plane at the summer fair", "12 June 1958", "Pine Bay", ""),
        ("1901.5.2 a-c", "Restoring the wooden propeller, in three views", "1961", "Workshop 2", ""),
        ("1901.5.8", "School group in the main gallery", "March 1964", "Main gallery", ""),
        ("1901.5.81", "Glider display being hung from the ceiling", "9 May 1971", "North hall", ""),
        ("1901.5.9", "Opening day crowd at the front doors", "", "", "Personal information"),
        ("1902.1.4", "Mail plane model on a plinth", "1949", "Study room", ""),
        ("1902.1.4", "Mail plane model, seen from the side", "1950", "Study room", ""),
    ],
    "Box 2": [
        ("1903.2.1 a-b", "Volunteers cleaning a canopy", "4 October 1983", "Hangar store", ""),
        ("1903.2.3", "", "1984", "Hangar store", ""),
        ("1903.2.5", "Poster for the winter lecture series", "1986", "Foyer", "Copyright"),
        ("1903.2", "Label with a missing item number", "", "", ""),
        ("1903.2.7", "Balloon basket on loan", "1990", "North hall", ""),
    ],
}  # fmt: skip
SCANS: dict[str, list[str]] = {
    "box-1/1901.5.1-Front-600x400@100dpi.png": [
        "Acc. No: 1901.5.1", "Date: 12 June 1958", "Place: Pine Bay", "Photo: R. Alder",
        "Caption: Visitors beside a float plane",
    ],
    "box-1/1901.5.2a-Front-600x400@100dpi.png": ["1901.5.2a", "Propeller, before", "1961"],
    "box-1/1901.5.2b-Front-600x400@100dpi.png": ["1901.5.2b", "Propeller, sanded", "1961"],
    "box-1/1901.5.2b-Back-600x400@100dpi.png": ["Sanded by hand, then oiled"],
    "box-1/1901.5.8-Front-600x400@100dpi.png": [
        "Acc. No: 1901.5.8", "Date: March 1964", "Caption: School group, main gallery",
    ],
    "box-1/1901-5-81-Front-600x400@100dpi.png": [
        "Acc. No: 1901.5.81", "Hung 9 May 1971", "Repaired 2 June 1971",
    ],
    "box-1/1901.5.9-Front-600x400@100dpi.png": ["1901.5.9", "Opening day"],
    "box-1/1902.1.4-Front-600x400@100dpi.png": ["1902.1.4", "Mail plane model"],
    "box-1/1901.5.77-Front-600x400@100dpi.png": ["1901.5.77"],
    "box-1/copies/1901.5.1-Front-600x400@100dpi (1).png": [],
    "box-2/1903.2.1-Front-600x400@100dpi.png": ["1903.2.1", "Canopy"],
    "box-2/1903.2.1a-Front-600x400@100dpi.png": ["Date: 4 October 1983", "Place: Hangar store"],
    "box-2/1903.2.3-Front-600x400@100dpi.png": ["Caption: Engine stand, repainted", "1984"],
    "box-2/1903.2.5-Front-600x400@100dpi.png": ["Winter lectures"],
    "box-2/1903.2.7-f-600x400@100dpi.png": ["Balloon basket"],
    "box-2/loose photo.png": ["No number"],
}  # fmt: skip
RIGHTS = [
    ("1901.5.1", "approved"), ("1901.5.2 a-c", "approved"), ("1901.5.8", "approved"),
    ("1901.5.81", "approved"), ("1901.5.9", "approved"), ("1903.2.1 a-b", "approved"),
    ("1903.2.3", "approved"), ("1903.2.5", "restricted"),
]  # fmt: skip
CONFIG = """\
[archive]
scans = "scans"
output = "run"

[[metadata]]
file = "catalog.xlsx"
number = "Number"
description = "Description"
restriction = "Redacted"
fields = { date = "Date", place = "Location" }

[rights]
file = "rights.csv"

[previews]
max_size = 1200

[enrichment]
provider = "transcript"
transcripts = "transcripts.json"
"""


def _draw(name: str, lines: list[str]) -> Image.Image:
    rng = random.Random(name)
    tone = rng.randint(150, 185)
    image = Image.new("RGB", (1200, 800), (tone, tone - 12, tone - 34))
    draw = ImageDraw.Draw(image)
    ground = rng.randint(430, 480)
    draw.rectangle((40, 40, 1160, 560), fill=(214, 206, 186))
    draw.rectangle((40, ground, 1160, 560), fill=(140, 130, 108))
    left = rng.randint(180, 420)
    draw.ellipse((left, ground - 110, left + 520, ground - 30), fill=(92, 86, 74))
    draw.polygon(
        [(left + 180, ground - 74), (left + 330, ground - 74), (left + 250, ground + 34)],
        fill=(70, 66, 58),
    )
    draw.polygon(
        [(left + 440, ground - 80), (left + 520, ground - 180), (left + 515, ground - 68)],
        fill=(70, 66, 58),
    )
    font = ImageFont.load_default(size=30)
    for index, line in enumerate(lines[:5]):
        draw.text((60, 580 + index * 40), line, fill=(38, 34, 28), font=font)
    return image


def create_demo(folder: Path) -> Path:
    """Write the invented archive into an empty folder and return its configuration file."""
    if folder.exists() and any(folder.iterdir()):
        raise FileExistsError(f"{folder} is not empty.")
    original = "box-1/1901.5.1-Front-600x400@100dpi.png"
    for name in SCANS:
        path = folder / "scans" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        source = original if "copies/" in name else name
        _draw(source, SCANS[source]).save(path)
    (folder / "scans" / "box-2" / "1903.2.1b-Front-600x400@100dpi.png").write_bytes(b"damaged")

    workbook = Workbook()
    workbook.remove(workbook.worksheets[0])
    for title, rows in SHEETS.items():
        sheet = workbook.create_sheet(title)
        sheet.append(["Number", "Description ", "Date", "Location ", "Redacted"])
        for row in rows:
            sheet.append([value or None for value in row])
    workbook.save(folder / "catalog.xlsx")
    with (folder / "rights.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["number", "status", "credit"])
        writer.writerows((number, status, CREDIT) for number, status in RIGHTS)
    transcripts = json.dumps(SCANS, indent=2) + "\n"
    (folder / "transcripts.json").write_text(transcripts, encoding="utf-8")
    config = folder / "archive.toml"
    config.write_text(CONFIG, encoding="utf-8")
    return config
