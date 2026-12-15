export const adPlacementConfig = {
  "landing-content": { env: "NEXT_PUBLIC_AD_SLOT_HOME_CONTENT", routes: ["/"] as const, defaultEnabled: false },
  "landing-lower": { env: "NEXT_PUBLIC_AD_SLOT_HOME_LOWER", routes: ["/"] as const, defaultEnabled: false },
  documentation: { env: "NEXT_PUBLIC_AD_SLOT_DOCUMENTATION", routes: ["/docs", "/docs/specification"] as const, defaultEnabled: true },
  "developer-resources": { env: "NEXT_PUBLIC_AD_SLOT_DEVELOPERS", routes: ["/developers"] as const, defaultEnabled: true },
  "educational-content": { env: "NEXT_PUBLIC_AD_SLOT_EDUCATIONAL", routes: ["/formats", "/learn", "/format-explorer"] as const, defaultEnabled: true },
  "comparison-editorial": { env: "NEXT_PUBLIC_AD_SLOT_COMPARISON", routes: ["/compare/formats"] as const, defaultEnabled: true },
  pricing: { env: "NEXT_PUBLIC_AD_SLOT_PRICING", routes: ["/pricing"] as const, defaultEnabled: false },
} as const;

export type AdPlacement = keyof typeof adPlacementConfig;
export type AdProviderName = "adsense";

const env = (key: string) => process.env[key]?.trim() ?? "";
const boolEnv = (key: string, fallback: boolean) => {
  const value = env(key).toLowerCase();
  return value === "true" ? true : value === "false" ? false : fallback;
};

export const adConfiguration = {
  enabled: env("NEXT_PUBLIC_ADS_ENABLED").toLowerCase() === "true",
  provider: env("NEXT_PUBLIC_AD_PROVIDER") === "adsense" || !env("NEXT_PUBLIC_AD_PROVIDER") ? "adsense" as const : null,
  client: /^ca-pub-\d{16}$/.test(env("NEXT_PUBLIC_ADSENSE_CLIENT")) ? env("NEXT_PUBLIC_ADSENSE_CLIENT") : "",
  debug: boolEnv("NEXT_PUBLIC_ADS_DEBUG", process.env.NODE_ENV !== "production"),
  consentKey: "ukf-ad-consent",
  placement(placement: AdPlacement) {
    const rule = adPlacementConfig[placement];
    const slot = env(rule.env);
    return {
      enabled: boolEnv(`NEXT_PUBLIC_AD_PLACEMENT_${placement.toUpperCase().replaceAll("-", "_")}`, rule.defaultEnabled),
      slot: /^\d+$/.test(slot) ? slot : "",
      routes: rule.routes as readonly string[],
    };
  },
};

export function isPlacementAllowed(placement: AdPlacement, pathname: string) {
  return adConfiguration.placement(placement).routes.some((route) => pathname === route || (route !== "/" && pathname.startsWith(`${route}/`)));
}
