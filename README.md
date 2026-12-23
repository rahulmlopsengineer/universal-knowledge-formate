# UKF — Universal Knowledge Format

## Prototype overview

UKF turns documents into portable, searchable knowledge packages. The web interface guides local conversion, inspection, retrieval and comparison. A separate Python engine performs document processing on the visitor's computer, while the Next.js application can be hosted on Cloudflare Workers.

This is a prototype. Hosted pages require a separately running local engine to process files. Optional OCR and semantic indexing require additional dependencies and resources. Account features require a configured Supabase project. Public deployment has not been confirmed.

## Explore the demonstration

- Open `/convert` to create a package, then use the workspace, preview and download views.
- Open `/document-converter` for supported document conversion paths and `/compare` for comparisons.
- Try the synthetic [standard package](conformance/fixtures/ukf-0.3-standard.ukf) or [compact package](conformance/fixtures/ukf-0.3-compact.ukf) with the reader commands below.
- Read the [architecture](ARCHITECTURE.md), [format specification](UKF_SPECIFICATION.md) and [local engine setup](docs/local-engine-setup.md).
- See [deployment status](docs/deployment-status.md) and the [prototype launch checklist](docs/prototype-launch-checklist.md) for current verification and remaining work.

Local-first PDF processing and ZIP-based `.ukf` packages, with a Next.js frontend and an independent Python reader.

## Run the application

Requirements: Node.js 20+, Python 3.11+, and a local SQLite build with FTS5 (included in standard Python builds).

In PowerShell, from this folder:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
python -m ukf_engine
```

In a second terminal:

```powershell
npm install
npm run dev
```

Open <http://localhost:3000>. The browser calls the processing service on `127.0.0.1:8765`; the service binds only to loopback and permits the local Next.js origins by default. Set `UKF_ALLOWED_ORIGINS` or `NEXT_PUBLIC_UKF_ENGINE_URL` only when deliberately changing this local setup.

The frontend submits PDFs to the local service only after the user checks the local-processing consent box. No cloud API is included. Files are held in memory during processing; the source PDFs are not saved in the package. Generated packages are stored in the OS temporary directory (`%TEMP%\ukf-local-packages` by default) until deleted from the Download page. Set `UKF_DATA_DIR` to change that location.

## Optional integrations

OCR is conditional and runs only on pages detected as having little extractable text. Install PaddleOCR support with `python -m pip install -e ".[ocr]"`. OCR is opt-in in the converter; without these extras, scanned pages are reported and text-based pages continue through the pipeline.

Semantic mode uses Qwen3-Embedding-0.6B locally. Install with `python -m pip install -e ".[semantic]"`. On first use, the model is downloaded from Hugging Face to its local cache; this can require several GB of disk and substantial memory. The archive records the resolved model revision, returned dimensions, normalization, cosine metric, query prompt, and vector-to-chunk IDs. If the model cannot load or the revision cannot be resolved, package generation fails instead of writing incomplete metadata. Lightweight mode remains fully usable without semantic dependencies.

## Processing and package contents

The service validates extension, MIME type, header, size (10 MB per file), page count, corruption, and encryption. PyMuPDF extracts page text and PDF metadata, font/layout hints, and bookmark headings. A deterministic normalizer retains paragraph boundaries and reports repeated headers/footers. Structural chunks use the documented `ukf-regex-v1` tokenizer with defaults of 350 tokens and 50 tokens overlap; the supported target range is 100–500 tokens with up to 100 overlap. Document and chunk records include SHA-256 checksums, section paths, navigation links, and page references.

Each `.ukf` is a ZIP archive containing:

```text
manifest.json
knowledge/documents.jsonl
knowledge/chunks.jsonl
knowledge/pages.jsonl
knowledge/sections.jsonl          # UKF 0.3
sources/source-map.jsonl
sources/source-metadata.jsonl     # extraction/OCR provenance
indexes/lexical.db                 # SQLite FTS5
embeddings/registry.json           # semantic mode only
embeddings/vectors.f32             # semantic mode only
integrity/checksums.sha256
```

The JSON Schema is at [`ukf_engine/spec/manifest.schema.json`](ukf_engine/spec/manifest.schema.json). Standard storage keeps readable JSONL; Compact storage gzip-compresses records and stores chunk text once by SHA-256. Summaries and relationships are omitted because the engine does not generate them. `UKFReader` validates the archive without extracting untrusted paths and supports metadata, chunk, source-reference, section-filtered keyword search, and hybrid retrieval with lexical fallback. Existing `0.2.0-draft` packages can be migrated explicitly with `python -m ukf_engine.reader_cli migrate old.ukf migrated.ukf`; migration preserves content and does not invent headings.

## Independent reader and local API

```powershell
python -m ukf_engine.reader_cli validate path\to\library.ukf
python -m ukf_engine.reader_cli inspect path\to\library.ukf
python -m ukf_engine.reader_cli search path\to\library.ukf "quoted phrase" --phrase
```

The service API starts at `http://127.0.0.1:8765`; interactive API docs are available at `http://127.0.0.1:8765/api/docs`. It provides `/api/health`, `/api/jobs`, live job status/cancellation, package preview/search/validation/download, and package deletion.

Architecture details and package invariants are in [`ARCHITECTURE.md`](ARCHITECTURE.md).

## Independent developer SDKs

The repository includes a standalone, standard-library Python reader in `ukf-reader` and a browser/Node TypeScript reader in `ukf-reader-js`. Both are source packages, not yet published to PyPI/npm. Python supports FTS5 keyword search and accepts caller-provided vectors for semantic/hybrid retrieval. TypeScript provides a portable term-match fallback; browser environments do not execute the package's SQLite FTS5 index. Shared 0.2/0.3 interoperability fixtures are in `conformance/fixtures`.

The same local FastAPI service exposes read-only versioned package and retrieval routes under `/api/v1`; OpenAPI is at `/api/docs`. Optional MCP integration is installed with `pip install "./ukf-reader[mcp]"` and requires an explicit `UKF_MCP_ALLOWED_DIRS` allowlist. REST and MCP are optional; neither is a deployed cloud service. See `docs/INTEROPERABILITY.md`, `docs/API_V1.md`, `docs/MCP.md`, and `docs/RELEASES.md` before integrating.

Run the SDK checks with:

```powershell
python -m pytest ukf-reader/tests ukf_engine/tests
cd ukf-reader-js
npm ci
npm run build
npm test
```

## Checks

```powershell
python -m pytest ukf_engine/tests
npm run typecheck
npm run build
```

The Python tests create PDFs in memory and cover extraction, password rejection, scanned-page detection, chunking/provenance, FTS5, package round-trip, tampering, migration, compact storage, and the local API job flow. Run `python benchmarks/run_benchmarks.py` to regenerate the synthetic comparison in `PHASE3_COMPARISON_REPORT.md` and `benchmarks/latest-results.json`; these smoke results are not representative of a production corpus.

## Routes

`/`, `/convert`, `/document-converter`, `/compare`, `/compare/formats`, `/compare/files`, `/format-explorer`, `/formats/{format}`, `/tools/{tool}`, `/learn`, `/learn/{topic}`, `/workspace`, `/preview`, `/download`, `/docs`, `/docs/specification`, `/developers`, `/pricing`, `/privacy`, and `/terms`.

## Document conversion and comparison

Phase 5 adds a local converter, technical format matrix, actual-file comparison, format guides and consent-aware ad/analytics scaffolding. See [conversion limits and API routes](docs/CONVERSION_AND_COMPARISON.md), [consent and monetization configuration](docs/ADS_AND_ANALYTICS.md), and the [versioned API reference](docs/API_V1.md). The AdSense integration is disabled by default. See [advertising setup and consent requirements](docs/advertising-integration.md). Set `NEXT_PUBLIC_SITE_URL` at build time for absolute canonical URLs. Do not enable ads until publisher and unit IDs are configured and an appropriate certified CMP is in place.


Compact packages use deterministic gzip JSONL and a SHA-256-addressed chunk-content store; choose Standard or Compact in Advanced settings. Migrate an existing draft package explicitly with python -m ukf_engine.reader_cli migrate old.ukf migrated.ukf. See UKF_SPECIFICATION.md and PHASE3_AUDIT.md for format and audit details.
