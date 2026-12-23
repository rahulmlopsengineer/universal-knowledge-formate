# Deployment status

## Reference

The starting revision for this preparation is `e2613e9`. UKF is a local-first prototype with a Next.js interface, an OpenNext Cloudflare adapter and a separate Python FastAPI engine. The Worker serves the web application. Document processing runs on the visitor's computer.

## Current status

- Next.js TypeScript and production build were verified in the preceding account integration work. See the verification record below for this preparation.
- Cloudflare configuration targets the OpenNext Worker entrypoint and its asset binding. The Worker build result is recorded below.
- Supabase integration and a migration are present. A live Supabase project and authentication have not been verified in this environment.
- No public deployment has been confirmed. No live URL is available.

## Verification record

The TypeScript check and all four advertising configuration tests passed. The OpenNext build completed, including the Next.js production build and Worker bundle. On Windows, the build needed `TEMP` and `TMP` set to the project-local `.codex-tmp` directory because the default temporary path failed during configuration loading.

A local Wrangler preview returned HTTP 200 for the homepage, converter, document converter, comparison, documentation, developers and pricing pages. The preview used a project-local configuration directory after the default location was denied. Wrangler could not fetch its optional request metadata in this environment and used its fallback.

Selected Python processing and reader conformance tests passed, with 25 cases selected. The TypeScript reader build and three selected conformance cases passed. One TypeScript case was skipped by the selection. The complete Python suite and account/database checks remain outstanding. The earlier full Python run reported one failing rate-limit test. Security testing was outside the work completed for this report.

## Publishing

Connect the repository and intended branch in Cloudflare Workers Builds. Use `npm ci` for installation, `npm run cf:build` for the build, and the Cloudflare deployment step for the generated Worker. Set `NEXT_PUBLIC_SITE_URL` to the intended HTTPS origin at build time. Public Supabase settings are described in [Supabase setup](supabase-setup.md). Keep account features off until the staging project is verified. See [Cloudflare deployment](cloudflare-deployment.md) for the existing deployment workflow.

After publication, confirm the actual URL, navigation, assets and local engine connection in a browser. The hosted site cannot run the Python engine on a visitor's computer automatically. Cloudflare account authorization and live deployment verification remain outstanding.

### GitHub integration

In Cloudflare Workers & Pages, connect the GitHub repository through Workers Builds. Select the production branch and use `ukf-web` as the Worker name to match `wrangler.jsonc`. Set the root directory to the repository root, the build command to `npm run cf:build` and the deploy command to `npx wrangler deploy`. Workers Builds installs dependencies using the repository lockfile. Set the public build variables for the intended site origin and account configuration before building. Review the build result before sharing the generated URL.

Cloudflare documents the repository connection and command settings in its [Workers Builds configuration guide](https://developers.cloudflare.com/workers/ci-cd/builds/configuration/). Connecting GitHub and deploying require access to the intended Cloudflare account and repository.
