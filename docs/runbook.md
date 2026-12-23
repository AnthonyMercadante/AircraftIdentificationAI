# Runbook

## Configuration

Paths are relative to the configuration file. A misspelled setting is an error.

```toml
[archive]
scans = "scans"            # read only
output = "run"             # must be outside the scans folder

[[metadata]]               # repeat for each workbook or CSV file
file = "catalog.xlsx"
number = "Number"          # column names
description = "Description"
restriction = "Redacted"   # optional: any text here restricts the record
sheets = ["Box 1"]         # optional: all sheets are read without it
fields = { date = "Date", place = "Location" }

[rights]                   # without this file nothing is approved
file = "rights.csv"

[previews]
max_size = 1200

[enrichment]
provider = "none"          # none, transcript, card-text or local-model
```

`rights.csv` has the columns `number`, `status` (`approved`, `restricted` or `unknown`), `credit` and
an optional `note`. An approval needs a credit. A restriction in the museum's workbook always wins
over an approval in this file.

## Stages

```mermaid
flowchart LR
  inventory --> match
  metadata --> match
  match --> previews
  rights --> previews
  previews --> enrichment
  enrichment --> catalog
```

| Stage | What it does |
| --- | --- |
| `inventory` | Records a checksum for each scan, finds identical files and checks that images open |
| `metadata` | Reads every row and keeps its original text, file, sheet and row number |
| `rights` | Reads the rights file |
| `match` | Links scans to rows by their whole accession number |
| `previews` | Makes small copies of approved, matched scans in the output folder |
| `enrichment` | Optional. Suggests fields from the text on approved scans |
| `catalog` | Combines everything and lists what needs review |

`--dry-run` checks everything and writes nothing. `--stage match` runs one stage and those it needs.

A scan ends up as one of these:

- **matched**: exactly one row has its number.
- **conflict**: several rows have its number. No description is chosen.
- **set only**: the catalog has the set or its parts, but not this number.
- **unmatched**: no row has its number.
- **unreadable**: the file name is unclear. For example, `-f-` can mean "front" or part "f".

## Results

| File | Contents |
| --- | --- |
| `catalog.json`, `catalog.csv` | One record per accession number, with sources and open issues |
| `report.md` | Counts, and every record that needs review |
| `manifest.json` | Program version, suggestion provider, and the state of each stage |
| `stages/` | The saved result of each stage |
| `previews/` | Small copies, named by checksum so two scans can never overwrite each other |

The same inputs give the same files.

These files contain the full catalog, including restricted rows. Treat the output folder and the
review page as internal. Only `catalog.public.json`, described below, is meant for sharing.

## Review

```bash
uv run archive workspace --run run --output workspace
```

Open `workspace/index.html`, enter your name, and accept, correct, reject or defer each field.
Decisions stay in that browser until you choose **Save work**. Save the decisions file, then apply it:

```bash
uv run archive review --run run --decisions decisions.jsonl --output reviewed
```

This writes `catalog.reviewed.json` with the original values, the reviewed values and the full
history. It also writes `catalog.public.json`, which has only approved records with a reviewed
description. Nothing is uploaded.

## Suggestions

| Provider | Needs |
| --- | --- |
| `transcript` | A JSON file of already typed text: `transcripts = "text.json"` |
| `card-text` | `uv sync --extra ocr` |
| `local-model` | `uv sync --extra vlm`, and `weights = "folder"` with a downloaded model |

All of them run on this computer. `local-model` was tested with
[Qwen3-VL-2B-Instruct](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct) at revision
`89644892e4d85e24eaac8bacfd4f463576704203`, on Windows with an NVIDIA RTX 4070 Ti. On Windows, install
PyTorch from [its own index](https://pytorch.org/get-started/locally/) to use the GPU. Other systems
and CPU-only use have not been tested. Only `safetensors` weights are loaded, and code shipped with a
model is never run.

## When something goes wrong

- **A stage failed.** The message says why. Stages that depend on it are blocked, and the previous
  catalog stays in place. Fix the cause and run the same command again. Finished stages are reused.
- **The run was interrupted.** Run the same command again. Files are renamed into place only when
  complete.
- **You want a clean start.** Delete the output folder. It holds nothing that cannot be made again,
  as long as saved decisions are kept elsewhere.
- **A record became restricted.** Run `prepare` and then `workspace` again. Both remove previews that
  are no longer approved. Copies you already shared are not affected.
- **Suggestions failed for some scans.** Those records are marked for review, and the stage is tried
  again on the next run.
