# Supabase account integration setup

## Runtime configuration

Copy `env.example` to `.env.local` for local Next.js development. Set `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` (or the legacy anon key), and `NEXT_PUBLIC_ACCOUNT_FEATURES_ENABLED=true` only after applying the migration and configuring Supabase Auth. These browser-visible keys are publishable keys; never put a service-role key in a browser or `NEXT_PUBLIC_*` variable. With the feature flag off, the existing local-only workflow remains available and no quota reservation is attempted.

In Supabase Auth, set the site URL to the deployed UKF origin and add exact callback URLs ending in `/auth/callback`. Configure email confirmation and password policy to match your needs. Google OAuth is optional: configure the provider and callback in Supabase, then set `NEXT_PUBLIC_GOOGLE_AUTH_ENABLED=true`.

## Database setup

Apply `supabase/migrations/20261216000000_accounts_entitlements_quotas.sql` to a staging Supabase project first, then production using the same reviewed SQL. The migration is idempotent for its base schema/seeds but is not a general-purpose down migration. Back up production before applying. Run the SQL tests in `supabase/tests/` with a local Supabase CLI stack, then complete the manual checks in the account docs.

To grant the first administrator, use the Supabase SQL editor as a database owner after the user's account exists: `update public.profiles set role='admin' where id='<verified auth.users UUID>';`. Require MFA enrollment and a fresh aal2 session before admin access. Never grant admin based on signup metadata.

## Cloudflare

Set URL and publishable key as runtime build/deployment variables and set the account feature flag deliberately. Ensure the Supabase origin is allowed by the site's Content Security Policy. Do not configure the local engine URL as a public remote service. The engine and package bytes remain on the user's computer; this integration stores account metadata and quota records only.

## Rollback

Disable account-gated features with `NEXT_PUBLIC_ACCOUNT_FEATURES_ENABLED=false` and redeploy. Auth pages/routes remain present but require valid Supabase configuration. Database rollback should use a reviewed forward migration that removes the integration after exporting any needed metadata; do not drop account tables blindly because auth profiles may be needed for audit or recovery.
