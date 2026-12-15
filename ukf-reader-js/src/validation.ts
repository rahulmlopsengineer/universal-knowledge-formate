import { Gunzip } from "fflate";
import type { JSONRecord, ValidationResult, ZipAdapter } from "./types.js";

const MAX_ARCHIVE_BYTES = 256 * 1024 * 1024;
const MAX_ENTRY_BYTES = 128 * 1024 * 1024;
const MAX_TOTAL_BYTES = 512 * 1024 * 1024;
const SUPPORTED = new Set(["0.2.0-draft", "0.3.0"]);
const decoder = new TextDecoder("utf-8", { fatal: true });

export class UKFError extends Error {}
export class PackageError extends UKFError {}
export class CompatibilityError extends UKFError {}
export class FeatureUnavailableError extends UKFError {}

export function gunzipBounded(data: Uint8Array): Uint8Array {
  const chunks: Uint8Array[] = [];
  let total = 0;
  const stream = new Gunzip((chunk) => {
    total += chunk.length;
    if (total > MAX_ENTRY_BYTES) throw new PackageError("Gzip JSONL exceeds the 128 MiB expanded-size limit.");
    chunks.push(chunk);
  });
  try { stream.push(data, true); }
  catch (error) { throw new PackageError(`Invalid or oversized gzip JSONL: ${error instanceof Error ? error.message : String(error)}`); }
  const output = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) { output.set(chunk, offset); offset += chunk.length; }
  return output;
}

export function assertZipSafe(bytes: Uint8Array): void {
  if (bytes.byteLength > MAX_ARCHIVE_BYTES) throw new PackageError("Archive exceeds compressed-size limit.");
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  let eocd = -1;
  for (let i = bytes.length - 22; i >= Math.max(0, bytes.length - 65557); i--) {
    if (view.getUint32(i, true) === 0x06054b50) { eocd = i; break; }
  }
  if (eocd < 0) throw new PackageError("ZIP end-of-directory record is missing.");
  const count = view.getUint16(eocd + 10, true);
  const directorySize = view.getUint32(eocd + 12, true);
  let offset = view.getUint32(eocd + 16, true);
  if (count > 512 || count === 0xffff || directorySize === 0xffffffff || offset === 0xffffffff)
    throw new PackageError("ZIP entry count or ZIP64 features exceed reader limits.");
  let total = 0;
  const names = new Set<string>();
  for (let entry = 0; entry < count; entry++) {
    if (view.getUint32(offset, true) !== 0x02014b50) throw new PackageError("Malformed ZIP directory.");
    const flags = view.getUint16(offset + 8, true);
    const expanded = view.getUint32(offset + 24, true);
    const nameLength = view.getUint16(offset + 28, true);
    const extraLength = view.getUint16(offset + 30, true);
    const commentLength = view.getUint16(offset + 32, true);
    if (flags & 1 || expanded === 0xffffffff || expanded > MAX_ENTRY_BYTES)
      throw new PackageError("Encrypted, ZIP64, or oversized entries are not supported.");
    total += expanded;
    if (total > MAX_TOTAL_BYTES) throw new PackageError("Expanded archive exceeds reader limits.");
    const name = decoder.decode(bytes.subarray(offset + 46, offset + 46 + nameLength));
    const normalized = name.replace(/\\/g, "/");
    if (name.includes("\\") || name.includes("\0") || normalized.startsWith("/")
        || /^[A-Za-z]:/.test(normalized) || normalized.split("/").includes(".."))
      throw new PackageError(`Unsafe ZIP path: ${name}`);
    if (names.has(name)) throw new PackageError(`Duplicate ZIP path: ${name}`);
    names.add(name);
    offset += 46 + nameLength + extraLength + commentLength;
  }
}

export async function validateEntries(entries: Record<string, Uint8Array>, adapter: ZipAdapter): Promise<{manifest: JSONRecord; report: ValidationResult}> {
  const manifestRaw = entries["manifest.json"];
  const checksumRaw = entries["integrity/checksums.sha256"];
  if (!manifestRaw || !checksumRaw) throw new PackageError("Package is missing manifest or checksum list.");
  let manifest: JSONRecord;
  try { manifest = JSON.parse(decoder.decode(manifestRaw)) as JSONRecord; }
  catch (error) { throw new PackageError(`Invalid manifest.json: ${String(error)}`); }
  const version = String(manifest.specification_version ?? "0.2.0-draft");
  if (!SUPPORTED.has(version)) throw new CompatibilityError(`Unsupported UKF version: ${version}`);
  const features = manifest.required_features ?? [];
  if (!Array.isArray(features) || features.some((feature) => typeof feature !== "string"))
    throw new PackageError("manifest.required_features must be an array of strings.");
  if (features.length) throw new CompatibilityError(`Unsupported mandatory UKF feature(s): ${features.join(", ")}`);
  if (manifest.ukf_format !== "universal-knowledge-format") throw new PackageError("Invalid manifest.ukf_format.");
  const required = ["knowledge/documents.jsonl", "knowledge/chunks.jsonl", "knowledge/pages.jsonl", "sources/source-map.jsonl"];
  if (version === "0.3.0") required.push("knowledge/sections.jsonl");
  for (const name of required) if (!(name in entries) && !(name + ".gz" in entries)) throw new PackageError(`Missing ${name}`);
  const checksumText = decoder.decode(checksumRaw);
  const expected = new Map<string, string>();
  for (const line of checksumText.split(/\r?\n/).filter(Boolean)) {
    const match = /^([a-f0-9]{64})  (.+)$/.exec(line);
    if (!match || expected.has(match[2])) throw new PackageError("Malformed or duplicate checksum entry.");
    expected.set(match[2], match[1]);
  }
  const cryptoApi = globalThis.crypto?.subtle;
  if (!cryptoApi) throw new FeatureUnavailableError("Web Crypto SHA-256 is required for package validation.");
  for (const [name, value] of Object.entries(entries)) {
    if (name === "integrity/checksums.sha256") continue;
    const digest = new Uint8Array(await cryptoApi.digest("SHA-256", value.slice().buffer as ArrayBuffer));
    const actual = [...digest].map((byte) => byte.toString(16).padStart(2, "0")).join("");
    if (expected.get(name) !== actual) throw new PackageError(`Checksum validation failed for ${name}.`);
  }
  const inventory = manifest.file_inventory;
  if (Array.isArray(inventory)) {
    const expectedPaths = new Set(inventory.map((item) => String((item as JSONRecord).path)));
    const payloadPaths = Object.keys(entries).filter((name) => name !== "manifest.json" && name !== "integrity/checksums.sha256");
    if (expectedPaths.size !== payloadPaths.length || payloadPaths.some((name) => !expectedPaths.has(name)))
      throw new PackageError("manifest.file_inventory does not match the archive entries.");
    for (const entry of inventory as JSONRecord[]) {
      const name = String(entry.path);
      if (Number(entry.size) !== entries[name].byteLength)
        throw new PackageError(`Manifest inventory size does not match ${name}.`);
      const digest = new Uint8Array(await cryptoApi.digest("SHA-256", entries[name].slice().buffer as ArrayBuffer));
      const actual = [...digest].map((byte) => byte.toString(16).padStart(2, "0")).join("");
      if (entry.checksum_sha256 !== actual) throw new PackageError(`Manifest inventory checksum does not match ${name}.`);
    }
  }
  return { manifest, report: { valid: true, specificationVersion: version,
    packageId: String(manifest.package_id ?? ""), checksumsVerified: Object.keys(entries).length - 1 } };
}

export function jsonl(entries: Record<string, Uint8Array>, base: string, adapter: ZipAdapter): JSONRecord[] {
  const rawEntry = entries[base] ?? entries[base + ".gz"];
  const raw = rawEntry && (base.endsWith(".gz") || !entries[base])
    ? adapter.gunzip(rawEntry) : rawEntry;
  if (!raw) throw new PackageError(`Missing package entry ${base}`);
  if (raw.byteLength > MAX_ENTRY_BYTES) throw new PackageError(`Expanded entry exceeds reader limits: ${base}`);
  try {
    return decoder.decode(raw).split(/\r?\n/).filter((line) => line.trim()).map((line) => {
      const record = JSON.parse(line);
      if (!record || Array.isArray(record) || typeof record !== "object") throw new Error("Expected object row");
      return record as JSONRecord;
    });
  } catch (error) { throw new PackageError(`Malformed JSONL ${base}: ${String(error)}`); }
}

export { MAX_ENTRY_BYTES };
