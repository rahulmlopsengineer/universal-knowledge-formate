# @ukf/reader

TypeScript reader for UKF 0.2.0-draft and 0.3.0. It reads ZIP/JSONL packages without the UKF website or service.

The SDK has not yet been published to npm. From this repository, build it with `cd ukf-reader-js && npm ci && npm run build`, then install the local directory into a consumer project with `npm install ../path/to/ukf-reader-js`.

Browser code can open a `File` or `ArrayBuffer`:

```ts
import { UKFReader } from "@ukf/reader";
const reader = await UKFReader.open(new Uint8Array(await file.arrayBuffer()));
console.log(reader.manifest.title, reader.listDocuments());
console.log(reader.search("machine learning", { topK: 5 }));
```

Node applications can use the Node-only helper: `import { openFile } from "@ukf/reader/node"`.

The package reader handles ZIP safety checks, checksums, Standard/Compact JSONL, metadata, source references, and normalized result records. It does not execute SQLite FTS5 in a browser. Its built-in search is a portable term-match fallback over chunk text; use your own retrieval adapter when exact FTS5 BM25 behavior is needed. It does not download or run embedding models. Unknown optional manifest fields are preserved; unsupported format versions fail explicitly.

ZIP entries are buffered in memory, with limits of 256 MiB compressed and 512 MiB expanded. Use Python streaming workflows for larger packages. Extracted text is untrusted data and must never be interpreted as executable code or instructions.
