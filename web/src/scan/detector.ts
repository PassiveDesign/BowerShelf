// The browser's own barcode reader, where it has one. None is bundled.
import { fromScan } from "./barcode";

export interface Detected {
  rawValue: string;
  format: string;
}

export interface Detector {
  detect(source: HTMLVideoElement): Promise<Detected[]>;
}

interface DetectorClass {
  new (options: { formats: string[] }): Detector;
  getSupportedFormats(): Promise<string[]>;
}

const FORMATS = ["ean_13", "ean_8", "upc_a", "upc_e"];
const EVERY = 200;
const HAS_FRAME = 2; // HTMLMediaElement.HAVE_CURRENT_DATA

/** Null when this browser cannot read product barcodes. It may exist and support nothing. */
export async function makeDetector(): Promise<Detector | null> {
  const Reader = (globalThis as { BarcodeDetector?: DetectorClass }).BarcodeDetector;
  if (!Reader) return null;
  try {
    const supported = await Reader.getSupportedFormats();
    if (!supported.includes("ean_13") && !supported.includes("upc_a")) return null;
    return new Reader({ formats: FORMATS.filter((format) => supported.includes(format)) });
  } catch {
    return null;
  }
}

/**
 * Look at the picture until a good code is read twice running, then report it once.
 * Returns how to stop.
 */
export function watch(
  video: HTMLVideoElement,
  detector: Detector,
  onCode: (code: string) => void,
): () => void {
  let last: string | null = null;
  let stopped = false;
  let timer: ReturnType<typeof setTimeout>;

  async function look() {
    if (video.readyState >= HAS_FRAME) {
      try {
        const found = await detector.detect(video);
        if (stopped) return;
        const code = found
          .map((item) => fromScan(item.format, item.rawValue))
          .find((value) => value !== null);
        if (code && code === last) {
          onCode(code);
          return;
        }
        last = code ?? null;
      } catch {
        // One picture that could not be read; the next may do.
      }
    }
    if (!stopped) timer = setTimeout(() => void look(), EVERY);
  }

  timer = setTimeout(() => void look(), EVERY);
  return () => {
    stopped = true;
    clearTimeout(timer);
  };
}
