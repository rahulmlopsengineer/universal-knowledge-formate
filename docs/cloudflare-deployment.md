# UKF deployment: Cloudflare frontend, local processing engine

The Next.js app can run on Cloudflare Workers through the OpenNext adapter. The Python FastAPI engine remains a separate process on each user's computer. Cloudflare hosts the UI only; PDFs and packages are not proxied through a Worker.

## Requirements and environment

- Node.js 20.19+ (or 22.12+) and npm.
- Python 3.11+ for the local processing engine.
- A Cloudflare account for preview/deploy. `wrangler login` must be completed on the developer's machine.
- A deployed HTTPS hostname is required before enabling the UI's loopback connection from a public page.

Copy `production.env.example` to `.env.production.local` and set `NEXT_PUBLIC_SITE_URL` to the final HTTPS origin. Public Next variables are embedded at build time. Keep AdSense disabled until its publisher ID, ad slots, consent management platform, and policy setup are verified. No secret belongs in a `NEXT_PUBLIC_*` variable.

## Local development

```powershell
npm ci
Copy-Item env.example .env.local
npm run dev
```

In another terminal, activate the Python environment and run `python -m ukf_engine`. The service binds to loopback by default. To use semantic mode, install the optional `semantic` extra; the pinned Qwen files are downloaded from Hugging Face only after selecting semantic mode and agreeing to the model download/resource notice. The converter shows cache status and lets you remove the pinned model after current jobs finish; removing it means the next semantic job downloads it again.

## Cloudflare preview and deploy

```powershell
npm run cf:build
npm run cf:preview
```

OpenNext starts a local Wrangler preview. Check the page, navigation, CSP console output, and API interactions. A local Worker preview can validate the frontend runtime; it does not reproduce a public-origin browser's permission/CORS behavior against `127.0.0.1`.

After signing in with Wrangler and setting the production environment file:

```powershell
npm run cf:deploy
```

The Worker name is `ukf-web`. Configure the production custom domain in Cloudflare, verify HTTPS, then enable **Always Use HTTPS** in Cloudflare. The supplied Wrangler configuration uses the OpenNext Worker entrypoint, static asset binding, `nodejs_compat`, and the 2026-12-15 compatibility date. Review compatibility when updating Next.js or OpenNext. Cloudflare currently recommends evaluating vinext for new Next.js deployments, but this existing Next 15 project uses the documented OpenNext adapter to avoid a framework migration during this security/deployment phase.

## Local engine access from the deployed site

Set `UKF_ALLOWED_ORIGINS` in the local engine's environment to a comma-separated list of exact UI origins, e.g. `https://ukf.example.com`. Restart the engine. Do not use `*`. The API still binds to `127.0.0.1`; do not expose its port on a LAN or public host. The browser's local-network permission and Private Network Access implementation vary by browser; the owner must grant the prompt if shown. CORS is browser policy, not authentication, so only use this configuration with a UI origin you control. No document data should traverse Cloudflare.

Verify `/api/health`, create a small lightweight package, poll its job status, download it, validate it, then delete it. Test semantic mode separately after accepting its model download. Confirm blocked origins fail their preflight. Test from the actual deployed HTTPS hostname in each supported browser before announcing the feature.

## Rollback

Cloudflare keeps prior Worker deployments. Use the Workers dashboard's deployment history to restore the last known-good version, or pin the frontend git commit and redeploy it. The audit checkpoint preceding this phase is commit `0781234`; this implementation is committed separately after local verification. Keep the Python service local when rolling back the UI.

## Free-tier and limits

Cloudflare plan quotas and request limits can change. Check the current Workers pricing/limits page for the selected account before public launch. This integration intentionally does not send document payloads to a Worker or claim an always-free production capacity.
