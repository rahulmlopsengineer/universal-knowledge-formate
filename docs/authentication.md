# Authentication

UKF uses Supabase Auth with `@supabase/ssr` cookie-backed browser/server clients. `middleware.ts` refreshes claims and cookies; server pages and API routes independently verify claims with `getClaims()` and load the server-managed profile. Middleware refresh is not the authorization boundary.

Routes: `/register`, `/login`, `/forgot-password`, `/auth/callback`, `/dashboard/settings`. Passwords are handled by Supabase Auth. The application enforces a 12-character minimum on registration and uses a generic reset response to reduce account enumeration. OAuth is optional and requires provider setup in Supabase.

Roles are stored in `profiles.role`, never accepted from user metadata. Admin routes require an active admin profile and `aal2`; enroll TOTP at dashboard settings, verify it, then start a fresh session before visiting `/admin`. Session termination uses global sign-out. Suspended users fail closed in protected server routes.

Manual checks: register, confirm email if enabled, sign in/out, request a reset, update password, enroll and verify TOTP, check anonymous access to a private route, suspend a test user, and verify their session no longer reaches account APIs. A live Supabase project is required; this repository does not include credentials.
