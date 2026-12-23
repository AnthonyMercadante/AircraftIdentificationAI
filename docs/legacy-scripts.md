# The 2024 scripts

The original scripts are unchanged, except that student numbers were removed from their headers. Most
of them run as soon as they are imported and expect paths on one computer. Do not run them on the only
copy of anything.

The old order was: rename or convert images, match metadata, label, split, then train.

| Script | Reads | Changes | Now |
| --- | --- | --- | --- |
| `metadata_infor_matcher` | Workbook and image folder | Prints matches | Replaced by `metadata` and `match` |
| `photo_rename` | PNG folder | **Renames files in place**, losing the accession number | Not needed. Scans keep their names |
| `image_format_converter` | Image folder | Writes copies. `a.png` and `a.tif` become the same file | Replaced by `previews` |
| `batch_grayscale_converter` | Image folder | Writes copies beside the originals | Historical |
| `image_downloader` | Open Images lists | **Deletes the `dataset` folder first**, then downloads | Historical |
| `image_scraper` | Search terms | Downloads web images with no license record | Historical. Do not use |
| `store_bounding_boxes`, `convert_labels_to_indices`, `split_folders` | Images and labels | Writes or rewrites training labels | Historical |
| `blender_360_render` | 3D model | Writes renders | Historical |
| `__main__.py`, `analyze_results.py` | Dataset and results | Trains, and charts confidence | Historical |

`requirements.txt` belongs to these scripts. The `archive` command uses `pyproject.toml` and `uv.lock`.

Model files ending in `.pt` or `.pth` can run code when they are opened. The `archive` command never
opens them. Open the ones here only if you trust where they came from.
