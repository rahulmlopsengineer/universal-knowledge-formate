export const adConfiguration={
 enabled:process.env.NEXT_PUBLIC_ADS_ENABLED==="true",
 provider:null as null|"approved-provider",
 placements:["landing-content","landing-lower","educational-content","comparison-editorial","documentation"] as const,
 consentKey:"ukf-ad-consent",
};
