export type EngineHealth = {
  status: "ready";
  engine_version: string;
  max_files: number;
  max_file_bytes: number;
  pdf_extraction: string;
  keyword_index: string;
  ocr: { installed: boolean; available: boolean; provider: string };
  semantic: { installed: boolean; available: boolean; cached: boolean; model_id: string; revision: string; license: string; download_bytes: number; message: string | null };
};

export type UKFDocument = {
  document_id: string;
  filename: string;
  checksum_sha256: string;
  file_size: number;
  page_count: number;
  extraction_method: string;
  processing_date: string;
  title: string;
  language: string;
  scanned_pages: number[];
  ocr_pages: number[];
  ocr_provider: string | null;
  ocr_version: string | null;
  warnings: string[];
  extraction_confidence?: number | null;
  extraction_metadata?: Record<string, unknown>;
};

export type UKFChunk = {
  chunk_id: string;
  document_id: string;
  content: string;
  page_start: number;
  page_end: number;
  headings: string[];
  token_count: number;
  position: number;
  checksum_sha256: string;
  parent_section_id?: string | null;
  heading_path?: string[];
  chunk_index?: number | null;
  content_hash?: string | null;
  previous_chunk_id?: string | null;
  next_chunk_id?: string | null;
  chunking_strategy?: string;
  source_pages?: number[];
};

export type UKFPage = {
  document_id: string;
  page_number: number;
  content: string;
  checksum_sha256: string;
  text_source?: "native" | "ocr" | "mixed" | null;
  ocr_confidence?: number | null;
  warnings?: string[];
};

export type PackageResult = {
  package_id: string;
  title: string;
  package_size: number;
  document_count: number;
  chunk_count: number;
  processing_mode: "lightweight" | "semantic";
  created_at: string;
  warnings: string[];
  validation: ValidationReport;
  download_url: string;
  preview_url: string;
};

export type JobStatus = {
  job_id: string;
  status: "queued" | "processing" | "completed" | "failed" | "cancelled";
  stage: string;
  events: { stage: string; status: string; current_document?: string; completed_documents?: number; total_documents?: number; [key: string]: unknown }[];
  completed_documents: number;
  total_documents: number;
  completed_chunks?: number;
  total_chunks?: number;
  current_document: string | null;
  result: PackageResult | null;
  error: string | null;
};

export type ValidationReport = {
  valid: boolean;
  package_id?: string | null;
  checks: Record<string, boolean>;
  errors: { code: string; message: string; path?: string | null; severity?: "error" | "warning" }[];
  warnings: { code: string; message: string; path?: string | null; severity?: "error" | "warning" }[];
};

export type SearchResult = {
  chunk_id: string;
  document_id: string;
  document_name: string;
  page_start: number;
  page_end: number;
  snippet: string;
  score?: number | null;
  content?: string | null;
  section_id?: string | null;
  heading_path?: string[];
  lexical_rank?: number | null;
  lexical_score?: number | null;
  vector_rank?: number | null;
  vector_score?: number | null;
  final_score?: number | null;
  retrieval_config?: Record<string, unknown>;
};

export type PackagePreview = {
  package_size: number;
  pages: UKFPage[];
  manifest: {
    title: string;
    package_id: string;
    specification_version?: string;
    source_documents: UKFDocument[];
    processing: {
      mode: "lightweight" | "semantic";
      ocr: boolean;
      storage_profile?: "standard" | "compact";
      chunking: { target_tokens: number; overlap_tokens: number; tokenizer: string };
    };
    keyword_index: { engine?: string; path?: string; documents?: number; chunks?: number };
    embeddings: { model_id: string; revision: string; dimensions: number }[];
    vector_index: { dimensions: number; count: number; path: string } | null;
    [key: string]: unknown;
  };
  documents: UKFDocument[];
  chunks: UKFChunk[];
};
