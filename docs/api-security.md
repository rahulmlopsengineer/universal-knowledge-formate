# API security model

## Current API surface

The current public website has no Next.js Route Handlers or Server Actions. Its browser calls the separate local FastAPI service at loopback. That service exposes public catalog/health routes and package, job, search, conversion, comparison and model-management endpoints. Random package IDs identify local files; they are not owner checks or credentials. The local service has no account system.

## Controls now in source

- FastAPI binds to `127.0.0.1:8765` in its module entry point.
- CORS is exact-origin allowlisted, credentials are disabled, and PNA is explicit.
- The in-memory local rate limiter keys only off `request.client.host` and does not trust proxy headers. Request limits are local-process guardrails, not durable abuse controls.
- Upload handlers validate format-specific extension/signature, sizes and processing constraints; UKF ZIP validation bounds archive entry count and expansion.
- Error/status data is local to the engine. Product analytics accepts a small event enum and allowlisted format labels, not filenames or content.

## Required hosted API rules

Any future private Route Handler must verify a Supabase session on the server, validate input with a schema, apply role and ownership checks, use a route-specific rate limit, return safe structured errors, and write a redacted security event. Sensitive database access uses RLS even when server code checks ownership. Service-role credentials stay server-only and are unavailable to clients. Use explicit HTTP methods and reject unexpected content types/origins where appropriate.

Separate scopes: anonymous read-only catalog; authenticated user-owned package operations; administrator security configuration; internal background worker using a narrowly scoped service credential. Workers must not accept a user-controlled role or resource owner ID as authorization evidence.

## Current limitations

There is no hosted API to protect, no Supabase session middleware, no RLS, no durable or distributed rate limiting, no security-event sink, and no user/resource ownership. Do not expose the FastAPI sidecar on a public interface, tunnel, or shared LAN. CORS is not authentication. These requirements need an identity provider, database and deployment topology before they can be implemented and tested honestly.
