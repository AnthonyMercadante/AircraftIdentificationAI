"""Read accession numbers from catalog cells and scan filenames.

A number has a year, a group and an item, such as ``1984.26.8``. A letter marks one photograph
in a set (``1984.26.8c``) and a second number marks one copy or view of it (``1984.26.8d.1``).
Numbers are compared as whole values, so ``1984.26.8`` never matches ``1984.26.81``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

MAX_RANGE = 200


class AccessionError(ValueError):
    """The text does not hold a number that can be read without guessing."""


@dataclass(frozen=True, order=True)
class Accession:
    year: int
    group: int
    item: int
    part: str = ""
    copy: int = 0

    def __str__(self) -> str:
        text = f"{self.year}.{self.group}.{self.item}{self.part}"
        return f"{text}.{self.copy}" if self.copy else text

    @property
    def base(self) -> Accession:
        return Accession(self.year, self.group, self.item)


@dataclass(frozen=True)
class ScanName:
    number: Accession
    side: str  # "front", "back" or "" when the filename does not say


_BASE = r"(?P<year>\d{4})[.\-_ ](?P<group>\d{1,5})[.\-_ ](?P<item>\d{1,5})"
_CELL = re.compile(rf"^{_BASE}(?P<rest>.*)$", re.IGNORECASE | re.DOTALL)
_PART = re.compile(r"^(?P<part>[a-z]{1,2})(?:\.(?P<first>\d{1,3})(?:-(?P<last>\d{1,3}))?)?$")
_SCAN = re.compile(
    rf"^{_BASE}"
    r"(?P<gap>[.\-_ ]?)(?P<part>[a-z]{1,2})?(?:\.(?P<copy>\d{1,3}))?"
    r"(?:[\-_ ](?P<side>front|back|f|b))?"
    r"(?:[\-_ ]\d+x\d+(?:@\d+dpi)?)?"
    r"(?: ?\(\d+\))?$",
    re.IGNORECASE,
)


def _letters_to_index(letters: str) -> int:
    index = 0
    for letter in letters:
        index = index * 26 + ord(letter) - ord("a") + 1
    return index


def _index_to_letters(index: int) -> str:
    letters = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(ord("a") + remainder) + letters
    return letters


def _expand(base: Accession, text: str) -> list[Accession]:
    single = _PART.match(text)
    if single:
        part = single["part"]
        if not single["first"]:
            return [Accession(base.year, base.group, base.item, part)]
        first = int(single["first"])
        last = int(single["last"] or first)
        if first < 1 or last < first:
            raise AccessionError(f"The range {text!r} runs backwards.")
        return [
            Accession(base.year, base.group, base.item, part, copy)
            for copy in range(first, last + 1)
        ]
    ends = re.fullmatch(r"([a-z]{1,2})-([a-z]{1,2})", text)
    if not ends:
        raise AccessionError(f"The part {text!r} is not a letter or a simple range.")
    start, stop = (_letters_to_index(end) for end in ends.groups())
    if stop < start:
        raise AccessionError(f"The range {text!r} runs backwards.")
    if stop - start >= MAX_RANGE:
        raise AccessionError(f"The range {text!r} is too long to be plausible.")
    return [
        Accession(base.year, base.group, base.item, _index_to_letters(index))
        for index in range(start, stop + 1)
    ]


def parse_cell(value: object) -> list[Accession]:
    """Expand one catalog cell, such as ``1984.26.8 a-c, f``, into every number it covers."""
    text = str(value).strip().lower().replace("\u2013", "-").replace("\u2014", "-")
    match = _CELL.match(text)
    if not match:
        raise AccessionError(f"{value!r} does not start with year.group.item.")
    base = Accession(int(match["year"]), int(match["group"]), int(match["item"]))
    rest = match["rest"]
    if rest[:1].isdigit():
        raise AccessionError(f"{value!r} has an item number that is too long.")
    rest = rest.strip().lstrip(".,-_ ")
    if not rest:
        return [base]
    numbers: list[Accession] = []
    for piece in rest.split(","):
        piece = re.sub(r"\s*-\s*", "-", piece.strip()).strip(".")
        if piece:
            numbers.extend(_expand(base, piece))
    if len(set(numbers)) != len(numbers):
        raise AccessionError(f"{value!r} lists the same part twice.")
    return numbers


def parse_scan_name(stem: str) -> ScanName:
    """Read a scan's number and side from its filename without the extension."""
    match = _SCAN.match(stem.strip())
    if not match:
        raise AccessionError(f"{stem!r} does not follow a known scan name.")
    part = (match["part"] or "").lower()
    side = (match["side"] or "").lower()
    if part in {"f", "b"} and match["gap"] and not side:
        raise AccessionError(f"{stem!r} is ambiguous: {part!r} could be a part or a side.")
    if match["copy"] and not part:
        raise AccessionError(f"{stem!r} has a copy number but no part letter.")
    number = Accession(
        int(match["year"]),
        int(match["group"]),
        int(match["item"]),
        part,
        int(match["copy"] or 0),
    )
    return ScanName(number, {"f": "front", "b": "back"}.get(side, side))
