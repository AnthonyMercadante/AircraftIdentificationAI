# Data and rights

## What is in the repository

Counted from GitHub's file list on 22 December 2026. The total is 3,327 files and 6.43 GB.

| Kind | Files | Size |
| --- | ---: | ---: |
| Museum scans, including copies | 1,055 | 4,965 MB |
| Labels | 958 | under 1 MB |
| Other images | 751 | 525 MB |
| Training splits | 305 | 718 MB |
| Training output | 191 | 50 MB |
| Code and documents | 34 | 1 MB |
| Model weights | 22 | 144 MB |
| Editor settings | 6 | under 1 MB |
| Catalog workbooks | 3 | 2 MB |
| 3D models | 2 | 22 MB |

[manifest.csv](manifest.csv) lists every file with its kind, size, Git checksum, accession number and
number of identical files. The kinds come from file names and folders, so they are a starting point
and not a judgment about each image. `scripts/inventory.py` makes the list again.

There are 521 groups of identical files. Their extra copies are 1,289 files and 3.91 GB. Empty label
files are not counted. A copy may still matter, for example when one scan is filed under two numbers.

## Rights

No permission record or license was found for any image here. Until someone finds one, treat them as
not approved for reuse:

- **Museum scans and workbooks** come from the National Air Force Museum of Canada. Being in the
  museum's collection does not by itself settle who holds the copyright.
- **Other images** include photographs from Open Images and from web searches. Their sources and
  licenses were not recorded with them.
- **3D models and model weights** have no source or license noted.

The `archive` command follows the same rule. It makes previews and shareable records only for items
that a person has approved and credited. The demo, tests and screenshots use invented material only.

## Proposed cleanup

None of this has been done. Each step needs the owner's approval, and the first needs the museum.

1. Ask the museum which scans and workbooks may stay public, and record the answer in a rights file.
2. Make a complete backup with `git clone --mirror`, store it in two places, and restore one of them
   to check that `git fsck` passes and the file count is right.
3. Copy the scans to storage the museum approves. Compare checksums with `manifest.csv`.
4. Remove scans, workbooks, training output and weights from the current branch in one pull request.
   Keep the code, the manifest and the invented examples.
5. Decide separately about Git history. Removing files from the branch leaves them in every earlier
   commit. Rewriting history changes all commit IDs and breaks existing clones and links, and copies
   in forks or caches would remain.

To undo step 4, revert the pull request. To undo step 5, push the mirror backup.
