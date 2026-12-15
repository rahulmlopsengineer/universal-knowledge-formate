# Phase 4 ecosystem audit and implementation boundary

## Source audit before implementation

- Format contract: UKF 0.3.0 in `UKF_SPECIFICATION.md`; the previous compatibility path is 0.2.0-draft and explicit migration lives in `ukf_engine/migration.py`.
- Writer: `ukf_engine/packaging.py` writes standard and compact ZIP/JSONL packages, SQLite FTS5, optional vectors, inventory and checksums.
- Schema: `ukf_engine/spec/manifest.schema.json`, generated from Pydantic models in `ukf_engine/models.py`.
- Processing: structural chunking, section hierarchy, provenance, hybrid retrieval, validation and bounded archive paths are in `ukf_engine`.
- Existing independent-reader foundation: `ukf_engine/reader.py` is used by the local UI/API and reads packages without a web request.
- Existing tests: `ukf_engine/tests/test_engine.py` covers package generation, migration, retrieval and local API flows. It was extended with `/api/v1` fixture coverage.
- Stable interfaces exposed in this phase: manifest/document/page/section/chunk/source access, package validation, keyword/hybrid retrieval and package summary. Engine internals are not exposed as SDK requirements.

## Compatibility contract

The independent SDKs support UKF 0.2.0-draft and 0.3.0. They validate checksum coverage, paths, JSONL, document/page/chunk references, archive size and declared inventory. Compact gzip text is decoded with expansion limits. Unknown optional fields are tolerated. Unknown format versions and non-empty `required_features` are compatibility errors. Optional missing vectors do not prevent opening or keyword retrieval.

Shared synthetic fixtures under `conformance/fixtures` are read by both SDK suites; the local engine API also reads the 0.3 fixture. The Python reader uses local SQLite FTS5 where available. The TypeScript SDK does not run SQLite in browsers: it provides a documented token-match fallback and accepts no implied FTS5 equivalence.

## Deployment and verification limits

- `ukf-reader` and `@ukf/reader` are source packages only; no registry publish was performed.
- The MCP package is optional and uses the official Python MCP SDK. The dependency is not installed in the base project environment, so the stdio server itself was not launched in this audit. Its allowed-directory path policy has unit coverage.
- `/api/v1` is a local integration API on the existing loopback-only server. It is not a deployed cloud API. Authentication, public rate limiting, hosted-resource auth, usage monitoring and deployment testing remain deployment work; the local service must not be exposed as a public endpoint.
- Python and TypeScript share fixtures for supported versions, source-page results and compact storage. The UKF engine API is tested against the same standard fixture. No external third-party reader certification or large-corpus memory benchmark is claimed.
- The TypeScript SDK buffers bounded ZIP entry data in memory; use Python for larger local packages. Neither SDK fetches models. Semantic and hybrid vector queries require a caller-provided vector of compatible dimensions.
