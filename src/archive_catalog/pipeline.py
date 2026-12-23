"""Run the preparation stages in order, keep their results, and resume after a failure."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

from . import __version__
from .config import Config
from .enrichment import (
    CardTextProvider,
    EnrichmentError,
    Provider,
    TranscriptProvider,
    suggest,
)
from .local_model import LocalModelProvider
from .matching import MATCHED, UNREADABLE, Match, match_scans, rows_without_scans
from .rights import APPROVED, Right, decide, load_rights
from .sources import SourceRow, load_rows

IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".tif", ".tiff"}
# Every stage whose results a stage reads. Leaving one out would hide a change from it.
DEPENDS: dict[str, tuple[str, ...]] = {
    "inventory": (),
    "metadata": (),
    "rights": (),
    "match": ("inventory", "metadata"),
    "previews": ("inventory", "metadata", "rights", "match"),
    "enrichment": ("previews",),
    "catalog": ("inventory", "metadata", "rights", "match", "previews", "enrichment"),
}
STAGES = tuple(DEPENDS)
Data = dict[str, Any]


class PipelineError(RuntimeError):
    """A stage cannot finish. Its message explains what to fix."""


def _digest(value: Any) -> str:
    text = json.dumps(value, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()


def file_digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def write_atomic(path: Path, content: str | bytes) -> None:
    """Write beside the target and rename, so a crash never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".partial")
    temporary.write_bytes(content.encode() if isinstance(content, str) else content)
    os.replace(temporary, path)


def remove_old_previews(folder: Path, keep: Iterable[str]) -> None:
    """Delete generated previews that are no longer listed, such as those of a new restriction."""
    names = {Path(name).name for name in keep}
    for path in (folder / "previews").glob("*.jpg"):
        if re.fullmatch(r"[0-9a-f]{16}-\d+\.jpg", path.name) and path.name not in names:
            path.unlink()


def to_json(value: Any) -> str:
    return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


@dataclass
class Result:
    status: dict[str, str] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)
    data: dict[str, Data] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors


class Pipeline:
    def __init__(
        self, config: Config, dry_run: bool = False, log: Callable[[str], None] = lambda _: None
    ) -> None:
        self.config = config
        self.dry_run = dry_run
        self.log = log
        self.data: dict[str, Data] = {}

    # Inputs that decide whether a saved result can be reused.

    def _scan_files(self) -> list[Path]:
        root = self.config.scans
        return sorted(
            path
            for path in root.rglob("*")
            if path.suffix.lower() in IMAGE_TYPES and path.is_file() and not path.is_symlink()
        )

    def _inputs(self, stage: str) -> Any:
        config = self.config
        if stage == "inventory":
            stats = [(self._relative(path), path.stat()) for path in self._scan_files()]
            return [(name, stat.st_size, stat.st_mtime_ns) for name, stat in stats]
        if stage == "metadata":
            return [
                (source.file.name, file_digest(source.file), asdict(source.columns))
                for source in config.metadata
            ]
        if stage == "rights":
            return file_digest(config.rights) if config.rights else None
        if stage == "previews":
            return config.preview_size
        if stage == "enrichment":
            saved = file_digest(config.transcripts) if config.transcripts else None
            files = sorted(config.weights.glob("*.safetensors")) if config.weights else []
            weights = [(str(path), path.stat().st_size) for path in files]
            return (config.provider, saved, weights)
        return None

    def _relative(self, path: Path) -> str:
        return path.relative_to(self.config.scans).as_posix()

    # Stages. Each one returns plain data and leaves the originals alone.

    def inventory(self) -> Data:
        scans = []
        for path in self._scan_files():
            item: Data = {"path": self._relative(path), "bytes": path.stat().st_size}
            item["sha256"] = file_digest(path)
            try:
                with Image.open(path) as image:
                    image.verify()
                    item["format"], item["size"] = image.format, list(image.size)
                    item["problem"] = ""
            except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as error:
                item["problem"] = f"The image cannot be opened: {type(error).__name__}."
            scans.append(item)
        groups: dict[str, list[str]] = defaultdict(list)
        for item in scans:
            groups[item["sha256"]].append(item["path"])
        return {"scans": scans, "duplicates": [g for g in groups.values() if len(g) > 1]}

    def metadata(self) -> Data:
        rows = [
            row for source in self.config.metadata for row in load_rows(source.file, source.columns)
        ]
        return {"rows": [asdict(row) for row in rows]}

    def rights(self) -> Data:
        rights = load_rights(self.config.rights) if self.config.rights else {}
        return {"rights": {number: asdict(right) for number, right in rights.items()}}

    def _rows(self) -> list[SourceRow]:
        return [SourceRow(**row) for row in self.data["metadata"]["rows"]]

    def match(self) -> Data:
        rows = self._rows()
        paths = [scan["path"] for scan in self.data["inventory"]["scans"]]
        matches = match_scans(paths, rows)
        return {
            "matches": [asdict(match) for match in matches],
            "rows_without_scans": rows_without_scans(rows, matches),
        }

    def _right(self, match: Match, rows: list[SourceRow]) -> Right:
        rights = {n: Right(**r) for n, r in self.data["rights"]["rights"].items()}
        found = [rows[position].restriction for position in match.rows]
        return decide(match.number, [text for text in found if text], rights)

    def _matches(self) -> list[Match]:
        return [
            Match(**{**match, "rows": tuple(match["rows"])})
            for match in self.data["match"]["matches"]
        ]

    def previews(self) -> Data:
        rows = self._rows()
        scans = {scan["path"]: scan for scan in self.data["inventory"]["scans"]}
        made: dict[str, str] = {}
        for match in self._matches():
            scan = scans[match.path]
            if scan["problem"] or match.status != MATCHED:
                continue
            if self._right(match, rows).status != APPROVED:
                continue
            name = f"previews/{scan['sha256'][:16]}-{self.config.preview_size}.jpg"
            made[match.path] = name
            target = self.config.output / name
            if not self.dry_run and not target.exists():
                write_atomic(target, self._preview(self.config.scans / match.path))
        if not self.dry_run:
            remove_old_previews(self.config.output, made.values())
        return {"previews": made}

    def _preview(self, path: Path) -> bytes:
        with Image.open(path) as image:
            upright = ImageOps.exif_transpose(image).convert("RGB")
            upright.thumbnail((self.config.preview_size, self.config.preview_size))
            buffer = io.BytesIO()
            upright.save(buffer, "JPEG", quality=88)
        return buffer.getvalue()

    def _provider(self) -> Provider | None:
        if self.config.provider == "transcript" and self.config.transcripts:
            return TranscriptProvider(self.config.transcripts)
        if self.config.provider == "local-model" and self.config.weights:
            return LocalModelProvider(self.config.weights)
        return CardTextProvider() if self.config.provider == "card-text" else None

    def enrichment(self) -> Data:
        if self.dry_run or self.config.provider == "none":
            return {"provider": "none", "suggestions": {}, "failures": {}}
        provider = self._provider()
        assert provider is not None
        suggestions, failures = {}, {}
        for path in self.data["previews"]["previews"]:
            try:
                found = suggest(provider, self.config.scans / path, path)
                suggestions[path] = [item.as_dict() for item in found]
            except EnrichmentError as error:
                failures[path] = str(error)
        used = f"{provider.name}: {provider.version}"
        return {"provider": used, "suggestions": suggestions, "failures": failures}

    def catalog(self) -> Data:
        rows = self._rows()
        scans = {scan["path"]: scan for scan in self.data["inventory"]["scans"]}
        copies = {
            path: [other for other in group if other != path]
            for group in self.data["inventory"]["duplicates"]
            for path in group
        }
        records: dict[str, Data] = {}
        unassigned = []
        for position, row in enumerate(rows):
            for number in row.numbers:
                self._record(records, number)["rows"].append(position)
        for match in self._matches():
            if match.status == UNREADABLE:
                unassigned.append({"path": match.path, "note": match.note})
                continue
            record = self._record(records, match.number)
            scan = scans[match.path]
            record["scans"].append(
                {
                    "path": match.path,
                    "sha256": scan["sha256"],
                    "side": match.side,
                    "preview": self.data["previews"]["previews"].get(match.path, ""),
                    "same_file_as": copies.get(match.path, []),
                    "suggestions": self.data["enrichment"]["suggestions"].get(match.path, []),
                }
            )
            if match.status != MATCHED:
                record["leads"] = sorted({*record["leads"], *match.rows})
                record["issues"].append(match.note)
            if scan["problem"]:
                record["issues"].append(f"{match.path}: {scan['problem']}")
            if match.path in self.data["enrichment"]["failures"]:
                record["issues"].append(self.data["enrichment"]["failures"][match.path])
        for record in records.values():
            self._finish(record, rows)
        problems = [
            {"reference": row.reference, "number": row.raw_number, "note": row.problem}
            for row in rows
            if row.problem
        ]
        ordered = sorted(records.values(), key=lambda record: record["sort"])
        for record in ordered:
            del record["sort"]
        return {"records": ordered, "unassigned_scans": unassigned, "unreadable_rows": problems}

    @staticmethod
    def _record(records: dict[str, Data], number: str) -> Data:
        return records.setdefault(
            number, {"number": number, "rows": [], "leads": [], "scans": [], "issues": []}
        )

    def _finish(self, record: Data, rows: list[SourceRow]) -> None:
        from .accession import parse_cell

        number = parse_cell(record["number"])[0]
        record["sort"] = [number.year, number.group, number.item, number.part, number.copy]
        linked = [rows[position] for position in record.pop("rows")]
        leads = [rows[position] for position in record["leads"]]
        restrictions = [row.restriction for row in [*linked, *leads] if row.restriction]
        rights = {n: Right(**r) for n, r in self.data["rights"]["rights"].items()}
        record["rights"] = asdict(decide(record["number"], restrictions, rights))
        single = linked[0] if len(linked) == 1 else None
        record["description"] = single.description if single else ""
        record["fields"] = dict(single.fields) if single else {}
        record["sources"] = [
            {"reference": row.reference, "number": row.raw_number, "raw": row.raw} for row in linked
        ]
        record["collections"] = sorted({row.sheet or row.source for row in linked})
        record["leads"] = [
            {"reference": row.reference, "number": row.raw_number, "raw": row.raw}
            for row in leads
            if row not in linked
        ]
        if len(linked) > 1:
            record["issues"].append(f"{len(linked)} rows have this number.")
        if not record["scans"]:
            record["issues"].append("No scan has this number.")
        if single and not single.description:
            record["issues"].append("The catalog row has no description.")
        record["issues"] = sorted(set(record["issues"]))
        record["status"] = "needs_review" if record["issues"] else "matched"

    # Running, caching and resuming.

    def _state_path(self, stage: str) -> Path:
        return self.config.output / "stages" / f"{stage}.json"

    def _saved(self, stage: str, key: str) -> Data | None:
        try:
            saved = json.loads(self._state_path(stage).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if saved.get("key") != key or saved.get("digest") != _digest(saved.get("data")):
            return None
        data: Data = saved["data"]
        if data.get("failures"):  # Failed items are tried again on the next run.
            return None
        if stage == "previews":
            output = self.config.output
            if not all((output / name).is_file() for name in data["previews"].values()):
                return None
        return data

    def run(self, only: str | None = None) -> Result:
        if only and only not in STAGES:
            raise PipelineError(f"Unknown stage {only!r}. Choose from: {', '.join(STAGES)}.")
        wanted = self._needed(only) if only else set(STAGES)
        result = Result(data=self.data)
        digests: dict[str, str] = {}
        for stage in STAGES:
            if stage not in wanted:
                continue
            blocked = [name for name in DEPENDS[stage] if name not in digests]
            if blocked:
                result.status[stage] = "blocked"
                self.log(f"{stage}: blocked, because {blocked[0]} did not finish")
                continue
            try:
                upstream = [digests[name] for name in DEPENDS[stage]]
                key = _digest([__version__, stage, self._inputs(stage), upstream])
                saved = self._saved(stage, key)
                data: Data = saved if saved is not None else getattr(self, stage)()
            except Exception as error:  # A stage may fail in ways its author did not expect.
                result.status[stage] = "failed"
                result.errors[stage] = f"{type(error).__name__}: {error}"
                self.log(f"{stage}: failed. {error}")
                continue
            self.data[stage] = data
            digests[stage] = _digest(data)
            result.status[stage] = "reused" if saved is not None else "done"
            if stage == "enrichment" and data["provider"] == "none":
                result.status[stage] = "skipped"
            if saved is None and not self.dry_run:
                content = {"key": key, "digest": digests[stage], "data": data}
                write_atomic(self._state_path(stage), to_json(content))
            self.log(f"{stage}: {result.status[stage]}")
        if not self.dry_run and not only:
            self._publish(result, digests)
        return result

    @staticmethod
    def _needed(stage: str) -> set[str]:
        needed = {stage}
        for name in reversed(STAGES):
            if name in needed:
                needed.update(DEPENDS[name])
        return needed

    def _publish(self, result: Result, digests: dict[str, str]) -> None:
        output = self.config.output
        manifest = {
            "program": f"archive-catalog {__version__}",
            "provider": self.data.get("enrichment", {}).get("provider", self.config.provider),
            "stages": {
                stage: {
                    "status": "complete" if stage in digests else status,
                    "digest": digests.get(stage, ""),
                    "error": result.errors.get(stage, ""),
                }
                for stage, status in result.status.items()
            },
        }
        write_atomic(output / "manifest.json", to_json(manifest))
        if "catalog" in digests:
            catalog = self.data["catalog"]
            write_atomic(output / "catalog.json", to_json(catalog))
            write_atomic(output / "catalog.csv", catalog_csv(catalog["records"]))
            write_atomic(output / "report.md", report(self.data))


def _safe_cell(value: str) -> str:
    """Stop spreadsheet programs from running text that starts like a formula."""
    return "'" + value if value[:1] in {"=", "+", "-", "@", "\t", "\r"} else value


def catalog_csv(records: list[Data]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        ["number", "status", "description", "rights", "credit", "scans", "sources", "issues"]
    )
    for record in records:
        cells = [
            record["number"],
            record["status"],
            record["description"],
            record["rights"]["status"],
            record["rights"]["credit"],
            " | ".join(scan["path"] for scan in record["scans"]),
            " | ".join(source["reference"] for source in record["sources"]),
            " | ".join(record["issues"]),
        ]
        writer.writerow([_safe_cell(cell) for cell in cells])
    return buffer.getvalue()


def summary(data: dict[str, Data]) -> dict[str, int]:
    matches = Counter(match["status"] for match in data["match"]["matches"])
    records = data["catalog"]["records"]
    rights = Counter(record["rights"]["status"] for record in records)
    return {
        "Scans read": len(data["inventory"]["scans"]),
        "Scans that cannot be opened": sum(
            bool(scan["problem"]) for scan in data["inventory"]["scans"]
        ),
        "Groups of identical scans": len(data["inventory"]["duplicates"]),
        "Scans matched to one row": matches["matched"],
        "Scans with several possible rows": matches["conflict"],
        "Scans where only the set is cataloged": matches["set_only"],
        "Scans with no row": matches["unmatched"],
        "Scans with an unreadable name": matches["unreadable"],
        "Catalog rows with an unreadable number": len(data["catalog"]["unreadable_rows"]),
        "Records ready": sum(record["status"] == "matched" for record in records),
        "Records that need review": sum(record["status"] == "needs_review" for record in records),
        "Records approved for previews": rights["approved"],
        "Records restricted": rights["restricted"],
        "Records with no rights decision": rights["unknown"],
        "Previews made": len(data["previews"]["previews"]),
        "Enrichment failures": len(data["enrichment"]["failures"]),
    }


def report(data: dict[str, Data]) -> str:
    lines = ["# Archive preparation report", "", "| Result | Count |", "| --- | ---: |"]
    lines += [f"| {label} | {count} |" for label, count in summary(data).items()]
    waiting = [r for r in data["catalog"]["records"] if r["status"] == "needs_review"]
    if waiting:
        lines += ["", "## Records that need review", ""]
        lines += [f"- **{record['number']}**: {' '.join(record['issues'])}" for record in waiting]
    unassigned = data["catalog"]["unassigned_scans"]
    if unassigned:
        lines += ["", "## Scans without a readable number", ""]
        lines += [f"- `{scan['path']}`: {scan['note']}" for scan in unassigned]
    return "\n".join(lines) + "\n"
