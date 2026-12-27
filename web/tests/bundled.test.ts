// The page's side of the bundled reader, with a pretend worker.
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";

import { ZXING_WASM_SHA256 } from "barcode-detector/ponyfill";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { loadReader, READER_FILES } from "../src/scan/bundled";

type Message = { wasm?: string; picture?: unknown };

class Pretend extends EventTarget {
  static made: Pretend[] = [];
  asked: Message[] = [];
  ended = false;
  constructor(readonly script: string) {
    super();
    Pretend.made.push(this);
  }
  postMessage(message: Message) {
    this.asked.push(message);
  }
  terminate() {
    this.ended = true;
  }
  reply(data: object) {
    this.dispatchEvent(new MessageEvent("message", { data }));
  }
}

const video = {} as HTMLVideoElement;
const latest = () => Pretend.made.at(-1)!;

async function ready() {
  const loading = loadReader();
  latest().reply({ found: [] });
  return loading;
}

beforeEach(() => {
  Pretend.made = [];
  vi.stubGlobal("Worker", Pretend);
  vi.stubGlobal("createImageBitmap", async () => ({ bitmap: true }));
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("the bundled reader", () => {
  it("loads, reads and closes", async () => {
    const detector = await ready();
    const worker = latest();
    expect(worker.script).toBe(READER_FILES[0]);
    expect(worker.asked).toEqual([{ wasm: READER_FILES[1] }]);
    const found = [{ format: "ean_13", rawValue: "4006381333931" }];
    const reading = detector.detect(video);
    await vi.waitFor(() => expect(worker.asked).toHaveLength(2));
    worker.reply({ found });
    expect(await reading).toEqual(found);
    detector.close!();
    expect(worker.ended).toBe(true);
    await expect(detector.detect(video)).rejects.toThrow("Closed");
  });

  it("rejects when the script or the wasm fails", async () => {
    const script = loadReader();
    latest().dispatchEvent(new Event("error"));
    await expect(script).rejects.toThrow("stopped");
    expect(latest().ended).toBe(true);
    const wasm = loadReader();
    latest().reply({ failed: "no wasm" });
    await expect(wasm).rejects.toThrow("no wasm");
    expect(latest().ended).toBe(true);
  });

  it("rejects after 30 seconds without an answer", async () => {
    vi.useFakeTimers();
    const loading = expect(loadReader()).rejects.toThrow("too long");
    await vi.advanceTimersByTimeAsync(30_000);
    await loading;
    expect(latest().ended).toBe(true);
  });

  it("starts a new worker on the next try", async () => {
    const first = loadReader();
    latest().reply({ failed: "once" });
    await expect(first).rejects.toThrow("once");
    await ready();
    expect(Pretend.made).toHaveLength(2);
    expect(latest().ended).toBe(false);
  });

  it("the wasm is the one this version expects", () => {
    const file = readFileSync("node_modules/zxing-wasm/dist/reader/zxing_reader.wasm");
    const digest = createHash("sha256").update(file).digest("hex");
    expect(digest).toBe(ZXING_WASM_SHA256.toLowerCase());
  });
});
