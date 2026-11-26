# Synthetic multi-format ingestion corpus

This fixture set contains no company or personal data. Install the optional parsing dependencies and rebuild the binaries with:

```sh
uv sync --extra document-parsing
uv run python scripts/build_ingestion_fixtures.py
```

- `documents/sample-policy.docx` contains Russian paragraphs and a small table.
- `documents/sample-text.pdf` has a searchable ASCII text layer.
- `documents/sample-scan.pdf` has a raster-only page with the Russian phrase `ПРИКАЗ 7`; it contains no PDF text layer and is intended for OCR. The generator uses an installed Cyrillic-capable system font.
- `manifest.yaml` references all three documents for an end-to-end import.

The scan fixture checks that text can be found in OCR output; it is not a representative quality benchmark.
