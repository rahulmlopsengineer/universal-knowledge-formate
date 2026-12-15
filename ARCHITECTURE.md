# UKF Processing Architecture

## Runtime boundary

The web app is the UI. `ukf_engine.api` is a separate local service bound to `127.0.0.1:8765`. The browser sends selected files only after explicit local-processing consent. CORS allows only the configured local web origins. There is no cloud-processing endpoint. The API caps each PDF at 10 MiB, permits at most three files per job, bounds each PDF at 2,000 pages, and does not execute embedded PDF content.

## Processing stages

1. Validate filename extension, declared MIME, PDF header, byte limit, openability, encryption, and page limit.
2. Extract each page with PyMuPDF in reading order and retain its one-based source page.
3. Detect pages with fewer than 30 non-whitespace extracted characters. OCR runs only when requested and PaddleOCR is installed; otherwise those page numbers are reported in document warnings. When OCR runs, document metadata records the provider, installed package version, and pages processed.
4. Normalize line endings and horizontal whitespace, while preserving repeated lines and paragraph boundaries.
5. Detect short heading-like lines and group sentences into configurable overlapping chunks. The stored `ukf-regex-v1` token count is a deterministic format tokenizer, not a model tokenizer.
6. Generate document, page-text, chunk, and source-map JSONL records with stable relationships and SHA-256 values. Page text is retained so the independent reader can inspect extraction without reopening the original PDF.
7. Build `indexes/lexical.db` with SQLite FTS5. Phrase and AND keyword queries use parameterized SQL; document filters and source pages travel with hits.
8. In Semantic mode only, encode chunks locally with Qwen3-Embedding-0.6B, capture the resolved revision and actual dimensions, write normalized float32 vectors, and map every vector to its chunk ID. A missing dependency, model error, or unresolved revision aborts generation.
9. Build the versioned manifest and checksums, write the ZIP-based `.ukf`, reopen it, and validate its structure, schema, JSONL, references, FTS5 index, optional vectors, and checksums before making download available.

Job status is an event list emitted at actual stage boundaries. There is no simulated percentage or fabricated processing output. Cancellation is accepted before package construction; model download and archive validation are not interruptible in the current implementation.

## Package invariants

- `manifest.json` is validated by Pydantic and the matching JSON Schema in `ukf_engine/spec/manifest.schema.json`.
- `file_inventory` covers every payload file except the manifest and checksum list. The checksum list covers those payloads plus the manifest.
- The package does not include original PDFs, empty summaries, or placeholder relationships.
- Every chunk refers to an existing document and valid one-based page range. `source-map.jsonl` describes the source checksum and page numbers.
- An embedding registry and vector file must both exist, agree with the manifest, have the recorded byte length, and map one-to-one to chunk IDs.
- `UKFReader` rejects unsafe/duplicate archive paths, validates checksums before reading, and never extracts archive contents to disk.

## Extension points and current limits

OCR is an optional PaddleOCR adapter; both current `predict()` results and legacy `ocr()` results are normalized. PaddleOCR runtime behavior has not been exercised in this environment because its optional models/dependencies are not installed. Semantic support uses a replaceable adapter boundary; actual model downloads and inference require the optional dependencies, internet on first use, and enough local memory/disk. Neither OCR nor semantic mode is required for the tested Lightweight path.

Language detection is marked `und` unless a future detector is added. PDF layout extraction preserves page text and paragraph breaks but is not a table reconstruction engine. The output tokenizer is intentionally specified and deterministic so chunk counts can be interpreted across readers.
