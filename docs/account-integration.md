# Account integration delivery checklist

1. Schema proposal: profiles, plans/features/plan_features, subscriptions, usage periods/records, settings, local-package metadata and security-event table. See `database-schema.md`.
2. Migration: one staged SQL migration; no destructive rollback; disable app gates and use reviewed forward migration for rollback.
3. Authentication: email/password, optional Google OAuth, password reset/change, sign out and optional TOTP.
4. Authorization: server-side claims/profile validation; roles and premium grants are server-managed; admin requires MFA.
5. Permissions: central plan/feature RPC and typed helpers; unimplemented features remain disabled.
6. Quotas: transactional idempotent reservations; UKF generation UI is connected; failed reservations count. Local processing cannot be protected against owner modification.
7. User dashboard: plan, quota, activity, local package metadata and security settings.
8. Admin dashboard: summary, policy editor and account status controls with MFA/RLS enforcement.
9. Security: RLS on every account table; no service key in client; local document contents and model weights are not uploaded.
10. Tests: see `supabase/tests/`; run existing frontend and Python suites. Live Auth/OAuth/admin smoke testing requires a configured Supabase project.
11. Documentation: setup, auth, schema, feature policy, quotas and dashboards described in sibling docs.
12. Deployment: configure only URL/publishable key/feature flag; stage first; enable gates after live smoke checks.
13. Release: commit after checks. Current integration does not include billing, compression, cloud storage or trusted remote processing.
