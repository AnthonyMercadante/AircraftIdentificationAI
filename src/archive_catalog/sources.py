"""Load catalog rows from workbooks or CSV files and keep every original value."""

from __future__ import annotations

import csv
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from .accession import AccessionError, parse_cell


class SourceError(ValueError):
    """A metadata file cannot be read the way the configuration describes."""


@dataclass(frozen=True)
class SourceRow:
    source: str
    sheet: str
    row: int
    raw: dict[str, str]
    raw_number: str
    description: str
    restriction: str
    fields: dict[str, str] = field(default_factory=dict)
    numbers: tuple[str, ...] = ()
    problem: str = ""

    @property
    def reference(self) -> str:
        sheet = f"[{self.sheet}]" if self.sheet else ""
        return f"{self.source}{sheet} row {self.row}"


@dataclass(frozen=True)
class ColumnMap:
    number: str
    description: str
    restriction: str = ""
    sheets: tuple[str, ...] = ()
    fields: dict[str, str] = field(default_factory=dict)  # catalog field -> column name


def _text(value: Any) -> str:
    return "" if value is None else str(value)


def _tables(path: Path, wanted: tuple[str, ...]) -> Iterator[tuple[str, Iterable[Any]]]:
    if path.suffix.lower() == ".csv":
        with path.open(newline="", encoding="utf-8-sig") as handle:
            yield "", list(csv.reader(handle))
        return
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        missing = set(wanted) - set(workbook.sheetnames)
        if missing:
            raise SourceError(f"{path.name} has no sheet named {sorted(missing)[0]!r}.")
        for name in wanted or workbook.sheetnames:
            yield name, workbook[name].iter_rows(values_only=True)
    finally:
        workbook.close()


def load_rows(path: Path, columns: ColumnMap) -> list[SourceRow]:
    rows: list[SourceRow] = []
    for sheet, table in _tables(path, columns.sheets):
        header: list[str] = []
        for index, values in enumerate(table, start=1):
            if index == 1:
                header = [_text(value).strip() for value in values]
                needed = {columns.number, columns.description, columns.restriction}
                needed = (needed | set(columns.fields.values())) - {""}
                absent = needed - set(header)
                if absent:
                    where = f"{path.name} {sheet}".strip()
                    raise SourceError(f"{where} has no column named {sorted(absent)[0]!r}.")
                continue
            raw = {
                name or f"column {position}": _text(value)
                for position, (name, value) in enumerate(zip(header, values, strict=False), start=1)
                if value is not None
            }
            if not any(value.strip() for value in raw.values()):
                continue
            number = raw.get(columns.number, "")
            numbers: tuple[str, ...] = ()
            problem = ""
            try:
                numbers = tuple(str(item) for item in parse_cell(number))
            except AccessionError as error:
                problem = str(error)
            rows.append(
                SourceRow(
                    source=path.name,
                    sheet=sheet,
                    row=index,
                    raw=raw,
                    raw_number=number,
                    description=raw.get(columns.description, "").strip(),
                    restriction=raw.get(columns.restriction, "").strip(),
                    fields={
                        name: raw[column].strip()
                        for name, column in columns.fields.items()
                        if raw.get(column, "").strip()
                    },
                    numbers=numbers,
                    problem=problem,
                )
            )
    return rows
