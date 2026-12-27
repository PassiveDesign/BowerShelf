// The browser's own barcode reader, or the bundled one where it has none.
import { FORMATS, fromScan } from "./barcode";
import { loadReader } from "./bundled";

export interface Detected {
  rawValue: string;
  format: string;
}

export interface Detector {
  detect(source: HTMLVideoElement): Promise<Detected[]>;
  close?(): void;
}

interface DetectorClass {
  new (options: { formats: string[] }): Detector;
  getSupportedFormats(): Promise<string[]>;
}

const EVERY = 200;
const HAS_FRAME = 2; // HTMLMediaElement.HAVE_CURRENT_DATA

/** Null when this browser cannot read product barcodes. It may exist and support nothing. */
export async function nativeDetector(): Promise<Detector | null> {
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

/** The browser's own reader, else the bundled one. Rejects when that cannot be loaded. */
export async function makeDetector(): Promise<Detector> {
  return (await nativeDetector()) ?? loadReader();
}

const GIVE_UP = 10; // failures in a row, about two seconds
const reading = new WeakSet<Detector>();

/**
 * Look at the picture until a good code is read twice running, then report it once.
 * A reader that only fails is reported once as broken. Returns how to stop.
 */
export function watch(
  video: HTMLVideoElement,
  detector: Detector,
  onCode: (code: string) => void,
  onBroken: () => void = () => {},
): () => void {
  let last: string | null = null;
  let failures = 0;
  let stopped = false;
  let timer: ReturnType<typeof setTimeout>;

  async function look() {
    // After a pause, a reading from before it may still be running.
    if (video.readyState >= HAS_FRAME && !reading.has(detector)) {
      reading.add(detector);
      try {
        const found = await detector.detect(video);
        if (stopped) return;
        failures = 0;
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
        if (stopped) return;
        if (++failures === GIVE_UP) {
          onBroken();
          return;
        }
      } finally {
        reading.delete(detector);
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
