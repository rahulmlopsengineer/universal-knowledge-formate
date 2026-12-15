# UKF advertising integration

UKF's advertising layer uses a centralized placement manager, a root provider, reusable ad slots, a consent adapter, and a Google AdSense adapter. Provider-specific slot requests live in `components/ads/providers/adsense.ts`; route and environment policy is in `components/ads/AdConfiguration.ts`; the reusable provider and UI are in `components/ads/AdProvider.tsx` and `components/ads/AdControls.tsx`.

## Defaults and consent

Ads are disabled unless `NEXT_PUBLIC_ADS_ENABLED=true`. There are no publisher IDs, ad-unit IDs, CMP configuration, or ad approvals in this repository. A request requires the global flag, a valid `ca-pub-` publisher ID, an enabled allowed placement with a numeric slot ID, an explicit user preference, and a resolved IAB TCF v2 signal from `window.__tcfapi`. Missing or unresolved TCF blocks the AdSense script. The footer preference UI is not a CMP and does not claim regional legal compliance. Configure and independently verify a Google-certified CMP integrated with IAB TCF (or Google's applicable privacy messaging product) before serving ads in regions where Google requires it. Presence of `__tcfapi` alone does not prove CMP certification or legal sufficiency.

UKF requests non-personalized ads only. Google notes that non-personalized ads may still use cookies or similar storage, so use your CMP to handle applicable disclosures and consent. See [Google's CMP requirements](https://support.google.com/adsense/answer/13554116?hl=en), [non-personalized ad guidance](https://support.google.com/adsense/answer/9042142?hl=en), and [responsive ad unit guidance](https://support.google.com/adsense/answer/9183460?hl=en).

## Environment

Copy `env.example` to `.env.local`. Use only publisher and unit identifiers from your AdSense account; never invent IDs. These identifiers are public configuration values, not private credentials. Do not expose private keys through `NEXT_PUBLIC_*`. Next.js embeds these values at build time, so rebuild after changes.

| Variable | Purpose |
| --- | --- |
| `NEXT_PUBLIC_ADS_ENABLED` | Global kill switch; defaults off. |
| `NEXT_PUBLIC_AD_PROVIDER` | Provider; currently `adsense`. |
| `NEXT_PUBLIC_ADSENSE_CLIENT` | Publisher ID (`ca-pub-` plus 16 digits). |
| `NEXT_PUBLIC_ADS_DEBUG` | Shows an explicitly labelled development-only placeholder for a configured placement missing a unit ID. Never renders an ad creative. |
| `NEXT_PUBLIC_AD_SLOT_HOME_CONTENT` | Homepage content slot ID. |
| `NEXT_PUBLIC_AD_SLOT_HOME_LOWER` | Lower homepage slot ID. |
| `NEXT_PUBLIC_AD_SLOT_DOCUMENTATION` | Documentation slot ID. |
| `NEXT_PUBLIC_AD_SLOT_DEVELOPERS` | Developer resources slot ID. |
| `NEXT_PUBLIC_AD_SLOT_EDUCATIONAL` | Format guides and educational articles. |
| `NEXT_PUBLIC_AD_SLOT_COMPARISON` | Editorial format comparison. |
| `NEXT_PUBLIC_AD_SLOT_PRICING` | Optional pricing placement. |
| `NEXT_PUBLIC_AD_PLACEMENT_<NAME>` | Optional per-placement true/false override. |

## Placement policy

Placements are exact route family rules in `components/ads/AdConfiguration.ts`. Home slots are disabled by default; docs, developer resources, format education, and the format comparison placement are enabled by default but still require global activation, IDs, consent, and CMP signal. Pricing is disabled by default. Conversion, document upload, workspace/processing, file comparison, preview and download routes have no placements. Never add slots next to file controls or inside document content.

Per-placement environment override names include `NEXT_PUBLIC_AD_PLACEMENT_LANDING_CONTENT`, `..._LANDING_LOWER`, `..._DOCUMENTATION`, `..._DEVELOPER_RESOURCES`, `..._EDUCATIONAL_CONTENT`, `..._COMPARISON_EDITORIAL`, and `..._PRICING`.

## Runtime, responsive behavior, and events

The official AdSense script is loaded with Next.js `Script` using `lazyOnload`, once, only when an eligible configured slot can render. Slots use Google's responsive auto format and have reserved space. Network failures or unfilled units do not affect UKF processing. Lifecycle events are `ukf-ad-script-loaded`, `ukf-ad-script-failed`, `ukf-ad-consent-updated` (existing preference event), `ukf-ad-placement-rendered` (slot request only; not an impression), and `ukf-ad-unavailable`. Payloads are limited to placement or consent state; no document contents or user IDs are included. Impression/revenue metrics come only from Google's dashboard.

## Deployment checklist

1. Obtain AdSense approval, publisher ID, and real unit IDs.
2. Configure a suitable Google-certified CMP with TCF, and verify certification and region-specific behavior.
3. Set environment variables and review placement overrides; keep private-document routes excluded.
4. Rebuild/redeploy, then verify CMP is initialized before any eligible ad request.
5. Verify opt-out, missing CMP, unresolved TCF, blocked script, missing IDs, unfilled inventory, route navigation, and responsive widths.
6. Confirm `/convert`, `/document-converter`, `/workspace`, `/preview`, `/download`, and `/compare/files` never request or render ads.
7. Disable immediately by setting `NEXT_PUBLIC_ADS_ENABLED=false` and redeploying.

This is an integration layer, not legal advice or a certification of the site's privacy configuration.
