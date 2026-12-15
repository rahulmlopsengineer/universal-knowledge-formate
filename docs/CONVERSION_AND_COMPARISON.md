# Conversion and comparison

Phase 5 adds local document adapters to the existing FastAPI engine. The service listens on loopback (`127.0.0.1:8765`); it is not a hosted conversion API. Conversion uploads are held in memory while processing. Generated results are stored under `UKF_DATA_DIR/conversion-results` (or the default temporary data directory) until deletion or expiry. `UKF_CONVERSION_TTL_SECONDS` controls expiry and defaults to one hour.

## Supported conversion paths

| Source | Targets | Notes |
| --- | --- | --- |
| PDF | TXT, Markdown, HTML, DOCX, PNG, JPG, UKF | Text extraction uses PyMuPDF. PNG/JPG pages are returned in a ZIP. PDF input is capped at 10 MiB and page count follows the engine limit. Image export is capped at 120 million planned pixels. |
| UKF | TXT, Markdown, HTML, JSON, PDF | Package input is validated first. PDF is reconstructed from stored text; source page references are retained as text. JSON includes records and metadata, not raw index bytes. |
| DOCX | TXT, Markdown, PDF | Paragraphs, heading labels and basic tables are extracted. Page layout, images and advanced Word features are not reproduced. |
| TXT | PDF | Produces a paginated, readable reconstruction. |
| Markdown | HTML | A safe subset of headings, paragraphs and unordered lists is rendered; raw HTML is escaped. |
| HTML | Markdown | A conservative subset preserves headings, lists and basic emphasis; scripts, styles and embedded active content are discarded. |

Each conversion registry row reports its label, limitations, required dependencies, resource notes and maximum input size. CSV export is intentionally unavailable: UKF chunks do not prove that arbitrary prose is tabular data. OCR and semantic embeddings are available only on the PDF-to-UKF path and use the existing engine options.

## API

All routes use the `/api/v1` prefix. OpenAPI is available locally at `http://127.0.0.1:8765/api/docs`.

| Method and path | Purpose |
| --- | --- |
| `GET /api/v1/conversions/supported` | Adapter registry and constraints |
| `POST /api/v1/conversions` | Queue one conversion; multipart fields are `file`, `target_format`, and optional JSON `settings` |
| `GET /api/v1/conversions/{job_id}` | Current status and actual completed processing stages |
| `GET /api/v1/conversions/{job_id}/download` | Download completed output |
| `DELETE /api/v1/conversions/{job_id}` | Delete a completed or failed result; active conversion returns 409 |
| `POST /api/v1/comparisons/formats` | Compare two to seven format IDs with an audience focus |
| `POST /api/v1/comparisons/files` | Compare two supported files and return the report |
| `GET /api/v1/comparisons/{comparison_id}` | Comparison status |
| `GET /api/v1/comparisons/{comparison_id}/report` | Comparison report |
| `GET /api/v1/formats` | Format catalog |
| `GET /api/v1/formats/{format_id}` | One format and supported targets |
| `GET /api/v1/formats/{format_id}/conversions` | Source-specific adapters and constraints |

The local v1 middleware limits traffic to 120 requests per minute per client. Individual conversion/comparison inputs are capped at 20 MiB (PDF conversion also follows the engine's 10 MiB PDF cap); request bodies are capped at 100 MiB. IDs are random, downloads do not expose server paths, outputs are automatically pruned on subsequent API activity after their TTL, and users can delete finished outputs. Jobs are in-memory and do not survive a service restart. `DELETE` requests cancellation while queued or processing; the worker stops at the next emitted stage boundary, so a long-running operation cannot be interrupted mid-library call.

## Comparison semantics

The technical matrix describes format capabilities, not a universal ranking or performance score. Actual-file comparison normalizes extracted paragraphs and reports exact matched paragraphs plus changed, missing and added paragraphs. It also reports detectable counts for pages, headings, tables and images where an adapter can measure them, and file-size/filename metadata. Counts may not identify visual fidelity: image counts are references, table extraction may simplify layout, and unavailable counts are shown as unavailable. Similar extracted text does not establish visual or semantic equivalence.

Supported comparison inputs are PDF, DOCX, UKF, TXT, Markdown and HTML. Text previews are capped at 20,000 characters per file. Password-protected PDFs and malformed/unsupported file types are rejected.

## Frontend

Open `/document-converter` for conversions, `/compare/formats` for capability comparisons, `/compare/files` for two-file analysis, and `/format-explorer` or `/formats/{id}` for format guidance. The converter requests explicit consent before sending a chosen file to the local engine. It offers text page separators, PDF page size/orientation, raster DPI, and UKF OCR/chunk/index settings where applicable. Processing stages shown in the UI are emitted by the adapter; the interface does not simulate percentage progress.
