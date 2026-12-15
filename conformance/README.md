# Shared conformance fixtures

The three small, synthetic `.ukf` fixtures are exercised by both `ukf-reader/tests` and `ukf-reader-js/tests`:

- `ukf-0.2-draft.ukf`: legacy version compatibility.
- `ukf-0.3-standard.ukf`: standard JSONL package.
- `ukf-0.3-compact.ukf`: gzip JSONL and content-addressed chunk text.

The engine's API conformance test also opens the 0.3 standard fixture. Tests check manifest version, validation, documents, pages, chunks, source page preservation, and keyword retrieval where implemented. Negative tests cover checksum tampering, unsupported versions, and unsafe TypeScript ZIP paths. These are fixtures, not a substitute for a public corpus or fuzz testing.
