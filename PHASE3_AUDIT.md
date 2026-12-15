# Phase 3 Technical Audit

Audit date: 2026-12-15  
Project: Universal Knowledge Format (UKF)  
Reviewed: current source, README, architecture notes, generated manifest schema, and tests.

## Sample package review

No .ukf archive was present in the project tree or %TEMP%/ukf-local-packages during this audit. The package layout and record observations below therefore describe the current writer and validator implementation, not a claim about a particular sample archive. A real sample should be inspected before drawing sample-specific conclusions.

## Existing implementation

- ZIP archive with manifest.json, JSONL documents/chunks/pages/source map, SQLite FTS5, optional embeddings, and SHA-256 files.
- Manifest version is 0.2.0-draft; Pydantic models are the main runtime schema, with a JSON Schema generated alongside them.
- Reader validates an archive and loads all records into memory; it never extracts archived paths.
- Extraction uses PyMuPDF get_text("text", sort=True), page-level text normalization, optional PaddleOCR for pages below a short-text threshold, and sentence/line-based chunking.
- Chunking uses a regex tokenizer and greedy target size/overlap. Heading detection is a line regex plus colon heuristic.
- Retrieval provides FTS5 BM25 ordering and optional vector cosine search as separate paths. No hybrid fusion exists.
- Validation checks path safety, expansion limits, checksums, schema/model references, JSONL references, FTS5, and vector metadata.

## Confirmed problems and root causes

| Area | Confirmed behavior | Root cause / impact |
| --- | --- | --- |
| Chunk structure | Chunks contain flat headings, page range, and position; no section identity or neighbor links. | No section model; paragraphs are split into sentences and bucketed globally, so unrelated sections can share a chunk. |
| Oversized text | Oversized sentence splitting uses whitespace words while accounting in regex tokens; it does not preserve configured token bounds or sentence/paragraph structure. | Token and split units differ; long sections lack explicit parent/child structure. |
| Headings | Any short all-caps/title-like line or colon-ending line can become a heading. | No font, outline, hierarchy, spacing, or confidence analysis; false headings and fragments are likely. |
| Reading order | PyMuPDF plain text with sort=True is the only layout signal. | No block/column ordering, tables, captions, footnotes, headers/footers, or extraction confidence checks. |
| OCR | OCR is triggered only for pages with fewer than 30 non-whitespace characters. | Image-heavy mixed pages are missed; confidence and per-page failure details are not stored. |
| Duplication | Full page text, full chunk text, source-map references, and indexed chunk text are all stored. | No canonical page-span references or compact storage mode. |
| Search | FTS5 supports query and document filter; vectors support a separate semantic endpoint. | No hybrid fusion, section filter, near-duplicate suppression, standard result provenance/ranks, or automatic lexical fallback for incompatible vectors. |
| Manifest/spec | Runtime version is 0.2.0-draft; schema is permissive for several metadata dictionaries and no complete public field/compatibility specification is present. | Readers have no explicit version dispatch or formal compatibility contract. |
| Validation | Validation is strong for the current layout but errors are collapsed into a single failure and warning collection is not populated. | No recoverable diagnostics for OCR, extraction confidence, empty pages, or optional-index absence. |
| Benchmarks | Tests cover unit and API round trips, tampering, OCR adapter, and FTS; no labeled retrieval corpus or benchmark harness exists. | There is no empirical basis for claiming chunking or retrieval improvements. |

## Backward-compatibility risks

- Making new chunk fields required would reject existing 0.2.0-draft records.
- Requiring sections.jsonl, compressed JSONL, OCR metadata, or vector indexes would reject valid lightweight packages.
- Reinterpreting headings, position, checksum_sha256, or the 0.2 manifest version would silently change old meaning.
- Changing source text storage without a versioned reader path could break old package inspection and search.
- Model-specific fields must remain optional extension metadata; standard readers must not require Qwen, PaddleOCR, or a particular vector backend.

## Proposed solutions and affected modules

- Introduce explicit 0.2 and 0.3 manifest readers plus a migration command; preserve 0.2 meaning and files.
- Add 0.3 section and richer chunk records with bounded token splitting, paragraph-aware packing, stable parent and neighbor references, and content hashes.
- Use PyMuPDF blocks/spans, font and outline metadata for conservative heading candidates; record confidence and warnings instead of promoting uncertain fragments.
- Add page-level OCR eligibility using extractable-text density and image coverage; persist engine/version/confidence and failures.
- Keep a readable standard layout; add opt-in compact storage with deduplicated page text blobs/references and compressed JSONL.
- Extend lexical indexing with section metadata and filters; implement documented Reciprocal Rank Fusion when vectors are compatible, with lexical fallback otherwise.
- Expand manifest validation and diagnostic warnings, while keeping optional files optional.
- Add reproducible benchmark fixtures and report measured metrics only when a labeled dataset exists.

Modules likely to change: models.py, chunking.py, extract.py, normalize.py, packaging.py, reader.py, indexing.py, embeddings.py, api.py, reader_cli.py, spec/manifest.schema.json, tests/, README, and architecture/spec documentation.

## Audit boundary

The requested sample .ukf was not available during this audit. The proposed changes target confirmed implementation limitations and should not be represented as measured gains until the benchmark suite has run on documented fixtures.