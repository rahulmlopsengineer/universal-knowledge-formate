# Security deployment runbook

## Current state

No production Cloudflare account/zone, domain, Supabase project, database, admin identity, R2 bucket, or deployment secrets are configured in this repository. The Next frontend has an OpenNext Worker build config; the FastAPI engine remains loopback-only. No public API, WAF rule, Access app, RLS migration or dashboard has been provisioned. Do not treat a successful build as a secure deployment.

## Cloudflare setup checklist

1. Add and verify the production domain and enforce HTTPS. Ensure origin access cannot bypass Cloudflare if an origin is later added.
2. Deploy the OpenNext Worker, attach only required bindings, disable `workers_dev` for production if it is not needed, and set exact production environment values.
3. Enable the Cloudflare Free Managed Ruleset. The broader Cloudflare Managed Ruleset and OWASP rules depend on plan. Configure custom rules for sensitive paths and review false positives before blocking.
4. Configure rate limits for login, password recovery, admin APIs and large uploads. Free WAF currently has one rate-limit rule and only Path/Verified Bot expression fields; Pro adds rule count and more fields. Split endpoint rate controls between app/provider and Cloudflare if the plan cannot express them separately.
5. Put `/admin*` behind a deny-by-default Cloudflare Access self-hosted application and allow only the designated admin identity group. Require MFA at the identity provider. Access is defense in depth; application APIs still verify Supabase session, role and MFA.
6. Bot controls differ by plan: evaluate the available Free bot features, and enable Super Bot Fight Mode only where the account plan supports it. Do not claim bot protection until enabled and observed.
7. Review Security Events after test requests and configure notifications supported by the chosen plan. Cloudflare Free Security Events are sampled; do not use them as the sole audit record.
8. For optional R2, use a private bucket, least-privilege credentials, signed short-lived downloads, object ownership checks, malware/content validation and retention/deletion policy. No R2 bucket currently exists.

Current plan matrix sources: [WAF availability](https://developers.cloudflare.com/waf/), [managed rules](https://developers.cloudflare.com/waf/managed-rules/), [rate limiting rules](https://developers.cloudflare.com/waf/rate-limiting-rules/), [Access application setup](https://developers.cloudflare.com/learning-paths/clientless-access/access-application/create-access-app/), and [Zero Trust pricing](https://www.cloudflare.com/plans/zero-trust-services/). Recheck in the account before setup; plan capabilities and product names can change.

## Secrets and environment

Keep `NEXT_PUBLIC_*` values limited to intentionally public frontend configuration. Store Supabase service-role keys, Cloudflare API tokens and R2 credentials as server/deployment secrets with minimum scopes. Rotate leaked credentials immediately. Do not put secrets in Wrangler committed config, logs, source maps, client code, or issue reports. The current project has no such production secret configured.

## Release validation

- Apply database migrations and run RLS tests before deploying private API code.
- Verify auth session, admin MFA, user ownership, IP rules, blocked requests, rate limits, WAF events and Access denial from unauthenticated and normal-user accounts.
- Confirm security events exclude payloads, cookies, JWTs, password reset tokens and document text.
- Test both direct-origin and Cloudflare-ingress paths; reject origin bypass.
- Exercise recovery procedure and rollback to a prior Worker release.
- Re-run dependency audit with registry access and retain test/build artifacts.

## Emergency recovery

Use a separately protected Cloudflare Access break-glass identity. If an IP policy locks out all admins, follow `docs/ip-access-control.md` using a verified database-owner session; do not add a public bypass endpoint. If a credential leaks, revoke sessions/tokens, rotate provider and Cloudflare credentials, inspect Auth/Cloudflare logs, and determine whether stored documents need incident handling. No incident response team/contact path is configured in this repository.
