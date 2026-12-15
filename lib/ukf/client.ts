import type { EngineHealth, JobStatus, PackagePreview, PackageResult, SearchResult, ValidationReport } from "./types";

export const ENGINE_URL = process.env.NEXT_PUBLIC_UKF_ENGINE_URL || "http://127.0.0.1:8765";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${ENGINE_URL}${path}`, init);
  } catch {
    throw new Error(`Could not reach the local UKF engine at ${ENGINE_URL}. Start it with: python -m ukf_engine`);
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.detail || `UKF engine request failed (${response.status}).`);
  }
  return response.json() as Promise<T>;
}

export const getEngineHealth = () => request<EngineHealth>("/api/health");
export const deleteSemanticModel = () => request<{ deleted: boolean; reclaimed_bytes: number }>("/api/model", { method: "DELETE" });
export const getJobStatus = (id: string) => request<JobStatus>(`/api/jobs/${encodeURIComponent(id)}`);
export const cancelJob = (id: string) => request<{ cancel_requested: boolean }>(`/api/jobs/${encodeURIComponent(id)}`, { method: "DELETE" });

export async function createPackage(files: File[], options: { mode: "lightweight" | "semantic"; ocr: boolean; semanticConsent?: boolean; chunkSize: number; chunkOverlap: number; storageProfile: "standard" | "compact"; title?: string }) {
  const form = new FormData();
  files.forEach((file) => form.append("files", file, file.name));
  form.set("mode", options.mode);
  form.set("ocr", String(options.ocr));
  form.set("semantic_consent", String(Boolean(options.semanticConsent)));
  form.set("chunk_size", String(options.chunkSize));
  form.set("chunk_overlap", String(options.chunkOverlap));
  form.set("storage_profile", options.storageProfile);
  if (options.title) form.set("title", options.title);
  return request<{ job_id: string; status_url: string }>("/api/jobs", { method: "POST", body: form });
}

export const getPackage = (id: string) => request<PackagePreview>(`/api/packages/${encodeURIComponent(id)}/preview`);
export const validatePackage = (id: string) => request<ValidationReport>(`/api/packages/${encodeURIComponent(id)}/validate`);
export const keywordSearch = (id: string, query: string, phrase = false) =>
  request<{ query: string; mode: string; results: SearchResult[] }>(`/api/packages/${encodeURIComponent(id)}/search?q=${encodeURIComponent(query)}&phrase=${phrase}`);
export const hybridSearch = (id: string, query: string, options: { documentId?: string; sectionId?: string; phrase?: boolean } = {}) => {
  const params = new URLSearchParams({ q: query });
  if (options.documentId) params.set("document_id", options.documentId);
  if (options.sectionId) params.set("section_id", options.sectionId);
  if (options.phrase) params.set("phrase", "true");
  return request<{ query: string; mode: string; results: SearchResult[]; retrieval_config: Record<string, unknown>; warnings: string[] }>(
    "/api/packages/" + encodeURIComponent(id) + "/search/hybrid?" + params.toString());
};
export const semanticSearch = (id: string, query: string) =>
  request<{ query: string; mode: string; results: SearchResult[] }>(`/api/packages/${encodeURIComponent(id)}/search/semantic?q=${encodeURIComponent(query)}`);
export const deletePackage = (id: string) => request<{ deleted: boolean }>(`/api/packages/${encodeURIComponent(id)}`, { method: "DELETE" });
export const downloadUrl = (id: string) => `${ENGINE_URL}/api/packages/${encodeURIComponent(id)}/download`;
