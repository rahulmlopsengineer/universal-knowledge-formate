import type { AdPlacement } from "../AdConfiguration";

declare global {
  interface Window {
    adsbygoogle?: unknown[] & { requestNonPersonalizedAds?: number };
  }
}

export function requestAdUnit(element: HTMLElement, placement: AdPlacement) {
  if (element.dataset.ukfRequested === "true") return false;
  try {
    window.adsbygoogle = window.adsbygoogle || [];
    // UKF only requests non-personalized ads in this integration.
    window.adsbygoogle.requestNonPersonalizedAds = 1;
    element.dataset.ukfRequested = "true";
    window.adsbygoogle.push({});
    window.dispatchEvent(new CustomEvent("ukf-ad-placement-rendered", { detail: { placement } }));
    return true;
  } catch {
    delete element.dataset.ukfRequested;
    window.dispatchEvent(new CustomEvent("ukf-ad-unavailable", { detail: { placement } }));
    return false;
  }
}
