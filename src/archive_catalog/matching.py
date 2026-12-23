"""Attach scans to catalog rows. Anything short of one exact match goes to a person."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath

from .accession import Accession, AccessionError, parse_scan_name
from .sources import SourceRow

MATCHED = "matched"
CONFLICT = "conflict"
SET_ONLY = "set_only"
UNMATCHED = "unmatched"
UNREADABLE = "unreadable"


@dataclass(frozen=True)
class Match:
    path: str
    number: str
    side: str
    status: str
    rows: tuple[int, ...]  # positions in the list of source rows
    note: str


def match_scans(paths: Sequence[str], rows: Sequence[SourceRow]) -> list[Match]:
    exact: dict[str, list[int]] = defaultdict(list)
    for position, row in enumerate(rows):
        for number in row.numbers:
            exact[number].append(position)

    matches = []
    for path in sorted(paths):
        try:
            scan = parse_scan_name(PurePosixPath(path).stem)
        except AccessionError as error:
            matches.append(Match(path, "", "", UNREADABLE, (), str(error)))
            continue
        matches.append(_match(path, scan.number, scan.side, exact))
    return matches


def _match(path: str, number: Accession, side: str, exact: dict[str, list[int]]) -> Match:
    found = exact.get(str(number), [])
    if len(found) == 1:
        return Match(path, str(number), side, MATCHED, tuple(found), "One row has this number.")
    if found:
        note = f"{len(found)} rows have this number."
        return Match(path, str(number), side, CONFLICT, tuple(found), note)
    # A row for the whole set, or for the photograph without its copy number, is only a lead.
    leads = [str(Accession(number.year, number.group, number.item, number.part))]
    leads.append(str(number.base))
    for lead in leads:
        if lead != str(number) and exact.get(lead):
            note = f"Only {lead} is in the catalog, not {number}."
            return Match(path, str(number), side, SET_ONLY, tuple(exact[lead]), note)
    parts = sorted({p for key, ps in exact.items() if _is_part(key, number) for p in ps})
    if parts:
        note = f"The catalog lists parts of {number}, not the number itself."
        return Match(path, str(number), side, SET_ONLY, tuple(parts), note)
    return Match(path, str(number), side, UNMATCHED, (), "No row has this number.")


def _is_part(key: str, number: Accession) -> bool:
    """True when ``key`` adds a letter or copy number to exactly this number."""
    rest = key.removeprefix(str(number))
    return rest != key and rest != "" and not rest[0].isdigit()


def rows_without_scans(rows: Sequence[SourceRow], matches: Sequence[Match]) -> list[int]:
    used = {position for match in matches for position in match.rows}
    return [position for position, row in enumerate(rows) if row.numbers and position not in used]
