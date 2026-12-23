"""Apply curator decisions as an added layer. Original values and history stay as they were."""

from __future__ import annotations

import json
from collections.abc import Iterable
from copy import deepcopy
from typing import Any

from .enrichment import FIELDS

ACTIONS = ("accept", "correct", "reject", "defer")
REVIEWABLE = {*FIELDS, "description"}


class ReviewError(ValueError):
    """A decision does not fit the catalog it is applied to."""


def parse_reviews(text: str) -> list[dict[str, str]]:
    reviews = []
    for line, content in enumerate(text.splitlines(), start=1):
        if not content.strip():
            continue
        try:
            review = json.loads(content)
        except json.JSONDecodeError as error:
            raise ReviewError(f"Line {line} is not valid JSON.") from error
        needed = {"number", "field", "action", "value", "reviewer", "at"}
        if not isinstance(review, dict) or set(review) != needed:
            raise ReviewError(f"Line {line} must have exactly: {', '.join(sorted(needed))}.")
        if not all(isinstance(value, str) for value in review.values()):
            raise ReviewError(f"Line {line} must contain text values only.")
        if review["action"] not in ACTIONS or review["field"] not in REVIEWABLE:
            raise ReviewError(f"Line {line} has an unknown action or field.")
        if not review["reviewer"].strip():
            raise ReviewError(f"Line {line} does not name a reviewer.")
        if review["action"] == "correct" and not review["value"].strip():
            raise ReviewError(f"Line {line} corrects a field to nothing.")
        reviews.append(review)
    return reviews


def _offered(record: dict[str, Any], field: str) -> set[str]:
    if field == "description":
        return {record["description"]} - {""}
    return {
        item["value"]
        for scan in record["scans"]
        for item in scan["suggestions"]
        if item["field"] == field and item["value"]
    }


def apply_reviews(catalog: dict[str, Any], reviews: Iterable[dict[str, str]]) -> dict[str, Any]:
    """Return a copy with a ``reviewed`` value per field and the full decision history."""
    result = deepcopy(catalog)
    records = {record["number"]: record for record in result["records"]}
    for record in records.values():
        record["reviewed"], record["history"] = {}, []
    for review in reviews:
        found = records.get(review["number"])
        if found is None:
            raise ReviewError(f"{review['number']} is not in this catalog.")
        field, action = review["field"], review["action"]
        if action == "accept" and review["value"] not in _offered(found, field):
            raise ReviewError(
                f"{review['number']} {field}: the accepted value is no longer offered."
            )
        if action in {"accept", "correct"}:
            found["reviewed"][field] = {"value": review["value"], "reviewer": review["reviewer"]}
        else:
            found["reviewed"].pop(field, None)
        found["history"].append(review)
    return result


def public_records(reviewed: dict[str, Any]) -> list[dict[str, Any]]:
    """Only approved records with a reviewed description may leave the archive."""
    return [
        {
            "number": record["number"],
            "description": record["reviewed"]["description"]["value"],
            "fields": {
                name: item["value"]
                for name, item in sorted(record["reviewed"].items())
                if name != "description"
            },
            "credit": record["rights"]["credit"],
            "previews": [scan["preview"] for scan in record["scans"] if scan["preview"]],
        }
        for record in reviewed["records"]
        if record["rights"]["status"] == "approved" and "description" in record["reviewed"]
    ]
