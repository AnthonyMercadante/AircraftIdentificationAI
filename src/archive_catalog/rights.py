"""Decide which records may have previews or leave the archive. The default is no."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from .accession import AccessionError, parse_cell

APPROVED = "approved"
RESTRICTED = "restricted"
UNKNOWN = "unknown"


class RightsError(ValueError):
    """The rights file cannot be trusted as written."""


@dataclass(frozen=True)
class Right:
    status: str
    credit: str = ""
    note: str = ""


def load_rights(path: Path) -> dict[str, Right]:
    rights: dict[str, Right] = {}
    with path.open(newline="", encoding="utf-8-sig") as handle:
        for line, row in enumerate(csv.DictReader(handle), start=2):
            status = (row.get("status") or "").strip().lower()
            credit = (row.get("credit") or "").strip()
            if status not in {APPROVED, RESTRICTED, UNKNOWN}:
                raise RightsError(f"{path.name} line {line}: unknown status {status!r}.")
            if status == APPROVED and not credit:
                raise RightsError(f"{path.name} line {line}: an approved record needs a credit.")
            try:
                numbers = parse_cell(row.get("number") or "")
            except AccessionError as error:
                raise RightsError(f"{path.name} line {line}: {error}") from error
            for number in map(str, numbers):
                if number in rights:
                    raise RightsError(f"{path.name} line {line}: {number} is listed twice.")
                rights[number] = Right(status, credit, (row.get("note") or "").strip())
    return rights


def decide(number: str, restrictions: list[str], rights: dict[str, Right]) -> Right:
    """A restriction in the museum's own catalog always wins over an approval."""
    if restrictions:
        return Right(RESTRICTED, note="; ".join(dict.fromkeys(restrictions)))
    return rights.get(number, Right(UNKNOWN))
