import { unzipSync } from "fflate";
import { assertZipSafe, gunzipBounded, jsonl, validateEntries, FeatureUnavailableError, PackageError } from "./validation.js";
import type { JSONRecord, SearchOptions, SearchResult, ValidationResult, ZipAdapter } from "./types.js";

const defaultAdapter: ZipAdapter = { unzip: unzipSync, gunzip: gunzipBounded };

export class UKFReader {
  private constructor(private readonly entries: Record<string, Uint8Array>,
    readonly manifest: JSONRecord, readonly documents: JSONRecord[], readonly pages: JSONRecord[],
    readonly sections: JSONRecord[], readonly chunks: JSONRecord[], private readonly adapter: ZipAdapter,
    readonly validation: ValidationResult) {}

  static async open(input: Uint8Array | ArrayBuffer, adapter: ZipAdapter = defaultAdapter): Promise<UKFReader> {
    const bytes = input instanceof Uint8Array ? input : new Uint8Array(input);
    assertZipSafe(bytes);
    let entries: Record<string, Uint8Array>;
    try { entries = adapter.unzip(bytes); }
    catch (error) { throw new PackageError(`Invalid ZIP package: ${String(error)}`); }
    const { manifest, report } = await validateEntries(entries, adapter);
    const documents = jsonl(entries, "knowledge/documents.jsonl", adapter);
    const pages = jsonl(entries, "knowledge/pages.jsonl", adapter);
    const sections = entries["knowledge/sections.jsonl"] || entries["knowledge/sections.jsonl.gz"]
      ? jsonl(entries, "knowledge/sections.jsonl", adapter) : [];
    let chunks = jsonl(entries, "knowledge/chunks.jsonl", adapter);
    if ((manifest.storage as JSONRecord | undefined)?.profile === "compact") {
      const contentPath = String((manifest.storage as JSONRecord).chunk_content_path ?? "");
      if (!contentPath) throw new PackageError("Compact manifest does not declare chunk_content_path.");
      const content = new Map(jsonl(entries, contentPath, adapter).map((row) => [String(row.content_hash), String(row.content)]));
      chunks = chunks.map((row) => {
        const ref = String(row.content_ref ?? row.content_hash ?? "");
        const text = content.get(ref);
        if (text === undefined) throw new PackageError(`Missing compact chunk content reference ${ref}.`);
        return { ...row, content: text };
      });
    }
    return new UKFReader(entries, manifest, documents, pages, sections, chunks, adapter, report);
  }

  validate(): ValidationResult { return this.validation; }
  listDocuments(): JSONRecord[] { return [...this.documents]; }
  getDocument(documentId: string): JSONRecord | undefined {
    return this.documents.find((item) => item.document_id === documentId);
  }
  getPages(documentId: string, page?: number): JSONRecord[] {
    return this.pages.filter((item) => item.document_id === documentId && (page === undefined || item.page_number === page));
  }
  getSections(documentId?: string): JSONRecord[] {
    return this.sections.filter((item) => documentId === undefined || item.document_id === documentId);
  }
  getChunks(options: SearchOptions = {}): JSONRecord[] {
    const offset = Math.max(0, (options as SearchOptions & {offset?: number}).offset ?? 0);
    const limit = Math.max(1, Math.min(1000, options.topK ?? 100));
    return this.chunks.filter((item) => (!options.documentId || item.document_id === options.documentId)
      && (!options.sectionId || item.parent_section_id === options.sectionId)).slice(offset, offset + limit);
  }
  getSourceReference(documentId: string): JSONRecord | undefined {
    return jsonl(this.entries, "sources/source-map.jsonl", this.adapter).find((item) => item.document_id === documentId);
  }
  getPackageInfo(): JSONRecord {
    return { packageId: this.manifest.package_id, version: this.manifest.specification_version,
      title: this.manifest.title, documentCount: this.documents.length, pageCount: this.pages.length,
      chunkCount: this.chunks.length, validation: this.validation };
  }

  search(query: string, options: SearchOptions = {}): SearchResult[] {
    if (this.manifest.keyword_index && !(this.manifest.keyword_index as JSONRecord).path)
      throw new FeatureUnavailableError("No declared keyword retrieval index is available.");
    const terms = query.toLocaleLowerCase().split(/\s+/).filter(Boolean);
    if (!terms.length) return [];
    const docs = new Map(this.documents.map((item) => [String(item.document_id), String(item.filename ?? "")]));
    const filtered = this.chunks.filter((chunk) => (!options.documentId || chunk.document_id === options.documentId)
      && (!options.sectionId || chunk.parent_section_id === options.sectionId));
    const ranked = filtered.map((chunk) => {
      const content = String(chunk.content ?? "");
      const text = `${content} ${((chunk.heading_path as string[]) ?? []).join(" ")}`.toLocaleLowerCase();
      const score = terms.reduce((sum, term) => sum + (text.includes(term) ? 1 : 0), 0);
      return { chunk, score };
    }).filter((item) => item.score > 0).sort((a, b) => b.score - a.score);
    return ranked.slice(0, Math.max(1, Math.min(100, options.topK ?? 5))).map(({chunk, score}) => ({
      chunkId: String(chunk.chunk_id), documentId: String(chunk.document_id),
      documentName: docs.get(String(chunk.document_id)) ?? "", content: String(chunk.content ?? ""),
      sourcePages: (chunk.source_pages as number[]) ?? Array.from(
        { length: Math.max(0, Number(chunk.page_end ?? 1) - Number(chunk.page_start ?? 1) + 1) },
        (_, index) => Number(chunk.page_start ?? 1) + index), pageStart: Number(chunk.page_start ?? 1),
      pageEnd: Number(chunk.page_end ?? 1), sectionId: chunk.parent_section_id as string | undefined,
      headingPath: (chunk.heading_path as string[]) ?? [], score, retrievalMode: "keyword" as const,
    }));
  }

  close(): void { /* Entries are held in memory; no file handle is retained. */ }
}
