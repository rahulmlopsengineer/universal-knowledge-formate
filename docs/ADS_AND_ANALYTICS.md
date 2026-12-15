# Advertising, consent and analytics

The AdSense integration and its deployment checklist are documented in [advertising-integration.md](advertising-integration.md). Advertising remains disabled by default and no provider IDs or ad-unit IDs are bundled. No ad request is made unless a valid configured provider, page-specific slot, explicit user preference, and a resolved TCF signal are present. The footer preference is not a CMP; configure a Google-certified CMP where applicable. Conversion, processing, download, preview and actual-file comparison routes have no ad placements.

Analytics is optional and requires separate consent. The current implementation records aggregate counts in memory at the local engine for page views, tool starts, conversion success/failure and comparison use. It accepts only allowlisted event names and format IDs. It does not retain uploaded content, filenames, paths, IP addresses or a persistent visitor identifier. Counts reset when the local service restarts. Returning-visitor measurement, page-performance telemetry and ad-impression reporting are not implemented because they would require additional identifiers or a configured provider. No private file is used to personalize ads.

Visitors can change choices from **Privacy & ad settings** in the footer. Rejecting optional choices stores both categories as denied. The conversion consent checkbox is a separate, per-file action authorizing that file to be sent to the local UKF service. This project does not send files to a hosted cloud converter.

## Site configuration

Set `NEXT_PUBLIC_SITE_URL` to the canonical production origin at build time to enable absolute canonical URLs for generated format and tool pages. Leave it unset for local development. `NEXT_PUBLIC_ADS_ENABLED` defaults to false. The FastAPI service remains loopback-only and uses `UKF_CONVERSION_TTL_SECONDS` to configure temporary conversion expiry (default 3600 seconds).

This configuration is not a deployment recipe for a public service. A hosted deployment would need a separate design for upload consent, authentication, storage access, abuse controls, deletion, monitoring, legal disclosures, provider review and operational limits.
