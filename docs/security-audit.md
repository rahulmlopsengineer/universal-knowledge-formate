# UKF security audit

**Assessment date:** 2026-12-16

**Scope:** checked-in Next.js frontend, FastAPI local engine, package reader/writer, model loader, deployment configuration and repository environment templates. This is a source review, not a penetration test or a claim of complete security.

## Architecture and trust boundaries

The Next.js app is a frontend. It has no Next route handlers, server actions, login/session flow, admin routes, or user-facing backend. The Python FastAPI engine runs separately on the same machine and binds to `127.0.0.1:8765`; packages, job state and analytics are local/in-memory. There is no Supabase dependency, schema, migration, PostgreSQL database, RLS policy, account or package owner. There is no multi-user hosted processing service. Thus user-level authorization, admin RBAC, MFA enforcement, revocation, IP rules, and database-backed security dashboards are not implemented in this codebase.

## Findings by severity

### Critical

None identified in the reviewed source. This is not a claim that no critical vulnerability exists; no deployment, credentials, live service or penetration test was available.

### High

| Finding | Evidence / impact | Status |
| --- | --- | --- |
| No identity or ownership boundary for a hosted service | Local random package IDs are possession handles, not user ownership. Anyone able to call the local API can read, download or delete packages in that engine's data directory. Publishing the Python service or exposing it on a LAN would create cross-user data access. | Keep engine loopback-only. Do not publish it. A real account service and per-user data store are prerequisites for hosted packages. |
| No server-side admin boundary | There are no admin pages or APIs, nor a source of trusted roles. UI checks could not provide authorization if added alone. | No admin access has been implemented. Add server verified Supabase Auth and server controlled roles before creating admin routes. |
| Local engine APIs do not require authentication | The service is intentionally local and accepts requests from local processes. CORS and PNA constrain browsers but do not authenticate callers. | Documented residual risk; loopback binding and exact origin allowlists are containment measures, not authentication. |

### Medium

| Finding | Evidence / impact | Status |
| --- | --- | --- |
| In-memory API throttling previously covered only `/api/v1/` | Legacy `/api/*` routes did not share the request limiter. | Fixed in this revision: all `/api/` routes now have a per-socket-peer in-memory limit and declared-body limit. It is not durable or distributed. |
| No trusted proxy or IP policy service | No IP allowlist/blocklist, CIDR evaluator, admin IP policy table or forwarded-header trust configuration exists. | Not implemented. The only client address used by local throttling is the direct socket peer; `X-Forwarded-For` is ignored. |
| No persistent security event log | Analytics are allowlisted aggregates in memory and intentionally discard IP, filenames and document text. There is no event table or admin audit UI. | Not implemented. Do not present analytics counters as security telemetry. |
| Production edge defenses are not provisioned | Wrangler config does not configure WAF, rate-limit rules, Access, DNS, custom host, or HTTPS enforcement. Account plan and zone are unknown. | Configuration is an operator task described in `docs/security-deployment.md`; no Cloudflare account changes were made. |
| Public website to loopback API behavior is browser dependent | PNA preflight accepts exact configured origins, but target-browser local-network permission still needs a real deployed-origin check. | Retain as a deployment gate. |

### Low

| Finding | Evidence / impact | Status |
| --- | --- | --- |
| Local process state and rate-limit counters reset on restart | Limits and job status are not durable across processes/restarts. | Expected local-only behavior; not suitable as a multi-worker SaaS backend. |
| `workers_dev` remains enabled in Wrangler config | The generated `workers.dev` hostname may be reachable if deployed. | Disable it or protect it with Cloudflare Access when deploying a private admin app; no admin app exists currently. |

## Existing protections observed

- The engine launch command binds to loopback, not all interfaces.
- CORS origins are exact strings, credentials are disabled, and PNA preflight is enabled for the local-web workflow.
- API request limits use the socket peer and ignore forwarded headers. File validators check PDF extension, size and a PDF signature marker; PDF parsing enforces page limits.
- UKF ZIP reading does not extract archive paths; package validation rejects duplicate/unsafe names and limits entry count and expanded sizes. Gzip payload expansion is bounded.
- The semantic model loader pins a revision, verifies SHA-256 for the principal weights and tokenizer, and sets `trust_remote_code=False`.
- CSP and common browser security headers are configured. External Ads/font origins are allowed for existing product features.
- No Supabase service role key or other backend secret was found in the frontend environment templates. `NEXT_PUBLIC_*` variables are public by design.

## Verification

- Automated tests cover local processing, package validation, PNA origin allow/deny, explicit model consent, and API rate limits. Latest run: 36 passed, 1 skipped before this audit revision; rerun the test suite after this change.
- Frontend type checking, production build, OpenNext build and ad configuration tests passed in the preceding commit.
- Wrangler preview started, but a local HTTP request could not be completed in the managed shell. Deployment/browser tests remain outstanding.
- npm advisory lookup could not reach the npm registry in the preceding run; repeat `npm audit` with network access before release.

## Required follow-up before a hosted multi-user launch

1. Provision a Supabase project (or an explicitly chosen identity/database provider) and configure server-only credentials in the deployment environment.
2. Add Auth SSR session verification, role checks, MFA policy and session lifecycle, plus migration-managed tables and tested RLS.
3. Create API routes that verify session, role and ownership; do not expose the local FastAPI API as the hosted backend.
4. Deploy and test trusted edge-IP handling and the database-backed IP policies with real proxy headers.
5. Configure Cloudflare WAF/Access/rate-limit rules for the actual zone and plan; verify every rule in Security Events.
6. Run PostgreSQL/RLS integration tests, auth/MFA tests, abuse tests and deployed-origin browser tests.
