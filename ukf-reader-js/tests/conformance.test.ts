import { describe, expect, it } from "vitest";
import { readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { unzipSync, zipSync } from "fflate";
import { UKFReader } from "../src/index.js";

const fixtureRoot = fileURLToPath(new URL("../../conformance/fixtures/", import.meta.url));
describe.each([
  ["ukf-0.2-draft.ukf", "0.2.0-draft"],
  ["ukf-0.3-standard.ukf", "0.3.0"],
  ["ukf-0.3-compact.ukf", "0.3.0"],
])("shared conformance: %s", (name, version) => {
  it("reads metadata, source pages, chunks and search consistently", async () => {
    const reader = await UKFReader.open(new Uint8Array(await readFile(resolve(fixtureRoot, name))));
    expect(reader.validation.specificationVersion).toBe(version);
    expect(reader.listDocuments()).toHaveLength(1);
    expect(reader.getChunks({ topK: 5 })).toHaveLength(1);
    expect(reader.getPages(String(reader.documents[0].document_id))).toHaveLength(1);
    expect(reader.search("machine learning", { topK: 1 })[0]?.sourcePages).toEqual([1]);
  });
});

it("rejects tampered content and unsafe ZIP paths", async () => {
  const valid = new Uint8Array(await readFile(resolve(fixtureRoot, "ukf-0.3-standard.ukf")));
  const entries = unzipSync(valid);
  entries["knowledge/chunks.jsonl"] = new Uint8Array([...entries["knowledge/chunks.jsonl"], 0x20]);
  await expect(UKFReader.open(zipSync(entries))).rejects.toThrow(/Checksum/);
  await expect(UKFReader.open(zipSync({ "../escape.txt": new Uint8Array([1]) }))).rejects.toThrow(/Unsafe ZIP path/);
});
