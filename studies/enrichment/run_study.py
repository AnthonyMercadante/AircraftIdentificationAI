"""Compare ways of proposing catalog fields on invented cards with known answers.

Everything runs on this computer. The vision model needs its own environment, so the study runs
in steps: draw the cards, run each reader, then score.
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parents[2] / "src"))

from cards import draw_card, make_cards

from archive_catalog.enrichment import (
    FIELDS,
    CardTextProvider,
    EnrichmentError,
    Proposal,
    Reading,
    ground,
)
from archive_catalog.enrichment import words as split_words
from archive_catalog.local_model import LocalModel, parse_answer, quote

SPLITS = {"dev": (12, 11), "holdout": (80, 2026), "holdout-2": (80, 4052)}
MODEL = "Qwen/Qwen3-VL-2B-Instruct"
REVISION = "89644892e4d85e24eaac8bacfd4f463576704203"


def words(text: str) -> str:
    return " ".join(split_words(text))


def draw(folder: Path) -> None:
    for split, (count, seed) in SPLITS.items():
        for card in make_cards(count, seed):
            path = folder / split / f"{card.name}.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            draw_card(card).save(path)


def read_ocr(folder: Path, split: str) -> dict[str, Any]:
    provider = CardTextProvider()
    output: dict[str, Any] = {}
    for card in make_cards(*SPLITS[split]):
        start = time.perf_counter()
        reading = provider.read(folder / split / f"{card.name}.png", card.name)
        output[card.name] = {
            "lines": list(reading.lines),
            "fields": {
                item.field: {"value": item.value, "evidence": item.evidence}
                for item in reading.proposals
            },
            "seconds": time.perf_counter() - start,
        }
    return output


def read_model(folder: Path, split: str, weights: Path) -> dict[str, Any]:
    model = LocalModel(weights)
    output: dict[str, Any] = {}
    for card in make_cards(*SPLITS[split]):
        start = time.perf_counter()
        text = model.ask(folder / split / f"{card.name}.png")
        try:
            answer, valid = parse_answer(text), True
        except EnrichmentError:
            answer, valid = {}, False
        output[card.name] = {
            "fields": {name: {"value": value, "evidence": ""} for name, value in answer.items()},
            "valid": valid,
            "raw": text,
            "seconds": time.perf_counter() - start,
        }
    return output


def grounded(fields: dict[str, Any], lines: list[str]) -> dict[str, str]:
    seen = tuple(lines)
    proposals = tuple(
        Proposal(name, item["value"], item.get("evidence") or quote(item["value"], seen))
        for name, item in fields.items()
    )
    checked = ground(Reading(seen, proposals), "study")
    return {item.field: item.value for item in checked if item.value}


def score(split: str, ocr: dict[str, Any], model: dict[str, Any]) -> dict[str, Any]:
    methods: dict[str, dict[str, dict[str, str]]] = {
        "ocr_rules": {}, "model": {}, "model_checked": {}, "rules_then_model": {},
    }  # fmt: skip
    seconds = {name: 0.0 for name in methods}
    cards = make_cards(*SPLITS[split])
    for card in cards:
        text, seen = ocr[card.name], model[card.name]
        rules = grounded(text["fields"], text["lines"])
        checked = grounded(seen["fields"], text["lines"])
        methods["ocr_rules"][card.name] = rules
        methods["model"][card.name] = {n: i["value"] for n, i in seen["fields"].items()}
        methods["model_checked"][card.name] = checked
        methods["rules_then_model"][card.name] = {**checked, **rules}
        seconds["ocr_rules"] += text["seconds"]
        seconds["model"] += seen["seconds"]
        for name in ("model_checked", "rules_then_model"):
            seconds[name] += text["seconds"] + seen["seconds"]

    results: dict[str, Any] = {}
    for name, answers in methods.items():
        tally = dict.fromkeys(("stated", "right", "wrong", "missed", "absent", "abstained"), 0)
        invented = 0
        styles: dict[str, list[int]] = {}
        for card in cards:
            shown = f" {words(' '.join(card.lines))} "
            for field in FIELDS:
                truth, answer = words(card.truth[field]), words(answers[card.name].get(field, ""))
                correct = truth == answer
                bucket = styles.setdefault(card.style, [0, 0])
                bucket[0] += correct
                bucket[1] += 1
                if answer and f" {answer} " not in shown:
                    invented += 1
                if truth:
                    tally["stated"] += 1
                    tally["right" if correct else "wrong" if answer else "missed"] += 1
                else:
                    tally["absent"] += 1
                    tally["abstained"] += not answer
        errors = tally["wrong"] + tally["missed"] + tally["absent"] - tally["abstained"]
        results[name] = {
            **tally,
            "not_on_card": invented,
            "fixes_per_card": round(errors / len(cards), 2),
            "seconds_per_card": round(seconds[name] / len(cards), 2),
            "by_style": {style: f"{a}/{b}" for style, (a, b) in styles.items()},
        }
    return {
        "split": split,
        "cards": len(cards),
        "seed": SPLITS[split][1],
        "model": f"{MODEL}@{REVISION}",
        "valid_model_json": sum(item["valid"] for item in model.values()),
        "machine": platform.system(),
        "methods": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("draw", "ocr", "model", "score"))
    parser.add_argument("folder", type=Path)
    parser.add_argument("--split", choices=tuple(SPLITS), default="dev")
    parser.add_argument("--weights", type=Path)
    options = parser.parse_args()
    folder, split = options.folder, options.split
    if options.step == "draw":
        draw(folder)
        return
    if options.step == "score":
        saved = [
            json.loads((folder / f"{split}-{name}.json").read_text(encoding="utf-8"))
            for name in ("ocr", "model")
        ]
        result = score(split, *saved)
        print(json.dumps(result, indent=2))
        return
    if options.step == "ocr":
        data = read_ocr(folder, split)
    else:
        data = read_model(folder, split, options.weights)
    target = folder / f"{split}-{options.step}.json"
    target.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
