from __future__ import annotations

import csv
from pathlib import Path

import pytest

from archive_catalog.accession import AccessionError, parse_cell, parse_scan_name
from archive_catalog.matching import match_scans, rows_without_scans
from archive_catalog.sources import ColumnMap, SourceError, SourceRow, load_rows

COLUMNS = ColumnMap(number="Number", description="Description", restriction="")


def rows(tmp_path: Path, *numbers: str) -> list[SourceRow]:
    path = tmp_path / "rows.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["Number", "Description"])
        writer.writerows((number, f"About {number}") for number in numbers)
    return load_rows(path, COLUMNS)


@pytest.mark.parametrize(
    ("cell", "expected"),
    [
        ("1901.5.1", ["1901.5.1"]),
        ("1901.5.2 a-c", ["1901.5.2a", "1901.5.2b", "1901.5.2c"]),
        ("1901.5.2 a-c, f", ["1901.5.2a", "1901.5.2b", "1901.5.2c", "1901.5.2f"]),
    ],
)
def test_ranges_become_single_numbers(cell: str, expected: list[str]) -> None:
    assert [str(number) for number in parse_cell(cell)] == expected


@pytest.mark.parametrize("cell", ["", "1901.5", "1901.5.2 c-a", "1901.5.2 a, a", "words"])
def test_unclear_numbers_are_refused(cell: str) -> None:
    with pytest.raises(AccessionError):
        parse_cell(cell)


def test_zero_padding_case_and_dashes_are_the_same_number() -> None:
    (cell,) = parse_cell("1984.026.008A")
    assert parse_scan_name("1984-26-8a-Front-1200x1800@300dpi").number == cell


def test_a_lone_f_is_not_guessed_to_be_a_side() -> None:
    with pytest.raises(AccessionError, match="ambiguous"):
        parse_scan_name("1903.2.7-f-600x400@100dpi")


def test_a_shorter_number_never_claims_a_longer_one(tmp_path: Path) -> None:
    catalog = rows(tmp_path, "1901.5.8", "1901.5.81")
    found = match_scans(
        ["1901.5.81-Front-6x4@100dpi.png", "1901.5.82-Front-6x4@100dpi.png"], catalog
    )
    assert [match.status for match in found] == ["matched", "unmatched"]
    assert [catalog[row].raw_number for row in found[0].rows] == ["1901.5.81"]
    assert found[1].rows == ()


def test_row_order_does_not_change_a_match(tmp_path: Path) -> None:
    scan = ["1901.5.8-Front-6x4@100dpi.png"]
    for order in (("1901.5.8", "1901.5.81"), ("1901.5.81", "1901.5.8")):
        catalog = rows(tmp_path, *order)
        (match,) = match_scans(scan, catalog)
        assert [catalog[row].raw_number for row in match.rows] == ["1901.5.8"]


def test_two_rows_with_one_number_are_a_conflict(tmp_path: Path) -> None:
    (match,) = match_scans(
        ["1902.1.4-Front-6x4@100dpi.png"], rows(tmp_path, "1902.1.4", "1902.1.4")
    )
    assert (match.status, len(match.rows)) == ("conflict", 2)


def test_set_and_part_are_leads_not_matches(tmp_path: Path) -> None:
    scans = ["1901.5.2a-Front-6x4@100dpi.png", "1903.2.1-Front-6x4@100dpi.png"]
    found = match_scans(scans, rows(tmp_path, "1901.5.2", "1903.2.1 a-b", "1903.2.11"))
    assert [match.status for match in found] == ["set_only", "set_only"]
    assert found[1].rows == (1,)


def test_rows_without_scans_are_listed(tmp_path: Path) -> None:
    catalog = rows(tmp_path, "1901.5.1", "1901.5.3")
    found = match_scans(["1901.5.1-Front-6x4@100dpi.png"], catalog)
    assert len(rows_without_scans(catalog, found)) == 1


def test_a_missing_column_is_an_error(tmp_path: Path) -> None:
    path = tmp_path / "rows.csv"
    path.write_text("Other,Description\n1901.5.1,Text\n", encoding="utf-8")
    with pytest.raises(SourceError):
        load_rows(path, COLUMNS)
