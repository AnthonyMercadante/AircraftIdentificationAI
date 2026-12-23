"""Invented catalog cards with known answers, drawn the same way every time."""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from PIL import Image, ImageDraw, ImageFilter, ImageFont

PLACES = (
    "Pine Bay",
    "North Hall",
    "Harbour Field",
    "Study Room",
    "Lakeside Museum",
    "Hangar Store",
)
PEOPLE = ("R. Alder", "M. Oakes", "J. Birch", "T. Rowan", "E. Maple")
CAPTIONS = (
    "Visitors beside a float plane", "School group in the main gallery",
    "Volunteers polishing a propeller", "Mail plane model on a plinth",
    "Balloon basket on loan", "Engine stand after repainting", "Crowd at the summer fair",
)  # fmt: skip
MONTHS = ("January", "March", "May", "June", "August", "October", "November")


@dataclass
class Card:
    name: str
    style: str
    lines: list[str]
    truth: dict[str, str]
    seed: int = 0
    missing: list[str] = field(default_factory=list)


def make_cards(count: int, seed: int) -> list[Card]:
    rng = random.Random(seed)
    cards = []
    for index in range(count):
        style = ("labelled", "labels-varied", "typed-caption", "two-dates")[index % 4]
        truth = {
            "number": f"{rng.randint(1901, 1909)}.{rng.randint(1, 99)}.{rng.randint(1, 250)}",
            "date": f"{rng.randint(1, 28)} {rng.choice(MONTHS)} {rng.randint(1948, 1989)}",
            "place": rng.choice(PLACES),
            "credit": rng.choice(PEOPLE),
            "caption": rng.choice(CAPTIONS),
        }
        missing = rng.sample(list(truth), k=rng.choice((0, 1, 2)))
        for name in missing:
            truth[name] = ""
        lines = _lines(style, truth, rng)
        cards.append(
            Card(f"{seed}-{index:03}", style, lines, truth, rng.randint(0, 10**6), missing)
        )
    return cards


def _lines(style: str, truth: dict[str, str], rng: random.Random) -> list[str]:
    if style in {"labelled", "labels-varied"}:
        labels = {
            "number": "Accession No",
            "date": "Date",
            "place": "Place",
            "credit": "Photographer",
            "caption": "Caption",
        }
        if style == "labels-varied":
            labels = {
                "number": "Cat. No",
                "date": "Taken",
                "place": "Where",
                "credit": "Photo by",
                "caption": "Subject",
            }
        lines = [f"{labels[name]}: {value}" for name, value in truth.items() if value]
        rng.shuffle(lines)
        return lines or ["(blank card)"]
    lines = [truth["caption"] + "."] if truth["caption"] else []
    where = ", ".join(value for value in (truth["place"], truth["date"]) if value)
    if where:
        lines.append(where + ".")
    if truth["credit"]:
        lines.append(f"Photograph by {truth['credit']}")
    if style == "two-dates":
        lines.append(
            f"Reprinted {rng.randint(1, 28)} {rng.choice(MONTHS)} {rng.randint(1990, 1999)}"
        )
    if truth["number"]:
        lines.append(f"No. {truth['number']}")
    return lines or ["(blank card)"]


def draw_card(card: Card) -> Image.Image:
    """Typed text under a simple picture, then rotation, blur, fading and grain."""
    rng = random.Random(card.seed)
    paper = rng.randint(200, 232)
    image = Image.new("RGB", (1100, 900), (paper, paper - 8, paper - 28))
    draw = ImageDraw.Draw(image)
    draw.rectangle((60, 50, 1040, 480), fill=(176, 170, 152))
    draw.ellipse((260, 230, 800, 330), fill=(96, 90, 80))
    draw.polygon([(430, 280), (610, 280), (520, 430)], fill=(80, 75, 66))
    draw.polygon([(700, 262), (805, 160), (795, 280)], fill=(80, 75, 66))
    ink = rng.randint(30, 120)
    font = ImageFont.load_default(size=rng.randint(24, 34))
    for row, line in enumerate(card.lines):
        draw.text((80, 520 + row * 58), line, fill=(ink, ink - 5, ink - 10), font=font)
    image = image.rotate(rng.uniform(-3, 3), expand=True, fillcolor=(60, 60, 60))
    image = image.filter(ImageFilter.GaussianBlur(rng.uniform(0, 1.6)))
    grain = Image.effect_noise(image.size, rng.uniform(10, 45)).convert("RGB")
    return Image.blend(image, grain, 0.12)
