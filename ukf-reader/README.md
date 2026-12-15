# ukf-reader

Standalone, local-only Python reader for UKF 0.2.0-draft and 0.3.0 packages. It has no dependency on the UKF engine or website.

```powershell
py -m pip install .
```

```python
from ukf import UKFReader

with UKFReader.open("research-library.ukf") as package:
    print(package.get_manifest()["title"])
    for document in package.list_documents():
        print(document["document_id"], document["filename"])
    for result in package.search("machine learning architecture", top_k=5):
        print(result.content, result.source_pages)
```

Use `get_pages`, `get_sections`, `get_chunks`, `get_source_reference`, `get_package_info`, and `validate` for structured access. `search(mode="keyword")` uses SQLite FTS5 when the runtime supports it. `mode="hybrid"` accepts an already computed `query_vector`; no embedding provider is bundled. If vectors are omitted, hybrid mode returns keyword results. Packages without embeddings remain usable. Search results treat extracted text as untrusted data.

The reader verifies listed payload checksums and never extracts archive paths. It enforces entry-count and expanded-size limits. See `../../UKF_SPECIFICATION.md` for field semantics and supported versions.

## Limitations

FTS5 support depends on the local Python SQLite build. Package records are currently materialized in memory after validation. The reader performs no model download or embedding generation. API/MCP access is not needed to read local packages.
