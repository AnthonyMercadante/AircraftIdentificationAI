"""Command line entry point."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .config import ConfigError, load_config
from .fixtures import create_demo
from .pipeline import STAGES, Pipeline, PipelineError, summary, to_json, write_atomic
from .reviews import ReviewError, apply_reviews, parse_reviews, public_records
from .workspace import build_workspace


def _prepare(options: argparse.Namespace) -> int:
    pipeline = Pipeline(load_config(options.config), options.dry_run, print)
    result = pipeline.run(options.stage)
    if "catalog" in result.data:
        print()
        for label, count in summary(result.data).items():
            print(f"{count:>5}  {label}")
    if options.dry_run:
        print("\nDry run: nothing was written. Previews are counted, and enrichment was skipped.")
    elif result.ok and not options.stage:
        print(f"\nResults: {pipeline.config.output}")
    for stage, message in result.errors.items():
        print(f"error: {stage}: {message}", file=sys.stderr)
    return 0 if result.ok else 1


def _demo(options: argparse.Namespace) -> int:
    config = create_demo(options.folder)
    result = Pipeline(load_config(config), log=print).run()
    if not result.ok:
        return 1
    build_workspace(options.folder / "run", options.folder / "workspace", options.study)
    print(f"\nOpen {options.folder / 'workspace' / 'index.html'} in a browser.")
    return 0


def _workspace(options: argparse.Namespace) -> int:
    build_workspace(options.run, options.output, options.study)
    print(f"Open {options.output / 'index.html'} in a browser.")
    return 0


def _review(options: argparse.Namespace) -> int:
    catalog = json.loads((options.run / "catalog.json").read_text(encoding="utf-8"))
    reviews = parse_reviews(options.decisions.read_text(encoding="utf-8"))
    reviewed = apply_reviews(catalog, reviews)
    write_atomic(options.output / "catalog.reviewed.json", to_json(reviewed))
    public = public_records(reviewed)
    write_atomic(options.output / "catalog.public.json", to_json(public))
    print(f"{len(reviews)} decisions applied. {len(public)} records are ready to share.")
    return 0


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="archive", description=__doc__)
    root.add_argument("--version", action="version", version=__version__)
    commands = root.add_subparsers(dest="command", required=True)

    prepare = commands.add_parser("prepare", help="run or resume the preparation pipeline")
    prepare.add_argument("--config", type=Path, required=True)
    prepare.add_argument("--dry-run", action="store_true", help="check everything, write nothing")
    prepare.add_argument("--stage", choices=STAGES, help="run one stage and what it needs")
    prepare.set_defaults(run_command=_prepare)

    demo = commands.add_parser("demo", help="create and process an invented archive")
    demo.add_argument("folder", type=Path)
    demo.add_argument("--study", type=Path, help="enrichment study results to show")
    demo.set_defaults(run_command=_demo)

    workspace = commands.add_parser("workspace", help="build the curator workspace")
    workspace.add_argument("--run", type=Path, required=True)
    workspace.add_argument("--output", type=Path, required=True)
    workspace.add_argument("--study", type=Path)
    workspace.set_defaults(run_command=_workspace)

    review = commands.add_parser("review", help="apply decisions saved from the workspace")
    review.add_argument("--run", type=Path, required=True)
    review.add_argument("--decisions", type=Path, required=True)
    review.add_argument("--output", type=Path, required=True)
    review.set_defaults(run_command=_review)
    return root


def main(arguments: list[str] | None = None) -> int:
    options = parser().parse_args(arguments)
    try:
        code: int = options.run_command(options)
        return code
    except (ConfigError, PipelineError, ReviewError, OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
