"""Read the pipeline's TOML configuration. Paths are relative to the configuration file."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .sources import ColumnMap

PROVIDERS = ("none", "transcript", "card-text", "local-model")


class ConfigError(ValueError):
    """The configuration is missing something or would put originals at risk."""


@dataclass(frozen=True)
class MetadataSource:
    file: Path
    columns: ColumnMap


@dataclass(frozen=True)
class Config:
    scans: Path
    output: Path
    metadata: tuple[MetadataSource, ...]
    rights: Path | None = None
    preview_size: int = 1200
    provider: str = "none"
    transcripts: Path | None = None
    weights: Path | None = None


def _section(data: dict[str, Any], name: str, allowed: set[str]) -> dict[str, Any]:
    section = data.get(name, {})
    if not isinstance(section, dict):
        raise ConfigError(f"[{name}] must be a table.")
    unknown = set(section) - allowed
    if unknown:
        raise ConfigError(f"[{name}] has an unknown setting: {sorted(unknown)[0]}.")
    return section


def load_config(path: Path) -> Config:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise ConfigError(f"Cannot read {path}: {error.strerror}.") from error
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{path} is not valid TOML: {error}") from error
    unknown = set(data) - {"archive", "metadata", "rights", "previews", "enrichment"}
    if unknown:
        raise ConfigError(f"Unknown section: {sorted(unknown)[0]}.")

    root = path.resolve().parent
    archive = _section(data, "archive", {"scans", "output"})
    rights = _section(data, "rights", {"file"})
    previews = _section(data, "previews", {"max_size"})
    enrichment = _section(data, "enrichment", {"provider", "transcripts", "weights"})
    try:
        scans = (root / archive["scans"]).resolve()
        output = (root / archive["output"]).resolve()
        sources = tuple(
            MetadataSource(
                (root / item["file"]).resolve(),
                ColumnMap(
                    number=item["number"],
                    description=item["description"],
                    restriction=item.get("restriction", ""),
                    sheets=tuple(item.get("sheets", ())),
                    fields=dict(item.get("fields", {})),
                ),
            )
            for item in data.get("metadata", [])
        )
    except (KeyError, TypeError) as error:
        raise ConfigError(f"A required setting is missing: {error}.") from error

    if not scans.is_dir():
        raise ConfigError(f"The scans folder does not exist: {scans}")
    if output == scans or scans in output.parents or output in scans.parents:
        raise ConfigError("The output folder and the scans folder must be separate.")
    if not sources:
        raise ConfigError("Add at least one [[metadata]] file.")
    if any(output in source.file.parents for source in sources):
        raise ConfigError("Metadata files must not be inside the output folder.")
    size = previews.get("max_size", 1200)
    if not isinstance(size, int) or not 100 <= size <= 4000:
        raise ConfigError("previews.max_size must be between 100 and 4000.")
    provider = enrichment.get("provider", "none")
    if provider not in PROVIDERS:
        raise ConfigError(f"enrichment.provider must be one of: {', '.join(PROVIDERS)}.")
    transcripts = enrichment.get("transcripts")
    if provider == "transcript" and not transcripts:
        raise ConfigError("The transcript provider needs enrichment.transcripts.")
    weights = enrichment.get("weights")
    if provider == "local-model" and not weights:
        raise ConfigError("The local-model provider needs enrichment.weights.")
    return Config(
        scans=scans,
        output=output,
        metadata=sources,
        rights=(root / rights["file"]).resolve() if "file" in rights else None,
        preview_size=size,
        provider=provider,
        transcripts=(root / transcripts).resolve() if transcripts else None,
        weights=(root / weights).resolve() if weights else None,
    )
