"use client";
import { useEffect, useRef, useState } from "react";
import { usePathname } from "next/navigation";
import { adConfiguration, isPlacementAllowed, type AdPlacement } from "./AdConfiguration";
import { useAdsState } from "./AdProvider";
import { requestAdUnit } from "./providers/adsense";

export function ConsentSettings(){
 const [open,setOpen]=useState(false),[ads,setAds]=useState(false),[analytics,setAnalytics]=useState(false),[saved,setSaved]=useState(false);
 useEffect(()=>{try{setAds(localStorage.getItem(adConfiguration.consentKey)==="granted");setAnalytics(localStorage.getItem("ukf-analytics-consent")==="granted");}catch{}},[]);
 function save(nextAds=ads,nextAnalytics=analytics){try{localStorage.setItem(adConfiguration.consentKey,nextAds?"granted":"denied");localStorage.setItem("ukf-analytics-consent",nextAnalytics?"granted":"denied");}catch{}setAds(nextAds);setAnalytics(nextAnalytics);window.dispatchEvent(new Event("ukf-consent-updated"));window.dispatchEvent(new CustomEvent("ukf-ad-consent-updated",{detail:{status:nextAds?"granted":"denied"}}));setSaved(true);setOpen(false);}
 return <><button className="privacy-settings" onClick={()=>setOpen(true)}>Privacy &amp; ad settings</button>{open&&<div className="consent-backdrop" role="presentation" onClick={()=>setOpen(false)}><section className="consent-dialog panel" role="dialog" aria-modal="true" aria-labelledby="consent-title" onClick={e=>e.stopPropagation()}><h2 id="consent-title">Privacy choices</h2><p className="sub">Optional advertising or usage analytics only run after consent. Uploaded file content is never collected for advertising.</p><label><input type="checkbox" checked={ads} onChange={e=>setAds(e.target.checked)}/> Allow optional non-personalized advertising placements</label><label><input type="checkbox" checked={analytics} onChange={e=>setAnalytics(e.target.checked)}/> Allow anonymous tool-use counts (format/event only)</label><p className="sub">This preference is not a consent management platform. Ads remain blocked without a resolved TCF signal from your configured CMP. Where required, use a Google-certified CMP integrated with IAB TCF.</p><div className="actions"><button className="btn" onClick={()=>save(false,false)}>Reject optional</button><button className="btn btn-primary" onClick={()=>save()}>Save choices</button></div><small>{saved?"Choices saved on this device.":adConfiguration.provider?"Ad requests also require a resolved CMP signal.":"No ad network is configured; content slots remain unfilled."}</small></section></div>}</>
}

export function AdSlot({placement}:{placement:AdPlacement}){
 const pathname=usePathname();
 const {consented,consentReady,scriptLoaded,scriptFailed}=useAdsState();
 const ins=useRef<HTMLModElement|null>(null);
 const [unavailable,setUnavailable]=useState(false);
 const rule=adConfiguration.placement(placement);
 const active=adConfiguration.enabled&&adConfiguration.provider==="adsense"&&!!adConfiguration.client&&rule.enabled&&!!rule.slot&&isPlacementAllowed(placement,pathname);
 useEffect(()=>{
  if(!active||!consented||!consentReady||!scriptLoaded||!ins.current)return;
  const element=ins.current;
  const observer=new MutationObserver(()=>{if(element.getAttribute("data-ad-status")==="unfilled"){setUnavailable(true);window.dispatchEvent(new CustomEvent("ukf-ad-unavailable",{detail:{placement}}));}});
  observer.observe(element,{attributes:true,attributeFilter:["data-ad-status"]});
  const requested=requestAdUnit(element,placement);
  if(requested)setUnavailable(false);else if(element.dataset.ukfRequested!=="true")setUnavailable(true);
  return()=>observer.disconnect();
 },[active,consented,consentReady,scriptLoaded,placement]);
 if(!active){if(process.env.NODE_ENV!=="production"&&adConfiguration.enabled&&adConfiguration.debug&&rule.enabled&&isPlacementAllowed(placement,pathname)&&!rule.slot)return <aside className="adslot" aria-label="Development ad preview">Development preview — no ad request</aside>;return null;}
 if(!consented||!consentReady)return null;
 const noFill=unavailable||scriptFailed;
 return <aside className="adslot" aria-label="Advertisement" aria-busy={!scriptLoaded&&!noFill}><span>Advertisement</span>{noFill?<small>Advertisement unavailable</small>:<ins ref={ins} className="adsbygoogle" style={{display:"block",width:"100%",minHeight:90}} data-ad-client={adConfiguration.client} data-ad-slot={rule.slot} data-ad-format="auto" data-full-width-responsive="true" />}</aside>;
}
