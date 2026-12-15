# IP access control

## Current implementation status

No IP allowlist/blocklist tables, UI, administrator policy, history view, temporary rules or recovery API exist. The application has no user/admin authentication or PostgreSQL connection, so exposing IP policy endpoints now would create unauthenticated security administration. This document is the deployment design and status record; it does not claim those features are active.

The local FastAPI engine currently rate limits by the direct socket peer. It deliberately ignores `Forwarded`, `X-Forwarded-For`, and `CF-Connecting-IP`. The local engine is not behind a configured reverse proxy and is bound to loopback; trusting those headers here would let a caller forge identity. Exact-origin CORS/PNA is a browser boundary, not IP authorization.

## Required production decision

Before enabling IP controls, choose the only trusted ingress topology: Cloudflare Worker directly, Worker to a private origin, or another proxy. The origin must reject direct Internet traffic so clients cannot bypass the trusted proxy. The adapter must establish a typed trusted-client-IP value from the authenticated/verified ingress context. Never derive it by taking the leftmost or rightmost arbitrary `X-Forwarded-For` value.

IP rules supplement Supabase identity and server-side role checks. They never replace login, MFA or resource ownership. The first administrator must be provisioned out of band by a database owner/service-role deployment process; users must never update their own roles or policies.

## Proposed database contract (not migrated)

- `ip_allowlist`: canonical CIDR, purpose, enabled flag, creator, timestamps, optional expiry.
- `ip_blocklist`: canonical CIDR, reason code, enabled flag, creator, timestamps, optional expiry.
- `ip_access_logs`: request ID, trusted IP, policy result, matching rule ID, route category and timestamp. No document content, bearer token, cookie or query string.
- `security_events`: event code, actor user ID when verified, target category/ID, request ID, safe metadata and timestamp.
- `admin_access_policies`: admin-only allowed CIDRs, enabled flag, change reason, creator, timestamps.

Postgres `inet`/`cidr` values should parse IPv4 and IPv6. Server policy order must be explicit: deny blocklist first; if admin path, apply admin policy; if user allowlist is enabled, require a match; otherwise continue to Auth/RBAC. Expired rules are ignored and asynchronously pruned. RLS must make all these records administrator-readable and mutation-only through privileged server code; no public/anon writes.

## Lockout prevention and recovery

- Do not enable an admin allowlist without at least two independently verified CIDRs or a timed recovery window approved by an existing admin.
- Require recent MFA (AAL2) and reauthentication for policy changes.
- Validate the proposed rules against the current trusted client IP and show an impact preview before commit.
- Commit with an audit event and preserve the prior policy snapshot.
- Recovery: use a separately protected Cloudflare Access break-glass identity, then use a database-owner runbook to disable `admin_access_policies`; rotate any exposed service-role credential. Never expose a public emergency bypass URL.

Dynamic residential IPs are operationally fragile. Prefer identity/MFA and device posture for administrators; update a dynamic CIDR only after verifying the new address through the trusted edge and keep recovery access independent.

## Tests required before enabling

Unit/integration coverage must include IPv4, IPv6, `/32`, `/128`, broader CIDRs, malformed input rejection, expiry, block-vs-allow precedence, admin-only rules, missing/forged forwarding headers, a Cloudflare ingress request, direct-origin bypass rejection, normal user policy mutation denied, and last-admin lockout prevention. These tests are not currently present because no IP service or database exists.
