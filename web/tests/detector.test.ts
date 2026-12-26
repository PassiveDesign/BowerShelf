// The browser's barcode reader, with a pretend one.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { makeDetector, watch, type Detected, type Detector } from "../src/scan/detector";

function reader(formats: string[]) {
  const made: { formats: string[] }[] = [];
  class Fake {
    static getSupportedFormats = async () => formats;
    constructor(options: { formats: string[] }) {
      made.push(options);
    }
    detect = async () => [];
  }
  vi.stubGlobal("BarcodeDetector", Fake);
  return made;
}

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("finding a reader", () => {
  it.each([
    ["no detector", null],
    ["nothing supported", []],
    ["only 2D formats", ["qr_code", "data_matrix"]],
  ])("gives none with %s", async (_, formats) => {
    if (formats) reader(formats);
    expect(await makeDetector()).toBeNull();
  });

  it("asks only for the product formats it supports", async () => {
    const made = reader(["qr_code", "upc_e", "ean_13"]);
    expect(await makeDetector()).not.toBeNull();
    expect(made).toEqual([{ formats: ["ean_13", "upc_e"] }]);
  });
});

/** A reader that gives each answer in turn, then nothing. */
function reading(...answers: (Detected[] | Error)[]) {
  const codes: string[] = [];
  let looks = 0;
  const detector: Detector = {
    async detect() {
      const answer = answers[looks++] ?? [];
      if (answer instanceof Error) throw answer;
      return answer;
    },
  };
  const video = { readyState: 4 } as HTMLVideoElement;
  const stop = watch(video, detector, (code) => codes.push(code));
  const run = () => vi.advanceTimersByTimeAsync(200 * (answers.length + 2));
  return { codes, stop, run, video, looks: () => looks };
}

const seen = (rawValue: string, format = "ean_13"): Detected[] => [{ rawValue, format }];

describe("watching", () => {
  it("needs the same good reading twice running, and reports it once", async () => {
    const once = reading(seen("96385074"), [], seen("96385074"));
    await once.run();
    expect(once.codes).toEqual([]);
    const twice = reading(seen("96385074"), seen("96385074"), seen("96385074"));
    await twice.run();
    expect(twice.codes).toEqual(["96385074"]);
    expect(twice.looks()).toBe(2);
  });

  it("ignores a wrong check digit and a picture that fails", async () => {
    const bad = seen("96385070");
    const run = reading(bad, bad, new Error("no frame"), seen("96385074"), seen("96385074"));
    await run.run();
    expect(run.codes).toEqual(["96385074"]);
  });

  it("expands UPC-E", async () => {
    const short = seen("04252614", "upc_e");
    const run = reading(short, short);
    await run.run();
    expect(run.codes).toEqual(["0042100005264"]);
  });

  it("waits for a picture, and stops when told", async () => {
    const run = reading(seen("96385074"), seen("96385074"));
    (run.video as { readyState: number }).readyState = 0;
    await run.run();
    expect(run.looks()).toBe(0);
    run.stop();
    (run.video as { readyState: number }).readyState = 4;
    await run.run();
    expect(run.looks()).toBe(0);
  });
});
