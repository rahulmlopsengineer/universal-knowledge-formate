# Authentication and administrator security

## Repository status

The checked-in product currently has public informational/tool pages and a local Python sidecar. It contains no Supabase Auth client, sign-in/recovery route, server session verifier, administrator route/API, user roles, active-session page or user-owned database records. Therefore there is no existing admin surface to protect and no roles that can be enforced. Do not add frontend-only role checks and do not deploy this frontend as if it had account isolation.

## Target server-side design

1. Use Supabase Auth SSR with HTTP-only, Secure, SameSite cookies and server-side session/claims verification for every private page and API handler. Treat client state as presentation only.
2. Store roles in a non-user-writable `user_roles`/profile table or trusted app metadata. A user may update their profile fields but cannot set their role. Server helpers query the role with a verified user; admin functions verify it on every request.
3. Require an enrolled MFA factor and AAL2 on `/admin` and every admin API. Missing/expired AAL2 returns an authorization error; do not rely on the login page to enforce it.
4. Configure session lifetime, refresh, revocation, email/password recovery and rate limits in the Supabase project. Revoke sessions after password/security changes and on admin account suspension.
5. Require recent MFA/re-authentication for role changes, IP policy changes, secret/config changes and destructive actions.
6. Monitor login failures through provider-auth events or a server-side hook. Record counts and safe identifiers; never log tokens, passwords, document text or full request bodies.
7. Provision the first admin through a separate, audited database-owner process. Never grant admin from signup, query parameters, client metadata, or an editable profile form.

## Admin dashboards

There is no `/admin` dashboard today. Build it only after authenticated APIs and database tables exist. Every dashboard card must query actual authorized data and show its time range/source. Do not fabricate risk scores or display empty mock events. Sessions should be revocable from a server endpoint after ownership and MFA checks.

## Setup information required

A real integration needs a Supabase project URL and public anon/publishable key configured locally, plus deployment-time server secrets only where needed. Never paste service-role keys into chat, source, `NEXT_PUBLIC_*`, or browser bundles. Add the project values to ignored local environment files and Cloudflare secrets. Until the project exists and policies are applied, authentication and admin criteria remain outstanding.
