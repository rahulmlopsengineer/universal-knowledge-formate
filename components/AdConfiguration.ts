export const adConfiguration = {
  enabled: process.env.NEXT_PUBLIC_ADS_ENABLED !== "false",
  placements: ["landing-content", "documentation", "educational-content"] as const,
  provider: null as null | "approved-provider",
};
