# Feature permissions

`get_user_entitlements()` returns the active plan and feature policy from `plans`, `subscriptions`, `features`, and `plan_features`. `canUseFeature`, `getFeatureLimit`, `getRemainingQuota`, `checkQuota`, `reserveUsage`, and `recordUsage` in `lib/permissions` are typed application helpers. The database RPC is authoritative for gated requests.

Feature catalog includes PDF conversion, file comparison, UKF generation, semantic search, local AI, advanced conversion/search, PDF compression and cloud storage. Features marked `implemented=false` are forced unavailable even if a plan row is accidentally enabled. Compression and cloud storage are explicitly disabled because their service adapters/storage do not exist. Premium stays inactive until an administrator enables a plan and grants a subscription through a reviewed operation; there is no payment integration.

The current frontend enforces UKF generation quotas when `NEXT_PUBLIC_ACCOUNT_FEATURES_ENABLED=true`. Other catalog entries are policy-ready, but their UI operations are not yet connected to quota reservation. Local software is controlled by the device owner, so client-side/local-engine limits cannot provide tamper-proof SaaS enforcement. For server-enforced product quotas, processing would need to run in a trusted service, which is out of scope and requires explicit consent for cloud processing.
