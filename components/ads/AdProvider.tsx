"use client";

import Script from "next/script";
import { usePathname } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { adConfiguration, adPlacementConfig, isPlacementAllowed, type AdPlacement } from "./AdConfiguration";

type TcfData = { eventStatus?: string; gdprApplies?: boolean; tcString?: string };
type TcfApi = (command: string, version: number, callback: (data: TcfData | undefined, success: boolean) => void) => void;
declare global { interface Window { __tcfapi?: TcfApi; } }
type AdsState = { consented: boolean; consentReady: boolean; scriptLoaded: boolean; scriptFailed: boolean };
const AdsContext = createContext<AdsState>({ consented: false, consentReady: false, scriptLoaded: false, scriptFailed: false });
export function useAdsState() { return useContext(AdsContext); }

export function AdProvider({ children, nonce }: { children: React.ReactNode; nonce?: string }) {
  const pathname = usePathname();
  const [consented, setConsented] = useState(false);
  const [consentReady, setConsentReady] = useState(false);
  const [scriptLoaded, setScriptLoaded] = useState(false);
  const [scriptFailed, setScriptFailed] = useState(false);

  useEffect(() => {
    const read = () => { try { setConsented(localStorage.getItem(adConfiguration.consentKey) === "granted"); } catch { setConsented(false); } };
    read();
    window.addEventListener("ukf-consent-updated", read);
    return () => window.removeEventListener("ukf-consent-updated", read);
  }, []);

  useEffect(() => {
    setConsentReady(false);
    if (!consented) return;
    let active = true;
    let registered = false;
    let timer: ReturnType<typeof setInterval> | undefined;
    const register = () => {
      if (!window.__tcfapi || registered) return;
      registered = true;
      if (timer) clearInterval(timer);
      try {
        window.__tcfapi("addEventListener", 2, (data, success) => {
          if (!active) return;
          const statusResolved = !!data && ["tcloaded", "useractioncomplete"].includes(data.eventStatus ?? "");
          setConsentReady(!!success && statusResolved && (data?.gdprApplies === false || !!data?.tcString));
        });
      } catch { setConsentReady(false); }
    };
    register();
    if (!registered) timer = setInterval(register, 250);
    return () => { active = false; if (timer) clearInterval(timer); };
  }, [consented]);

  const eligible = (Object.keys(adPlacementConfig) as AdPlacement[]).some((placement) => {
    const rule = adConfiguration.placement(placement);
    return rule.enabled && !!rule.slot && isPlacementAllowed(placement, pathname);
  });
  const canLoad = adConfiguration.enabled && adConfiguration.provider === "adsense" && !!adConfiguration.client && consented && consentReady && eligible && !scriptFailed;
  const context = useMemo(() => ({ consented, consentReady, scriptLoaded, scriptFailed }), [consented, consentReady, scriptLoaded, scriptFailed]);
  return <AdsContext.Provider value={context}>
    {canLoad && <Script id="ukf-adsense" nonce={nonce} async strategy="lazyOnload" crossOrigin="anonymous" src={`https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=${adConfiguration.client}`} onLoad={() => { setScriptLoaded(true); window.dispatchEvent(new Event("ukf-ad-script-loaded")); }} onError={() => { setScriptFailed(true); window.dispatchEvent(new Event("ukf-ad-script-failed")); }} />}
    {children}
  </AdsContext.Provider>;
}
