# Aircraft photo archive

In 2024 Nam, Nishkarsh, Adam and Anthony, students at Mohawk College, worked with the National Air
Force Museum of Canada on finding aircraft in its scanned photographs. That work is kept as it was
and described in [the 2024 project](docs/2024-project.md).

This repository now also has `archive`, a command line tool for the job around the photographs:
matching scans to catalog rows, finding problems, and letting a person review the result. It never
changes the scans or the workbook.

![The review page, showing an invented scan beside its catalog fields](docs/images/review.png)

## Try it

You need [uv](https://docs.astral.sh/uv/). The demo uses an invented archive, so there is nothing
else to download. Skip the photographs when you clone, because the full repository is over 6 GB:

```bash
git clone --filter=blob:none --no-checkout https://github.com/AnthonyMercadante/AircraftIdentificationAI.git
cd AircraftIdentificationAI
git sparse-checkout set --no-cone /src/ /tests/ /studies/ /scripts/ /docs/ /pyproject.toml /uv.lock /README.md /.gitignore
git checkout main
uv run archive demo demo
```

Then open `demo/workspace/index.html` in a browser.

## Use it on an archive

```bash
uv run archive prepare --config archive.toml --dry-run
uv run archive prepare --config archive.toml
```

[The runbook](docs/runbook.md) covers the configuration, each stage, reviews and recovery.

## What was wrong before

The 2024 matching script accepted a number that was only the start of another number, so the row for
`1901.5.8` could also claim the scan of `1901.5.81`. On 171 of the museum's scans it attached the
wrong row to 18. The new matcher compares whole numbers and leaves unclear cases for a person.

## Does a vision model help?

On 80 invented catalog cards, OCR with simple rules read 187 of 312 fields correctly. A small vision
model running locally, checked against the OCR text, read 310. It also filled in 26 of 88 fields that
the card did not state, so every suggestion needs a person to accept it. Real museum cards have not
been tested. See [the study](docs/enrichment-study.md).

## Before you reuse the photographs

No permission record for the images has been found in this repository, and there is no license.
Please read [data and rights](docs/data-and-rights.md) first.

## Development

```bash
uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest
```

For questions about the original project, contact Stephen Adams at
[stephen.adams5@mohawkcollege.ca](mailto:stephen.adams5@mohawkcollege.ca).
