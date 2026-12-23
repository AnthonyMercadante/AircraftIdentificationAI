"""Propose catalog fields from the text on a scan. A proposal must quote its evidence.

A provider can be OCR with rules, a local model or a saved transcript. Whatever it returns goes
through :func:`ground`, which rejects any value the visible text does not support.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import asdict, dataclass
from importlib.metadata import version
from pathlib import Path
from typing import Any, Protocol

FIELDS = ("number", "date", "place", "credit", "caption")
OBSERVED = "observed"
UNKNOWN = "unknown"


class EnrichmentError(RuntimeError):
    """A provider failed or returned something outside the schema."""


@dataclass(frozen=True)
class Proposal:
    field: str
    value: str
    evidence: str


@dataclass(frozen=True)
class Reading:
    lines: tuple[str, ...]
    proposals: tuple[Proposal, ...]


@dataclass(frozen=True)
class Suggestion:
    field: str
    status: str
    value: str
    evidence: str
    provider: str
    reason: str = ""

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


class Provider(Protocol):
    name: str
    version: str

    def read(self, image: Path, key: str) -> Reading: ...


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def _contains(haystack: list[str], needle: list[str]) -> bool:
    size = len(needle)
    return size > 0 and any(
        haystack[start : start + size] == needle for start in range(len(haystack) - size + 1)
    )


def ground(reading: Reading, provider: str) -> list[Suggestion]:
    """Return one suggestion per field. Unsupported or missing values become unknown."""
    visible = words(" ".join(reading.lines))
    by_field: dict[str, Proposal] = {}
    for proposal in reading.proposals:
        if proposal.field not in FIELDS:
            raise EnrichmentError(f"{provider} returned an unknown field: {proposal.field}.")
        if proposal.field in by_field:
            raise EnrichmentError(f"{provider} returned {proposal.field} twice.")
        by_field[proposal.field] = proposal

    suggestions = []
    for name in FIELDS:
        found = by_field.get(name)
        reason = ""
        if found is None or not found.value.strip():
            reason = "Not found on the scan."
        elif not _contains(visible, words(found.evidence)):
            reason = "The quoted evidence is not in the visible text."
        elif not _contains(words(found.evidence), words(found.value)):
            reason = "The value is not in the quoted evidence."
        if reason or found is None:
            suggestions.append(Suggestion(name, UNKNOWN, "", "", provider, reason))
        else:
            value, evidence = found.value.strip(), found.evidence.strip()
            suggestions.append(Suggestion(name, OBSERVED, value, evidence, provider))
    return suggestions


def suggest(provider: Provider, image: Path, key: str, attempts: int = 2) -> list[Suggestion]:
    for attempt in range(1, attempts + 1):
        try:
            return ground(provider.read(image, key), provider.name)
        except (EnrichmentError, OSError) as error:
            if attempt == attempts:
                raise EnrichmentError(f"{provider.name} failed on {key}: {error}") from error
    raise EnrichmentError("attempts must be at least 1.")


_LABELS = {
    "number": r"(?:accession|acc\.?|cat(?:alogue|alog)?\.?|item)\s*(?:no\.?|number|#)?",
    "date": r"date(?:d| taken)?",
    "place": r"(?:place|location|taken at)",
    "credit": r"(?:photo(?:graph)?(?:er)?(?: by)?|credit)",
    "caption": r"(?:caption|title|subject|description)",
}
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
_DATE = re.compile(
    rf"\b(?:\d{{1,2}} {_MONTH} \d{{4}}|{_MONTH} \d{{1,2}}, ?\d{{4}}|{_MONTH} \d{{4}}"
    r"|(?<![\d.])1[89]\d\d(?!\.\d))\b",
    re.IGNORECASE,
)
_NUMBER = re.compile(r"\b\d{4}\.\d{1,5}\.\d{1,5}[a-z]?\b")


def propose_from_lines(lines: list[str]) -> list[Proposal]:
    """Simple rules: read labelled fields first, then unlabelled numbers and dates."""
    proposals: dict[str, Proposal] = {}
    for line in lines:
        for name, label in _LABELS.items():
            match = re.match(rf"^\s*{label}\s*[:;]\s*(?P<value>\S.*)$", line, re.IGNORECASE)
            if match and name not in proposals:
                proposals[name] = Proposal(name, match["value"].strip(), line)
                break
    for name, pattern in (("number", _NUMBER), ("date", _DATE)):
        found = [(match[0], line) for line in lines for match in pattern.finditer(line)]
        # Two different dates or numbers need a person, so nothing is proposed.
        if name not in proposals and len({value for value, _ in found}) == 1:
            proposals[name] = Proposal(name, *found[0])
    return [proposals[name] for name in FIELDS if name in proposals]


class TranscriptProvider:
    """Reads saved text instead of the image, so tests and the demo need no model."""

    name = "transcript"
    version = "saved text"

    def __init__(self, path: Path) -> None:
        data: Any = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise EnrichmentError(f"{path.name} must map scan paths to lists of lines.")
        self._lines: dict[str, list[str]] = data

    def read(self, image: Path, key: str) -> Reading:
        lines = self._lines.get(key, [])
        return Reading(tuple(lines), tuple(propose_from_lines(lines)))


class CardTextProvider:
    """Runs RapidOCR on this computer and applies the same rules."""

    name = "card-text"

    def __init__(self) -> None:
        try:
            from rapidocr import RapidOCR
        except ImportError as error:
            raise EnrichmentError("Install the OCR extra: pip install '.[ocr]'") from error
        self.version = f"rapidocr {version('rapidocr')}"
        self._engine: Callable[[str], Any] = RapidOCR()

    def read(self, image: Path, key: str) -> Reading:
        lines = [str(text) for text in (self._engine(str(image)).txts or ())]
        return Reading(tuple(lines), tuple(propose_from_lines(lines)))
