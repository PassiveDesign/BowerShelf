// The bundled barcode reader, on its own thread so that reading never holds up the page.
import { BarcodeDetector, prepareZXingModule } from "barcode-detector/ponyfill";

import { FORMATS } from "./barcode";

type Asked = { wasm: string } | { picture: ImageBitmap };

let reader: BarcodeDetector | undefined;

async function load(wasm: string): Promise<void> {
  // Awaited first: the constructor would hide a failure. Without `locateFile` it asks a CDN.
  await prepareZXingModule({ overrides: { locateFile: () => wasm }, fireImmediately: true });
  reader = new BarcodeDetector({ formats: [...FORMATS] });
}

async function answer(asked: Asked): Promise<object> {
  if ("wasm" in asked) {
    await load(asked.wasm);
    return { found: [] };
  }
  try {
    const found = await reader!.detect(asked.picture);
    return { found: found.map(({ format, rawValue }) => ({ format, rawValue })) };
  } finally {
    asked.picture.close();
  }
}

self.addEventListener("message", (event: MessageEvent<Asked>) => {
  answer(event.data).then(
    (reply) => self.postMessage(reply),
    (error: unknown) => self.postMessage({ failed: String(error) }),
  );
});
