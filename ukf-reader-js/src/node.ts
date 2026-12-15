import { readFile } from "node:fs/promises";
import { UKFReader } from "./reader.js";

/** Node-only convenience entrypoint; browser imports should use `@ukf/reader`. */
export async function openFile(path: string): Promise<UKFReader> {
  return UKFReader.open(new Uint8Array(await readFile(path)));
}
export { UKFReader };
