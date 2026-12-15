"use client";
import {useEffect,useState} from "react";
import {adConfiguration} from "./AdConfiguration";

export function ConsentSettings(){
 const [open,setOpen]=useState(false),[ads,setAds]=useState(false),[analytics,setAnalytics]=useState(false),[saved,setSaved]=useState(false);
 useEffect(()=>{try{setAds(localStorage.getItem("ukf-ad-consent")==="granted");setAnalytics(localStorage.getItem("ukf-analytics-consent")==="granted");}catch{}},[]);
 function save(nextAds=ads,nextAnalytics=analytics){try{localStorage.setItem("ukf-ad-consent",nextAds?"granted":"denied");localStorage.setItem("ukf-analytics-consent",nextAnalytics?"granted":"denied");}catch{}setAds(nextAds);setAnalytics(nextAnalytics);window.dispatchEvent(new Event("ukf-consent-updated"));setSaved(true);setOpen(false);}
 return <><button className="privacy-settings" onClick={()=>setOpen(true)}>Privacy &amp; ad settings</button>{open&&<div className="consent-backdrop" role="presentation" onClick={()=>setOpen(false)}><section className="consent-dialog panel" role="dialog" aria-modal="true" aria-labelledby="consent-title" onClick={e=>e.stopPropagation()}><h2 id="consent-title">Privacy choices</h2><p className="sub">Optional advertising or usage analytics only run after consent. Uploaded file content is never collected for advertising.</p><label><input type="checkbox" checked={ads} onChange={e=>setAds(e.target.checked)}/> Allow optional advertising placements</label><label><input type="checkbox" checked={analytics} onChange={e=>setAnalytics(e.target.checked)}/> Allow anonymous tool-use counts (format/event only)</label><div className="actions"><button className="btn" onClick={()=>save(false,false)}>Reject optional</button><button className="btn btn-primary" onClick={()=>save()}>Save choices</button></div><small>{saved?"Choices saved on this device.":adConfiguration.provider?"Configured ad provider will load only after consent.":"No ad network is configured; content slots remain unfilled."}</small></section></div>}</>
}

export function AdSlot({placement}:{placement:string}){
 const [consented,setConsented]=useState(false);
 useEffect(()=>{const update=()=>{try{setConsented(localStorage.getItem(adConfiguration.consentKey)==="granted");}catch{setConsented(false)}};update();window.addEventListener("ukf-consent-updated",update);return()=>window.removeEventListener("ukf-consent-updated",update)},[]);
 if(!adConfiguration.enabled||!consented||!adConfiguration.placements.includes(placement as typeof adConfiguration.placements[number]))return null;
 return <aside className="adslot" aria-label="Advertisement"><span>Advertisement</span><small>{adConfiguration.provider?"Sponsored placement":"Ad provider not configured"}</small></aside>;
}
