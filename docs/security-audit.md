# UKF security audit and remediation status

Audit date: 2026-12-15. Scope: repository architecture, local FastAPI processing, Next.js frontend, model-loading path, package reader, and Cloudflare deployment configuration. This is an engineering review, not a penetration test or a security certification.

## Findings

| Severity | Area and reproduction | Status / action |
| --- | --- | --- |
| High | Model code trust: prior loader called `SentenceTransformer(..., trust_remote_code=True)`, permitting repository-provided Python code execution on first download. | Fixed in this change: `trust_remote_code=False`, immutable revision pin, SHA-256 verification of the model weights and tokenizer before loading. |
| High | Model download was implicitly triggered by first semantic processing, with no distinct user acknowledgement of the large download or local compute. | Fixed: semantic mode has a separate acknowledgement in both UKF creation paths; API independently rejects semantic requests without consent. Model metadata reports revision, license and weight size. |
| High | Deployed frontend accessing the local loopback API needs browser private-network preflight support and a strict origin allowlist. | Implemented exact-origin CORS/PNA allowlist; must be validated from the final HTTPS origin in target browsers. Do not expose the engine beyond loopback. |
| Medium | Frontend had no explicit CSP and common hardening headers. | Added nonce CSP and X-Content-Type-Options, Referrer-Policy, X-Frame-Options and Permissions-Policy. External Google Ads/font sources are explicitly allowed for current integrations. Review CSP whenever adding a third-party script. |
| Medium | Local API has no user authentication. Any local process can call it; CORS does not prevent non-browser clients from making requests. | Residual risk. Keep the engine loopback-only, install/run only for the local user, and do not port-forward it. A local authentication token is a separate product change. |
| Medium | A public HTTPS site calling `127.0.0.1` depends on browser local-network permission and PNA implementation. | Residual compatibility risk; code has preflight support but only a real browser test on the deployed hostname can establish support. |
| Medium | Semantic download and embedding can consume about 1.2 GB of model storage plus substantial RAM/CPU/GPU. | Consent now discloses approximate weights and local resource use. Cancellation during the Hugging Face download is not implemented. |
| Low | Deployment targets and runtime compatibility change over time. | OpenNext Worker config and preview scripts added. Deploy only after account-authenticated preview and production-origin smoke test. No deployment was performed. |

## Existing protections observed

The local engine binds to loopback by default. The package reader checks archive paths, entry counts/sizes and checksums and reads package members without extracting them. Upload and conversion size limits are enforced. Those controls should remain covered as code evolves.

## Reproduction and verification

- `pytest ukf_engine/tests`: covers local API and processing behavior, including allowlisted and rejected private-network CORS preflights.
- `npm run typecheck`, `npm run build`, `npm run cf:build`, and `npm run cf:preview`: validate frontend and Worker build/runtime packaging.
- `npm audit`: check dependency advisory state at implementation time; repeat before each release.
- Manual release test: use the deployed HTTPS origin and the user's target browsers to grant/deny local network permission, verify allowed-origin success and disallowed-origin failure, then process a disposable PDF entirely through loopback.

## Limitations

No public deployment, live browser PNA test, penetration test, or independent model-embedding parity test was performed. The repository does not include an ONNX/browser embedding implementation; the community ONNX artifact is not claimed as drop-in compatible. The service has no account isolation or multi-user cloud backend. Cloudflare is only the frontend runtime in this design.
