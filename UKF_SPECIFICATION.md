# Universal Knowledge Format 0.3.0

Status: versioned project specification  
Format identifier: universal-knowledge-format  
Archive: ZIP-compatible .ukf

## 1. Design guarantees

A UKF package is a portable archive with documented UTF-8 records, explicit page provenance, integrity metadata, and optional retrieval indexes. Opening a standard package does not require an AI model or a network connection. Model and OCR names belong in optional processing metadata; they do not define the format.

Specification 0.3.0 uses new section and chunk metadata while retaining the meaning of existing 0.2.0-draft fields. Readers must inspect manifest.specification_version and must not reinterpret a legacy field based on its name alone.

## 2. Package layouts

### Standard profile

    manifest.json
    knowledge/documents.jsonl
    knowledge/sections.jsonl
    knowledge/chunks.jsonl
    knowledge/pages.jsonl
    sources/source-map.jsonl
    sources/source-metadata.jsonl
    indexes/lexical.db
    embeddings/registry.json          optional
    embeddings/vectors.f32            optional
    integrity/checksums.sha256

Every JSONL file is UTF-8, one JSON object per non-empty line. The ZIP container may use DEFLATE. chunks.jsonl includes materialized content.

### Compact profile

The same logical records are stored as deterministic gzip JSONL entries (*.jsonl.gz). Chunk rows omit materialized content and carry content_ref, which equals content_hash. knowledge/chunk-content.jsonl.gz stores one { "content_hash", "content" } row per distinct chunk body. Page text remains canonical in pages.jsonl.gz. Readers materialize chunk text by resolving the reference. The SQLite index and vector data remain independent binary files.

Compression and deduplication are described in manifest.storage. Readers must honor the declared file paths and the .gz suffix rather than assume standard names.

## 3. Manifest

manifest.json is one UTF-8 JSON object validated against ukf_engine/spec/manifest.schema.json.

Required 0.3 fields:

| Field | Type | Meaning |
| --- | --- | --- |
| ukf_format | string | Must be universal-knowledge-format. |
| specification_version | string | Must be 0.3.0 for new packages. |
| package_id | string | Package identifier. |
| created_at | date-time | UTC creation time. |
| title | string | Human-readable package title. |
| source_documents | array | Document records. |
| processing | object | Mode, OCR flag, chunking and storage profile. |
| chunking | object | Tokenizer and configured target/overlap. |
| keyword_index | object | Optional index path, engine, counts and ranking method. |
| file_inventory | array | Payload path, uncompressed archive-entry byte size, and SHA-256. |
| integrity | object | Checksum algorithm, checksum-list path and inventory count. |

Additional 0.3 manifest fields include package_name, document_count, page_count, chunk_count, storage, extraction, ocr, embeddings, vector_index, extensions, and optional `required_features`. Optional indexes may be absent when the manifest does not declare them. Embedding dimensions and revisions are data, never constants in the format. Readers must reject an unknown value in `required_features`; unknown optional fields should be ignored.

## 4. Records

### Documents

documents.jsonl records document_id, filename, checksum_sha256, file_size, page_count, extraction method and date, title, language, scanned/OCR page numbers, OCR provider/version, warnings, and optional extraction metadata/confidence. The checksum is SHA-256 of the original input PDF bytes.

### Pages

pages.jsonl records document_id, one-based page_number, canonical normalized content, and SHA-256 of its UTF-8 text. 0.3 may add text_source (native, ocr, or mixed), ocr_confidence from the OCR engine when supplied, and page warnings. Empty pages remain records so page numbering stays faithful.

### Sections

sections.jsonl contains section_id, document_id, optional parent_section_id, title, zero-based root or positive hierarchy level, heading_confidence in [0,1], uncertain, and one-based page range. Low-confidence candidates can be recorded with uncertain=true; they must not be used to invent chunk hierarchy.

### Chunks

chunks.jsonl records chunk_id, document_id, materialized content in standard profile (or a content reference in compact), parent_section_id, heading_path, page_start, page_end, source_pages, token_count, document-local chunk_index/legacy position, content_hash, legacy checksum_sha256, previous_chunk_id, next_chunk_id, and chunking_strategy.

content_hash is SHA-256 of UTF-8 chunk content. checksum_sha256 retains its legacy integrity meaning. page_start/page_end are inclusive one-based bounds. Neighbor links are document-local. Overlap is allowed only as configured by the manifest. A reader may display the stored heading path but must not assume every heading candidate is certain.

### Source mapping and metadata

source-map.jsonl maps each document ID and source checksum to one-based source pages. source-metadata.jsonl records extraction method/configuration and OCR provenance. Source mapping does not imply the original PDF is embedded in the package.

## 5. Retrieval indexes

indexes/lexical.db is a SQLite FTS5 index. The current engine records content, chunk/document/section IDs, heading path, and page bounds. Index metadata identifies the engine/schema. SQLite bm25() ordering is lexical ranking; scores from different retrieval systems must not be compared directly.

embeddings/registry.json records model ID, immutable revision, returned dimensions, normalization, distance/similarity metric, vector dtype/path/count, query prompt, and chunk-ID order. vectors.f32 is little-endian float32, row-major, one vector per registered chunk. A reader validates vector length and dimensions before using it.

Hybrid retrieval uses Reciprocal Rank Fusion (RRF), with 1 / (k + rank) contributions and configured k; it records lexical/vector ranks and scores separately. When vectors or a compatible model are unavailable, retrieval falls back to lexical results and reports that mode. Search results include chunk/document IDs and source pages.

## 6. Integrity and compatibility

file_inventory lists every payload except manifest.json and integrity/checksums.sha256. The checksum list covers all payload files plus manifest.json; it does not checksum itself. SHA-256 hashes the exact archived bytes, including compressed JSONL bytes. Readers must verify paths before opening and must apply limits to archive entry count and expanded size.

0.2.0-draft readers/packages retain their original required file set and field meanings. 0.3 readers provide an explicit legacy path. Migration is an explicit operation:

    python -m ukf_engine.reader_cli migrate old.ukf migrated.ukf

Migration preserves legacy chunk bodies and IDs, attaches them to a per-document legacy root section, and does not infer headings absent from the old archive. It writes a new archive and leaves the source untouched. Unknown specification versions are rejected with a clear compatibility error.

## 7. Security and extensions

Readers never extract archive paths to disk. They reject absolute/traversal/duplicate paths, encrypted or malformed ZIPs, excessive file counts, and excessive expanded sizes. Embedded documents and text are untrusted data; packages must never execute scripts or model code. Optional vendor-specific data belongs under declared extensions and must not be required for core reading.

## 8. Current implementation boundaries

The extractor uses PyMuPDF block/font/outline signals and a conservative two-column heuristic. It records warnings when order is heuristic. It does not claim table-cell reconstruction, figure understanding, chart interpretation, or calibrated heading/extraction accuracy. OCR is page-conditional and records engine confidence only when the OCR engine returns it. Benchmark claims require the reproducible benchmark corpus and methodology.
