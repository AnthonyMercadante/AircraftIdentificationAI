"""Build the curator workspace: plain files that open in a browser without a server."""

from __future__ import annotations

import json
import shutil
from importlib.resources import files
from pathlib import Path
from typing import Any

from .pipeline import remove_old_previews, summary, to_json, write_atomic

PAGES = ("index.html", "workspace.css", "workspace.js")


def build_workspace(run: Path, target: Path, study: Path | None = None) -> None:
    catalog = json.loads((run / "catalog.json").read_text(encoding="utf-8"))
    stages = {
        name: json.loads((run / "stages" / f"{name}.json").read_text(encoding="utf-8"))["data"]
        for name in ("inventory", "match", "previews", "enrichment", "catalog")
    }
    payload: dict[str, Any] = {
        "catalog": catalog,
        "summary": summary(stages),
        "study": json.loads(study.read_text(encoding="utf-8")) if study else None,
    }
    for name in PAGES:
        source = files("archive_catalog").joinpath("web", name).read_bytes()
        write_atomic(target / name, source)
    # "<" is escaped so catalog text can never end the script early.
    text = to_json(payload).replace("<", "\\u003c")
    write_atomic(target / "data.js", f"window.ARCHIVE = {text};\n")
    previews = sorted(set(stages["previews"]["previews"].values()))
    remove_old_previews(target, previews)
    for name in previews:
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(run / name, target / name)
