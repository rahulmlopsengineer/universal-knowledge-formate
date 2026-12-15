import { ENGINE_URL } from "./client";

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try { response = await fetch(`${ENGINE_URL}${path}`, init); }
  catch { throw new Error(`Could not connect to the local UKF engine at ${ENGINE_URL}. Start it with: python -m ukf_engine`); }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = body?.detail;
    throw new Error(typeof detail === "string" ? detail : detail?.message || `Request failed (${response.status}).`);
  }
  return response.json() as Promise<T>;
}

export type ConversionStatus = {
  job_id: string; status: "queued" | "processing" | "completed" | "failed" | "cancelled";
  stage: string; result?: { original_filename: string; original_size: number; output_filename: string;
    output_size: number; warnings: string[]; metrics: Record<string, unknown>; download_url: string } | null;
  error?: { message: string } | null;
};

export async function convertFile(file: File, target: string, settings: Record<string, unknown> = {}, onUploadProgress?: (percent: number) => void) {
  const form = new FormData(); form.set("file", file, file.name); form.set("target_format", target);
  form.set("settings", JSON.stringify(settings));
  form.set("semantic_consent", String(settings.semantic_consent === true));
  return new Promise<{job_id:string;status_url:string}>((resolve,reject)=>{
    const request=new XMLHttpRequest();request.open("POST",`${ENGINE_URL}/api/v1/conversions`);
    request.upload.addEventListener("progress",event=>{if(event.lengthComputable)onUploadProgress?.(Math.round(event.loaded/event.total*100));});
    request.addEventListener("load",()=>{let body:any;try{body=JSON.parse(request.responseText)}catch{body=null}if(request.status>=200&&request.status<300&&body)resolve(body);else reject(new Error(body?.detail?.message||`Request failed (${request.status}).`))});
    request.addEventListener("error",()=>reject(new Error(`Could not connect to the local UKF engine at ${ENGINE_URL}. Start it with: python -m ukf_engine`)));
    request.addEventListener("abort",()=>reject(new Error("Conversion request was cancelled.")));
    request.send(form);
  });
}
export const getConversion = (id:string) => api<ConversionStatus>(`/api/v1/conversions/${encodeURIComponent(id)}`);
export const conversionDownloadUrl = (id:string) => `${ENGINE_URL}/api/v1/conversions/${encodeURIComponent(id)}/download`;
export async function compareActualFiles(original: File, converted: File) {
  const form=new FormData(); form.set("left_file",original,original.name);form.set("right_file",converted,converted.name);
  return api<{comparison_id:string;status:string;report:Record<string,any> }>("/api/v1/comparisons/files",{method:"POST",body:form});
}
export const compareFormatsApi = (formats:string[],audience:string) => api<Record<string,any>>("/api/v1/comparisons/formats",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({formats,audience})});
export const formatListApi = () => api<{items:Record<string,any>[]}>("/api/v1/formats");
