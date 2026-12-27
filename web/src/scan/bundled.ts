// The page's side of the bundled reader. Both files are served from here.
import wasm from "zxing-wasm/reader/zxing_reader.wasm?url";

import type { Detected, Detector } from "./detector";
import script from "./reader.worker?worker&url";

/** What a phone must hold to read barcodes offline. */
export const READER_FILES: readonly string[] = [script, wasm];

const PATIENCE = 30_000;

type Reply = { found: Detected[] } | { failed: string };

/** Rejects when the reader cannot be loaded. Each call starts afresh. */
export async function loadReader(): Promise<Detector> {
  const worker = new Worker(script, { type: "module" });
  let broken: Error | undefined;
  let waiting: { done: (found: Detected[]) => void; fail: (error: Error) => void } | undefined;

  // One question at a time: `watch` never asks a second while one is open.
  const ask = (message: object, moved: Transferable[] = []) =>
    new Promise<Detected[]>((done, fail) => {
      if (broken) return fail(broken);
      waiting = { done, fail };
      worker.postMessage(message, moved);
    });
  const end = (error: Error) => {
    broken = error;
    worker.terminate();
    waiting?.fail(error);
    waiting = undefined;
  };
  worker.addEventListener("error", () => end(new Error("The barcode reader stopped")));
  worker.addEventListener("message", (event: MessageEvent<Reply>) => {
    const asker = waiting;
    waiting = undefined;
    if ("failed" in event.data) asker?.fail(new Error(event.data.failed));
    else asker?.done(event.data.found);
  });

  const timer = setTimeout(() => end(new Error("The barcode reader took too long")), PATIENCE);
  try {
    await ask({ wasm });
  } catch (error) {
    worker.terminate();
    throw error;
  } finally {
    clearTimeout(timer);
  }
  return {
    async detect(video) {
      const picture = await createImageBitmap(video);
      return ask({ picture }, [picture]);
    },
    close: () => end(new Error("Closed")),
  };
}
