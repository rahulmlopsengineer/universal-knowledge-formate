import { ENGINE_URL } from "./client";

const allowed=new Set(["page_view","tool_start","conversion_complete","conversion_failure","format_comparison","file_comparison"]);
export function recordProductEvent(name:string,attributes:Record<string,string>={}){
  if(typeof window==="undefined"||!allowed.has(name))return;
  try{if(localStorage.getItem("ukf-analytics-consent")!=="granted")return;}catch{return;}
  const safe=Object.fromEntries(Object.entries(attributes).filter(([key,value])=>["format","formats"].includes(key)&&typeof value==="string").map(([key,value])=>[key,String(value).slice(0,80)]));
  void fetch(`${ENGINE_URL}/api/v1/analytics/events`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({event:name,attributes:safe})}).catch(()=>{});
}
