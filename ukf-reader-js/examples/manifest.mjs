import { openFile } from "../dist/node.js";

const packageReader = await openFile(process.argv[2] ?? "research-library.ukf");
console.log(packageReader.getPackageInfo());
for (const document of packageReader.listDocuments()) {
  console.log(document.filename, document.document_id, document.page_count);
}
