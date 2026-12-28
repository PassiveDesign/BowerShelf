// The bundled barcode reader, kept so that scanning works offline.
import { READER_FILES } from "../scan/bundled";
import { nativeDetector } from "../scan/detector";
import { lost } from "./reach";

export const READER = "bowershelf-reader"; // also in worker/sw.js
const PATIENCE = 60_000;

/** False when it is needed and not held. Without a cache (plain HTTP) there is no offline use. */
export async function keepReader(): Promise<boolean> {
  if (typeof caches === "undefined" || (await nativeDetector())) return true;
  try {
    const cache = await caches.open(READER);
    for (const address of READER_FILES) {
      if (await cache.match(address, { ignoreVary: true })) continue;
      const response = await fetch(address, {
        cache: "reload",
        signal: AbortSignal.timeout(PATIENCE),
      });
      const page = (response.headers.get("content-type") ?? "").startsWith("text/html");
      if (response.status !== 200 || page) return false;
      await cache.put(address, response);
    }
    return true;
  } catch (error) {
    if ((error as Error).name !== "QuotaExceededError") await lost();
    return false;
  }
}
