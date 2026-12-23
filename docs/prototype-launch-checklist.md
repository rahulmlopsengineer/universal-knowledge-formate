# Prototype launch checklist

## Build and demonstration

- [x] Run `npm run typecheck`, `npm run build` and `npm run test:ads`.
- [x] Run `npm run cf:build` and review the result. The Windows run used a project-local temporary directory.
- [x] Check the local Worker preview for the homepage and main public routes.
- [ ] Run a clean dependency installation in the deployment environment.
- [ ] Start the local engine using [local engine setup](local-engine-setup.md).
- [ ] Demonstrate PDF conversion, processing progress, package preview and download.
- [ ] Demonstrate format comparison and actual file comparison.
- [ ] Open a shared example from `conformance/fixtures/` with a UKF reader. Fixtures are synthetic.
- [ ] Check desktop and mobile layouts on the intended hosted origin.

## Accounts and deployment

- [ ] Configure a Supabase project and apply the migration in staging.
- [ ] Complete the outstanding account and database verification with an authorized reviewer.
- [ ] Configure the public site origin and Supabase publishable settings in the deployment environment.
- [ ] Keep account features disabled until the project and migration have been verified.
- [ ] Connect the intended repository and branch to Cloudflare Workers Builds.
- [ ] Run the Worker preview and confirm routing and assets on the hosted origin.
- [ ] Record the actual deployed URL and deployment revision after publication.
- [ ] Test the hosted page against the visitor's local engine in supported browsers.

## Portfolio review

- [ ] Describe the prototype and its local processing boundary clearly.
- [ ] Show real demonstrations and synthetic sample files with their origin identified.
- [ ] Explain limitations in conversion fidelity, optional models and account features.
- [ ] Avoid publishing claims about customers, revenue or production usage without evidence.
