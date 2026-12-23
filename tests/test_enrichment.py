from __future__ import annotations

from pathlib import Path

import pytest

from archive_catalog.enrichment import (
    EnrichmentError,
    Proposal,
    Reading,
    ground,
    propose_from_lines,
    suggest,
)
from archive_catalog.local_model import parse_answer, quote


def check(proposal: Proposal, *lines: str) -> tuple[str, str]:
    found = {item.field: item for item in ground(Reading(lines, (proposal,)), "test")}
    return found[proposal.field].status, found[proposal.field].reason


def test_supported_values_are_observed() -> None:
    proposal = Proposal("place", "Pine Bay", "Place: Pine Bay")
    assert check(proposal, "Place: Pine Bay") == ("observed", "")


def test_invented_evidence_is_rejected() -> None:
    status, reason = check(Proposal("place", "Pine Bay", "Place: Pine Bay"), "Date: 1958")
    assert status == "unknown"
    assert "not in the visible text" in reason


def test_a_value_must_be_in_its_own_quote() -> None:
    status, reason = check(Proposal("date", "1961", "Taken 1958"), "Taken 1958", "1961")
    assert status == "unknown"
    assert "not in the quoted evidence" in reason


def test_part_of_a_word_or_number_is_not_support() -> None:
    assert check(Proposal("number", "1901.5.8", "1901.5.81"), "1901.5.81")[0] == "unknown"


def test_every_field_is_reported() -> None:
    assert {item.status for item in ground(Reading((), ()), "test")} == {"unknown"}


@pytest.mark.parametrize(
    "proposals",
    [
        (Proposal("aircraft", "x", "x"),),
        (Proposal("date", "1958", "1958"), Proposal("date", "1961", "1961")),
    ],
)
def test_output_outside_the_schema_fails(proposals: tuple[Proposal, ...]) -> None:
    with pytest.raises(EnrichmentError):
        ground(Reading(("x 1958 1961",), proposals), "test")


def test_two_unlabelled_dates_are_left_for_a_person() -> None:
    assert propose_from_lines(["Hung 9 May 1971", "Repaired 2 June 1971"]) == []


def test_a_year_is_not_read_from_an_accession_number() -> None:
    assert [item.field for item in propose_from_lines(["No. 1903.62.227"])] == ["number"]
    assert [item.value for item in propose_from_lines(["Workshop, 1961."])] == ["1961"]


def test_model_answers_are_parsed_and_quoted() -> None:
    answer = parse_answer('```json\n{"date": "1958", "place": null, "aircraft": "x"}\n```')
    assert answer == {"date": "1958"}
    assert quote("Pine Bay", ("Date: 1958", "Place: Pine Bay")) == "Place: Pine Bay"
    assert quote("Pine", ("Pineapple",)) == ""
    with pytest.raises(EnrichmentError):
        parse_answer("I think it is a plane")


class Flaky:
    name = "flaky"
    version = "1"

    def __init__(self, failures: int) -> None:
        self.failures = failures
        self.calls = 0

    def read(self, image: Path, key: str) -> Reading:
        self.calls += 1
        if self.calls <= self.failures:
            raise EnrichmentError("busy")
        return Reading(("Date: 1958",), (Proposal("date", "1958", "Date: 1958"),))


def test_retries_are_limited() -> None:
    once, always = Flaky(1), Flaky(9)
    assert any(item.value == "1958" for item in suggest(once, Path("x"), "x"))
    with pytest.raises(EnrichmentError, match="flaky failed on x"):
        suggest(always, Path("x"), "x")
    assert always.calls == 2
