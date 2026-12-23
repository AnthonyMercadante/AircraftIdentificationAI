# Can a local model help fill in catalog fields?

Yes, on invented cards. A small vision model found almost every field. It also filled in fields that
the card did not state, so a person still has to check each suggestion.

## Method

The task was to read typed cards and return five fields: number, date, place, credit and caption.
Each card has a simple drawing and typed text, with some rotation, blur, fading and noise. Up to two
fields are missing from each card. A quarter use one set of labels, a quarter use other labels, and
half are written as plain sentences. Half of those also have a reprint date as a trap.

| Method | How it works |
| --- | --- |
| OCR and rules | RapidOCR 3.10.1 reads the text, and rules look for labels, dates and numbers |
| Model | Qwen3-VL-2B-Instruct reads the image |
| Checked model | A model value is kept only if one line of OCR text contains it |
| Rules, then model | The rules' answer if there is one, and otherwise the checked model |

Everything ran on one Windows computer with an RTX 4070 Ti, so there was no usage charge and no data
left the machine. The model has an Apache 2.0 license. Its revision is
`89644892e4d85e24eaac8bacfd4f463576704203`, run with Transformers 5.27.1 and PyTorch 2.11.0. The prompt
is in `src/archive_catalog/local_model.py`.

The prompt was adjusted on 12 practice cards and then left alone. The first test showed a mistake in
the date rule: it read the year `1903` from the accession number `1903.62.227`. After fixing that, all
methods were tested again on 80 new cards. The second test is the one to go by.

## Results

Second test, 80 cards, 312 stated fields and 88 missing ones:

| Method | Correct | Wrong | Missed | Filled in when missing | Fixes per card | Seconds per card |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| OCR and rules | 187 | 0 | 125 | 6 | 1.64 | 1.16 |
| Model | 311 | 1 | 0 | 29 | 0.38 | 2.75 |
| Checked model | 310 | 1 | 1 | 26 | 0.35 | 3.91 |
| Rules, then model | 311 | 0 | 1 | 26 | 0.34 | 3.91 |

First test, before the date rule was fixed, 80 cards, 314 stated fields and 86 missing ones:

| Method | Correct | Wrong | Missed | Filled in when missing | Fixes per card | Seconds per card |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| OCR and rules | 160 | 0 | 154 | 11 | 2.06 | 1.23 |
| Model | 312 | 2 | 0 | 18 | 0.25 | 2.83 |
| Checked model | 311 | 1 | 2 | 14 | 0.21 | 4.06 |
| Rules, then model | 312 | 1 | 1 | 25 | 0.34 | 4.06 |

"Fixes per card" counts the fields a person would have to change. It is not measured time. The two
readers ran at the same moment, so the times are approximate.

## What went wrong

- **The check catches invented text, not misplaced text.** It removed every value that was not on the
  card: 4 in the first test and 1 in the second. It cannot tell when a real line is put in the wrong
  field. Common cases were a reprint date given as the photograph's date, and the photographer's line
  used as a missing caption.
- **The model rarely leaves a field empty.** It was told to use null, and still filled in about a
  third of the missing fields in the second test.
- **The rules depend on familiar labels.** They read nearly every field with labels they knew, and a
  third to a half of those in plain sentences.

## Decision

`local-model` is available but off by default. When it is on, each suggestion shows the line it came
from and waits for a person. Combining rules with the model did not clearly help, so the simpler
checked model is the one included.

## Limits

- The cards are invented, typed, in English and drawn by one program written by the same author as the
  rules. Real cards have handwriting, stamps and damage, and results on them could be much worse.
- Only one model was tested. No hosted model was tested, because that would need permission to send
  archive material to a company.
- Describing photographs was not tested. The model is asked only for text that is printed on the card,
  and never to identify an aircraft, person or place from the picture.

## Repeat it

```bash
uv sync --extra vlm
uv run python studies/enrichment/run_study.py draw study
uv run python studies/enrichment/run_study.py ocr study --split holdout-2
uv run python studies/enrichment/run_study.py model study --split holdout-2 --weights PATH_TO_MODEL
uv run python studies/enrichment/run_study.py score study --split holdout-2
```

`results-1.json` and `results-2.json` in `studies/enrichment` hold the full scores.
