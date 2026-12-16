# Admin dashboard

`/admin` is restricted to an active `profiles.role=admin` account with an aal2 claim. It displays database-derived summary counts and provides plan-feature policy edits and user account suspension/reactivation. RLS and SQL grants remain in force even if a UI action is bypassed. Admins cannot modify their own account status through the dashboard or RLS policy.

First-admin bootstrap is a database-owner action documented in `supabase-setup.md`. Premium remains unavailable until explicitly enabled and a subscription grant mechanism is configured. No billing, payment processing, global package moderation, or security-event ingestion is implemented. Do not interpret empty security event data as zero security incidents.
