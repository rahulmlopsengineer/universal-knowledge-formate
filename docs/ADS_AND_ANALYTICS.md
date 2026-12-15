# Advertising, consent and analytics

The frontend includes clearly labelled, reserved editorial ad slots on the landing page and format education pages. Slots are hidden unless `NEXT_PUBLIC_ADS_ENABLED=true` and the visitor grants optional ad consent. No advertising provider or credentials are included in this repository; with the current `provider: null` configuration, no third-party ad request is made and eligible slots remain unfilled. Conversion, processing, download and private file-comparison controls have no ad slot. To activate a provider, implement and review a provider adapter, configure its credentials on the provider side, and verify consent, layout stability and privacy behavior before enabling the flag.

Analytics is optional and requires separate consent. The current implementation records aggregate counts in memory at the local engine for page views, tool starts, conversion success/failure and comparison use. It accepts only allowlisted event names and format IDs. It does not retain uploaded content, filenames, paths, IP addresses or a persistent visitor identifier. Counts reset when the local service restarts. Returning-visitor measurement, page-performance telemetry and ad-impression reporting are not implemented because they would require additional identifiers or a configured provider. No private file is used to personalize ads.

Visitors can change choices from **Privacy & ad settings** in the footer. Rejecting optional choices stores both categories as denied. The conversion consent checkbox is a separate, per-file action authorizing that file to be sent to the local UKF service. This project does not send files to a hosted cloud converter.

## Site configuration

Set `NEXT_PUBLIC_SITE_URL` to the canonical production origin at build time to enable absolute canonical URLs for generated format and tool pages. Leave it unset for local development. `NEXT_PUBLIC_ADS_ENABLED` defaults to false. The FastAPI service remains loopback-only and uses `UKF_CONVERSION_TTL_SECONDS` to configure temporary conversion expiry (default 3600 seconds).

This configuration is not a deployment recipe for a public service. A hosted deployment would need a separate design for upload consent, authentication, storage access, abuse controls, deletion, monitoring, legal disclosures, provider review and operational limits.
