# Database schema and migration

The initial migration creates `profiles`, `plans`, `features`, `plan_features`, `subscriptions`, `usage_periods`, `usage_records`, `user_settings`, `user_packages`, and `security_events`, plus private helper functions. `auth.users` remains the identity source. A signup trigger creates a free account profile, settings row, and free subscription. Guest is an entitlement fallback for anonymous calls; premium is seeded inactive with all entitlements disabled until a real grant/payment integration is configured.

Access is protected by RLS. Users can read their own profile, subscription, usage, settings, and package metadata. They cannot write role, subscription, counters, or security events. Admin policies require both the admin role and aal2. Admin UI refuses self-suspension and the database policy also disallows admin self-suspension.

Usage is reserved atomically in `reserve_feature_usage`; unique idempotency keys prevent duplicate counting and mismatched retries are rejected. Limited quotas use a conditional upsert so concurrent requests cannot exceed the configured limit. Finalization only changes the operation status; it does not refund quota. Operations that fail after reservation therefore consume quota. This avoids untrusted clients reclaiming usage.

Migration is staged: apply and inspect in a disposable Supabase project; run RLS tests; configure Auth; create a non-admin account; inspect trigger rows; provision one administrator manually; then deploy application flags disabled, smoke-test, and enable account gates. The migration has no destructive down script. Backups and reviewed forward migrations are the rollback strategy.
