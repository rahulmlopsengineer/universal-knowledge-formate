# Usage quotas

The `usage_periods` row stores an atomic counter per account, feature and period. `usage_records` is the idempotency/audit ledger. `reserve_feature_usage` validates account status, active plan, implemented feature, file-size policy and quota in a single transaction. Daily periods start at the database date; monthly periods start on the first day of the database month. A `none` period is unmetered.

The current UKF creation screen reserves one unit before submitting work to the local engine. A successful job finalizes the record and links validated package metadata to the account. Failed jobs retain the reservation and count against quota. Package bytes and document text remain on the client computer. The account feature flag defaults off; set it to true only after migration and Auth configuration.

No automatic quota reset job is required because each period receives a new counter row. Retention/cleanup for detailed `usage_records` should be added as a reviewed database retention migration before high-volume production use. Local owners can modify/bypass local software, so these records support account UX and policy, not tamper-proof billing.
