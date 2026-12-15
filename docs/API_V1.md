# UKF local developer API v1

The versioned routes are part of the loopback-only FastAPI service at `http://127.0.0.1:8765`. They are useful for local integrations and are not a deployed cloud API. Package IDs resolve only inside the configured local `UKF_DATA_DIR`.

## Endpoints

| Method and path | Purpose |
| --- | --- |
| `GET /api/v1/packages/{package_id}` | Package summary |
| `POST /api/v1/packages/validate` | Validate an uploaded `.ukf` (100 MiB request limit) |
| `GET /api/v1/packages/{package_id}/manifest` | Manifest |
| `GET /api/v1/packages/{package_id}/documents?offset=0&limit=100` | Paginated documents |
| `GET /api/v1/packages/{package_id}/documents/{document_id}` | Document and source reference |
| `GET /api/v1/packages/{package_id}/chunks?offset=0&limit=100` | Paginated chunks; supports `document_id`, `section_id` |
| `POST /api/v1/search` | Search selected by `mode` |
| `POST /api/v1/search/keyword` | Keyword search |
| `POST /api/v1/search/semantic` | Semantic search with a caller-supplied `query_vector` |
| `POST /api/v1/search/hybrid` | Hybrid RRF search; falls back to keyword without a compatible vector index |
| `GET /api/v1/conversions/supported` | Supported local conversion adapters |
| `POST /api/v1/conversions` | Queue a local conversion |
| `GET /api/v1/conversions/{job_id}` | Conversion status and actual processing-stage events |
| `GET /api/v1/conversions/{job_id}/download` | Download a completed result |
| `DELETE /api/v1/conversions/{job_id}` | Delete a completed/failed result |
| `POST /api/v1/comparisons/formats` | Compare format capabilities |
| `POST /api/v1/comparisons/files` | Analyze two files and return text/structure differences |
| `GET /api/v1/comparisons/{comparison_id}` | Comparison status |
| `GET /api/v1/comparisons/{comparison_id}/report` | Comparison report |
| `GET /api/v1/formats` | Format catalog |
| `GET /api/v1/formats/{format_id}` | Format details |
| `GET /api/v1/formats/{format_id}/conversions` | Source adapter details and limits |

Search JSON:

```json
{"package_id":"<32 lowercase hex characters>","query":"machine learning","mode":"hybrid","top_k":5,"document_id":null,"section_id":null,"query_vector":null}
```

Errors use FastAPI's structured `detail` object for the versioned routes. `/api/docs` provides the generated OpenAPI page. Pagination limits are capped; local v1 traffic is capped at 120 requests per minute per client, and request bodies at 100 MiB. The local service binds to loopback and does not provide cloud authentication, hosted-resource authorization, usage monitoring, or a deployed service. Do not expose it to a network or claim a public API deployment without adding cloud authentication, hosted-resource authorization, monitoring, and deployment tests.

Conversion caps, temporary result cleanup, adapter limitations and comparison semantics are documented in [CONVERSION_AND_COMPARISON.md](CONVERSION_AND_COMPARISON.md). Consent and analytics behavior are documented in [ADS_AND_ANALYTICS.md](ADS_AND_ANALYTICS.md).
