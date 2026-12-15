export type JSONRecord = Record<string, unknown>;
export interface SearchResult {
  chunkId: string;
  documentId: string;
  documentName: string;
  content: string;
  sourcePages: number[];
  pageStart: number;
  pageEnd: number;
  sectionId?: string;
  headingPath: string[];
  score?: number;
  retrievalMode: "keyword" | "hybrid";
}
export interface ValidationResult {
  valid: true;
  specificationVersion: string;
  packageId: string;
  checksumsVerified: number;
}
export interface ZipAdapter {
  unzip(bytes: Uint8Array): Record<string, Uint8Array>;
  gunzip(bytes: Uint8Array): Uint8Array;
}
export interface SearchOptions {
  topK?: number;
  documentId?: string;
  sectionId?: string;
}
