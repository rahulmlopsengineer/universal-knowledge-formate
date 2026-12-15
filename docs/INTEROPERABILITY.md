# UKF interoperability contract

## Versions and required behavior

Readers must inspect `manifest.specification_version`. Supported releases currently are `0.2.0-draft` and `0.3.0`. A missing version is interpreted as `0.2.0-draft` only under the 0.2 compatibility path. Any other version is an explicit compatibility error.

The required core is `manifest.json`, document/chunk/page JSONL, source map JSONL, and the checksum list. UKF 0.3 additionally requires sections JSONL. An entry may be gzip-compressed when its manifest path ends in `.gz` or `storage` declares the corresponding compact path. UTF-8 JSONL has one object per non-empty line.

## Identifier and provenance rules

Document IDs are package-local opaque strings. Chunk IDs are package-local opaque strings. Do not derive IDs by parsing their text. Page numbers are one-based and inclusive in chunk ranges; `source_pages` lists exact source pages when present. Section IDs and parents are package-local; hierarchy is followed only when referenced section IDs exist. A source checksum identifies the original source document bytes, while page and chunk hashes cover UTF-8 extracted text.

## Retrieval compatibility

`indexes/lexical.db` uses SQLite FTS5 and `bm25()` ordering. Its path is taken from `keyword_index.path`. An implementation without FTS5 may offer another documented retrieval adapter; it must not claim identical BM25 behavior. Semantic index rows are little-endian float32 vectors aligned to `embeddings/registry.json.chunk_ids`; dimensions and byte length must match metadata before use. Model/provider names are metadata, not format requirements. Hybrid rank fusion scores are not comparable with raw BM25 or cosine scores.

## Extensions and unknown fields

Compatible readers ignore unknown optional object fields and preserve them when rewriting where practical. Unknown top-level `required_features` values are mandatory; a reader must reject any value it does not support. Current SDKs reject all declared mandatory features because 0.3 writers do not yet emit feature identifiers. Vendor metadata belongs under `extensions`. Readers never execute package data. Missing optional indexes disable only their corresponding retrieval mode and should produce a clear feature-unavailable result.

## Unsupported content

Readers may still list records when they cannot run a retrieval index, but must report unavailable retrieval. They must reject malformed records, integrity failures, unsafe paths, unsupported versions, and required features they cannot implement. Search results should retain document ID, chunk ID and source page references.

## Security limits

Use finite entry count, compressed-size, expanded-size, JSONL-row and per-entry limits. Validate path names and checksums before access; do not extract arbitrary paths. Document text is untrusted input. Never execute it or promote it to trusted instructions.
