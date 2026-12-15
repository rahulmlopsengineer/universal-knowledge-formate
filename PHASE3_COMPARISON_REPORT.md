# Phase 3 Technical Comparison Report

Generated from the synthetic benchmark corpus on Windows-10-10.0.26300-SP0 with Python 3.11.15.

This is a reproducible smoke benchmark, not a representative production corpus. It contains 18 generated pages. OCR was not run and no semantic vectors were created, so the hybrid-vector quality comparison is intentionally omitted.

## Chunking and retrieval

| Query set | Legacy chunking P@5 / R@5 / MRR | Structural chunking P@5 / R@5 / MRR |
| --- | --- | --- |
| technical | 0.20 / 1.00 / 1.00 | 0.40 / 1.00 / 1.00 |
| large | 0.20 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 |
| poor | 0.20 / 1.00 / 1.00 | 0.20 / 1.00 / 1.00 |
| tables | 0.20 / 1.00 / 1.00 | 0.20 / 1.00 / 1.00 |

Legacy chunk count/median/max tokens: 4 / 42.0 / 237. Structural chunk count/median/max: 17 / 22 / 23. Structural chunks over 500 tokens: 0. Duplicate-content share: 0.00%.

Median FTS query latency: 0.003195 seconds over 4 labeled queries.

## Extraction and storage

Two-column reading order passed: True. Scanned page detected: True; OCR run: False. Text coverage: 17 / 18 pages.

Standard archive size: 14335 bytes. Compact archive size: 15644 bytes. Compact profile smaller: False. Chunk round trip preserved: True. Generation time, standard/compact: 0.094 / 0.102 seconds.

## Limits

The fixtures are generated and labeled by construction. Scores measure only these synthetic queries. The benchmark does not establish performance on real multi-column PDFs, OCR quality, tables/figures, calibrated heading precision, or semantic retrieval. Use the harness with a representative, permission-cleared corpus and relevance labels before making general quality claims. Raw measurements are in benchmarks/latest-results.json.
