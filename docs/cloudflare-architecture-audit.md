# UKF Cloudflare and Local AI Architecture Audit

**Audit baseline:** commit `2d3ce92`, before deployment/security changes. This report records repository inspection and baseline checks; it is not a security certification.

## Existing architecture

| Area | Current implementation | Deployment implication |
|---|---|---|
| Frontend | Next.js 15.5 App Router, React 19, TypeScript. No Next route handlers or server actions were found. Some dynamic routes are server-rendered; `next build` succeeds. | Cloudflare Workers is the compatible full-Next target. Cloudflare documents OpenNext for existing Next apps and recommends vinext for new/migrated apps; vinext is currently beta. Avoid assuming the Python service is part of the Next deployment. |
| Processing API | Independent Python 3.11+ FastAPI + Uvicorn service (`ukf_engine.api`), normally bound to `127.0.0.1:8765`. It exposes health, PDF jobs, package preview/validation/search/download/deletion, conversions, comparisons, and limited analytics. | A Cloudflare Worker cannot run this conventional Python/PyMuPDF/PyTorch/FastAPI service unchanged. It is presently a user-operated local service, not a cloud API. |
| PDF and conversion | PyMuPDF extracts PDF pages; optional PaddleOCR handles scanned pages; conversion adapters support documented formats. Inputs are held in process memory during jobs. PDF upload is limited to 10 MiB/file, three files/job and 2,000 pages/file. Other conversion/comparison inputs have 20 MiB per-file limits. | CPU/document work stays outside Workers. Current processing is local Python, not browser execution. |
| Chunking and keyword search | Python structural/sentence chunking; SQLite FTS5 index; parameterized search queries. | The implementation depends on native Python/SQLite features and should not be moved into Workers. Browser processing would require a separate implementation and compatibility testing. |
| UKF packages | ZIP-based package with Pydantic manifest, JSONL records, source checksums, optional FTS5 and vectors. Reader checks duplicate/unsafe paths, entry count, expanded-size and per-entry limits; validates checksums and never extracts archive entries. | Strong existing package invariants can be reused. Do not execute package contents. Continue testing malformed ZIPs and resource limits. |
| Semantic model | `Qwen/Qwen3-Embedding-0.6B` via `sentence-transformers`/PyTorch and Hugging Face Hub. The first Semantic processing run downloads to the Hugging Face cache, then encodes locally; Lightweight/keyword mode does not require the model. Current loader uses `trust_remote_code=True`, does not pin the initial download to an application-owned revision, and provides no model deletion or per-file SHA-256 verification workflow. | The Worker cannot host this model. Keep inference on the device/local service or use a separately reviewed future service. Explicit download, integrity, deletion and consent controls are still needed. |
| Storage and identity | Packages/conversion outputs go to a temporary local folder (default `%TEMP%/ukf-local-packages`). Job state and aggregate analytics are in process memory. No database, account system, authentication or authorization layer exists. Package storage is capped at 1 GiB; conversion output has TTL cleanup; user packages are deleted through local controls. | Do not publish the FastAPI service as an unauthenticated public API. Cloudflare should serve the frontend only until a separately designed backend exists. |
| Deployment | No Wrangler/OpenNext/vinext, Cloudflare config, Dockerfile, deployment workflow, production env template, or deployment health probe exists. | A Cloudflare deploy can only publish the frontend. Real conversion works only when a compatible local processing service is running; hosted-origin-to-loopback browser access and CORS/Private Network Access require deliberate design and browser testing. |
| Frontend security | React JSX is used; audit search found no `dangerouslySetInnerHTML`, `innerHTML`, `eval`, or server action. No CSP/security response headers are configured in `next.config.ts`. Analytics only sends allowlisted event labels to the local engine. AdSense remains disabled by default and consent gated. | Add carefully scoped security headers and document any external script/model origins before production. Avoid broad CSP wildcards. |
| API security | CORS is an exact origin list, defaulting to localhost dev origins, with credentials disabled. It is not authentication. Versioned `/api/v1` has an in-memory 120/minute limit and a 100 MiB declared request limit; legacy endpoints do not share that rate limiter. API is loopback-bound by default. | Preserve loopback binding. Do not treat CORS as authorization or expose this service through a public tunnel. Public API deployment would need authentication, durable rate limiting, abuse protections and retention design. |

## Cloudflare compatibility decision

For this existing Next.js 15.5 App Router application, use a Cloudflare Worker with the OpenNext adapter as the least disruptive initial deployment candidate. Cloudflare currently recommends vinext for new Next deployments, but describes it as beta and says to run its compatibility check before adopting it for an existing production app. Evaluate vinext later in a separate branch after route-by-route validation. Cloudflare Pages is intended here for a static Next export; current dynamic tool routes and the server-rendered app make Workers/OpenNext the safer first candidate.

The Worker serves the Next frontend only. No Python engine, model inference, uploaded PDFs, package bytes, vectors, or document metadata should be sent to Cloudflare. The frontend's default engine URL is loopback; public-domain-to-loopback requests are not considered deployment-ready until CORS, Private Network Access behavior, browser permission prompts, and origin allowlisting are verified. A Worker proxy is not an acceptable shortcut because it would turn local document processing into cloud processing.

Relevant current references:

- [Cloudflare Next.js guidance](https://developers.cloudflare.com/workers/framework-guides/web-apps/nextjs/)
- [Cloudflare OpenNext adapter](https://developers.cloudflare.com/workers/framework-guides/web-apps/opennext/)
- [Cloudflare Pages Next.js guidance](https://developers.cloudflare.com/pages/framework-guides/nextjs/)

## Qwen3-Embedding-0.6B feasibility

The official [Qwen model repository](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B) identifies the model as Apache-2.0, provides safetensors weights, and currently lists approximately 1.21 GB total repository size. The official source demonstrates use with Sentence Transformers/Transformers, which matches the current local Python path. The current Python runtime can use CPU and supported PyTorch accelerators subject to the user's installed runtime and memory; the repository does not measure an application's minimum memory or speed.

A separate [ONNX Community export](https://huggingface.co/onnx-community/Qwen3-Embedding-0.6B-ONNX) documents a Transformers.js feature-extraction path. Its ONNX folder contains several alternatives; listed artifacts include approximately 567 MB for `model_q4f16.onnx`, 614 MB for `model_int8.onnx`, and 2.09 GB for `model.onnx_data`. This indicates a plausible browser/WebGPU and WASM/CPU investigation path, not proof of compatibility with UKF's current pooling, query prompt, normalization, vector dimensions, or package vectors. The ONNX export is community-published and its license/commit/file checksums must be verified before distributing it. An end-to-end parity test on supported browsers/devices is required before advertising browser inference.

## Baseline validation

- Existing Python suite: **34 passed, 1 skipped**. Pytest emitted a cache-write permission warning; assertions passed.
- Existing frontend production build and typecheck passed in the previous committed task. No Cloudflare adapter or Worker compatibility build existed at audit time.

## Readiness summary

The current app is a local-first desktop/web workflow with a publishable Next frontend and a separate local processing sidecar. It is not yet a cloud processing service, browser PDF engine, explicit model manager, or Cloudflare-ready deployment. Production deployment must preserve that boundary, and any online-to-local-engine integration remains a compatibility/security gate rather than an assumed capability.
