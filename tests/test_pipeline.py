from __future__ import annotations

import csv
import hashlib
import io
import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from openpyxl import load_workbook

from archive_catalog.cli import main
from archive_catalog.config import ConfigError, load_config
from archive_catalog.fixtures import create_demo
from archive_catalog.pipeline import Pipeline, catalog_csv
from archive_catalog.reviews import ReviewError, apply_reviews, parse_reviews, public_records
from archive_catalog.rights import RightsError, load_rights
from archive_catalog.workspace import build_workspace


@pytest.fixture(scope="session")
def drawn(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Draw the invented archive once. Each test works on its own copy."""
    return create_demo(tmp_path_factory.mktemp("drawn") / "demo").parent


@pytest.fixture
def config(drawn: Path, tmp_path: Path) -> Path:
    return Path(shutil.copytree(drawn, tmp_path / "demo")) / "archive.toml"


def hashes(folder: Path) -> dict[str, str]:
    return {
        path.relative_to(folder).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }


def catalog(config: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((config.parent / "run" / "catalog.json").read_text("utf-8"))
    return data


def record(data: dict[str, Any], number: str) -> dict[str, Any]:
    found: dict[str, Any] = next(item for item in data["records"] if item["number"] == number)
    return found


def test_a_full_run_leaves_inputs_alone_and_repeats_exactly(config: Path) -> None:
    before = hashes(config.parent)
    assert Pipeline(load_config(config)).run().ok
    first = hashes(config.parent / "run")
    after = hashes(config.parent)
    assert {name: after[name] for name in before} == before

    again = Pipeline(load_config(config)).run()
    assert set(again.status.values()) == {"reused"}
    assert hashes(config.parent / "run") == first


def test_expected_findings(config: Path) -> None:
    Pipeline(load_config(config)).run()
    data = catalog(config)
    assert record(data, "1901.5.81")["description"].startswith("Glider")
    assert record(data, "1902.1.4")["description"] == ""
    assert len(record(data, "1902.1.4")["sources"]) == 2
    assert "cannot be opened" in " ".join(record(data, "1903.2.1b")["issues"])
    assert len(data["unassigned_scans"]) == 2
    assert len(data["unreadable_rows"]) == 1
    copies = record(data, "1901.5.1")["scans"]
    assert [len(scan["same_file_as"]) for scan in copies] == [1, 1]


def test_only_approved_records_get_previews(config: Path) -> None:
    Pipeline(load_config(config)).run()
    for item in catalog(config)["records"]:
        if item["rights"]["status"] != "approved":
            assert not any(scan["preview"] or scan["suggestions"] for scan in item["scans"])
    # The rights file approves this record, but the museum's own row restricts it.
    assert record(catalog(config), "1901.5.9")["rights"]["status"] == "restricted"


def test_without_a_rights_file_nothing_is_approved(config: Path) -> None:
    text = config.read_text("utf-8").replace('[rights]\nfile = "rights.csv"', "")
    config.write_text(text, "utf-8")
    result = Pipeline(load_config(config)).run()
    assert result.data["previews"]["previews"] == {}


def test_dry_run_writes_nothing(config: Path) -> None:
    before = hashes(config.parent)
    assert Pipeline(load_config(config), dry_run=True).run().ok
    assert hashes(config.parent) == before


def test_a_failed_stage_blocks_what_needs_it_and_then_resumes(config: Path) -> None:
    rights = config.parent / "rights.csv"
    good = rights.read_text("utf-8")
    rights.write_text(good.replace("approved", "maybe", 1), "utf-8")
    failed = Pipeline(load_config(config)).run()
    assert (failed.status["rights"], failed.status["match"]) == ("failed", "done")
    assert {failed.status[name] for name in ("previews", "enrichment", "catalog")} == {"blocked"}
    assert not (config.parent / "run" / "catalog.json").exists()

    rights.write_text(good, "utf-8")
    resumed = Pipeline(load_config(config)).run()
    assert resumed.ok
    assert (resumed.status["match"], resumed.status["catalog"]) == ("reused", "done")


def test_changed_inputs_and_damaged_results_run_again(config: Path) -> None:
    run = config.parent / "run"
    Pipeline(load_config(config)).run()
    (run / "stages" / "match.json").write_text("{", "utf-8")
    next((run / "previews").iterdir()).unlink()
    status = Pipeline(load_config(config)).run().status
    assert (status["inventory"], status["match"], status["previews"]) == ("reused", "done", "done")

    (config.parent / "scans" / "box-2" / "loose photo.png").unlink()
    status = Pipeline(load_config(config)).run().status
    assert (status["inventory"], status["metadata"]) == ("done", "reused")


def edit_row(config: Path, sheet: str, cell: str, value: str) -> None:
    workbook = load_workbook(config.parent / "catalog.xlsx")
    workbook[sheet][cell] = value
    workbook.save(config.parent / "catalog.xlsx")


def test_an_edited_row_reaches_the_catalog(config: Path) -> None:
    Pipeline(load_config(config)).run()
    edit_row(config, "Box 2", "B3", "Engine stand after repainting")
    result = Pipeline(load_config(config)).run()
    assert result.status["catalog"] == "done"
    assert record(catalog(config), "1903.2.3")["description"] == "Engine stand after repainting"


def test_a_new_restriction_withdraws_the_preview(config: Path) -> None:
    folder = config.parent
    Pipeline(load_config(config)).run()
    build_workspace(folder / "run", folder / "workspace")
    preview = record(catalog(config), "1901.5.8")["scans"][0]["preview"]
    assert (folder / "workspace" / preview).is_file()

    edit_row(config, "Box 1", "E4", "Personal information")
    Pipeline(load_config(config)).run()
    build_workspace(folder / "run", folder / "workspace")
    withdrawn = record(catalog(config), "1901.5.8")
    assert withdrawn["rights"]["status"] == "restricted"
    assert not withdrawn["scans"][0]["preview"] and not withdrawn["scans"][0]["suggestions"]
    assert not (folder / "workspace" / preview).exists()
    assert not (folder / "run" / preview).exists()


def test_turning_enrichment_off_is_reported_as_skipped(config: Path) -> None:
    config.write_text(config.read_text("utf-8").replace('"transcript"', '"none"'), "utf-8")
    result = Pipeline(load_config(config)).run()
    assert result.ok
    assert result.status["enrichment"] == "skipped"


def test_one_stage_runs_only_what_it_needs(config: Path) -> None:
    status = Pipeline(load_config(config)).run("match").status
    assert set(status) == {"inventory", "metadata", "match"}


@pytest.mark.parametrize("output", ["scans", "scans/run", "."])
def test_output_must_be_apart_from_the_scans(config: Path, output: str) -> None:
    text = config.read_text("utf-8").replace('output = "run"', f'output = "{output}"')
    config.write_text(text, "utf-8")
    with pytest.raises(ConfigError, match="separate"):
        load_config(config)


def test_a_misspelled_setting_is_an_error(config: Path) -> None:
    config.write_text(config.read_text("utf-8").replace("max_size", "max_sise"), "utf-8")
    with pytest.raises(ConfigError, match="max_sise"):
        load_config(config)


def test_approval_needs_a_credit(tmp_path: Path) -> None:
    path = tmp_path / "rights.csv"
    path.write_text("number,status,credit\n1901.5.1,approved,\n", "utf-8")
    with pytest.raises(RightsError, match="credit"):
        load_rights(path)


def test_csv_text_cannot_run_as_a_formula(config: Path) -> None:
    Pipeline(load_config(config)).run()
    records = catalog(config)["records"]
    records[0]["description"] = '=HYPERLINK("x")'
    row = next(csv.DictReader(io.StringIO(catalog_csv(records))))
    assert row["description"].startswith("'=")


def decision(**changes: str) -> dict[str, str]:
    base = {
        "number": "1901.5.1",
        "field": "description",
        "action": "accept",
        "value": "Visitors beside a float plane at the summer fair",
        "reviewer": "Reviewer",
        "at": "2026-01-01T00:00:00Z",
    }
    return {**base, **changes}


def test_reviews_add_a_layer_and_keep_history(config: Path) -> None:
    Pipeline(load_config(config)).run()
    data = catalog(config)
    before = json.dumps(data)
    decisions = [
        decision(),
        decision(field="date", action="correct", value="13 June 1958"),
        decision(field="place", action="accept", value="Pine Bay"),
        decision(field="place", action="reject", value="Pine Bay"),
        decision(number="1901.5.9", action="correct", value="A restricted record"),
    ]
    reviewed = apply_reviews(data, decisions)
    found = record(reviewed, "1901.5.1")
    assert json.dumps(data) == before
    assert found["reviewed"]["date"]["value"] == "13 June 1958"
    assert "place" not in found["reviewed"]
    assert len(found["history"]) == 4
    assert [item["number"] for item in public_records(reviewed)] == ["1901.5.1"]


def test_a_stale_or_unknown_decision_is_refused(config: Path) -> None:
    Pipeline(load_config(config)).run()
    data = catalog(config)
    with pytest.raises(ReviewError, match="no longer offered"):
        apply_reviews(data, [decision(value="Older text")])
    with pytest.raises(ReviewError, match="not in this catalog"):
        apply_reviews(data, [decision(number="1999.1.1")])
    with pytest.raises(ReviewError, match="reviewer"):
        parse_reviews(json.dumps(decision(reviewer=" ")))


def test_workspace_text_cannot_end_the_script(config: Path) -> None:
    Pipeline(load_config(config)).run()
    run, target = config.parent / "run", config.parent / "workspace"
    data = catalog(config)
    data["records"][0]["description"] = "</script><script>alert(1)</script>"
    (run / "catalog.json").write_text(json.dumps(data), "utf-8")
    build_workspace(run, target)
    assert "</script>" not in (target / "data.js").read_text("utf-8")
    assert len(list((target / "previews").iterdir())) == 8


def test_command_line(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    demo = tmp_path / "demo"
    assert main(["demo", str(demo)]) == 0
    decisions = tmp_path / "decisions.jsonl"
    decisions.write_text(json.dumps(decision()) + "\n", "utf-8")
    arguments = ["--run", str(demo / "run"), "--decisions", str(decisions)]
    assert main(["review", *arguments, "--output", str(tmp_path / "out")]) == 0
    assert "1 records are ready to share" in capsys.readouterr().out
    assert main(["prepare", "--config", str(tmp_path / "missing.toml")]) == 2
    assert "Cannot read" in capsys.readouterr().err
