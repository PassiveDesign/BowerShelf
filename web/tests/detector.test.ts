// The browser's barcode reader and the bundled one, with pretend ones.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { loadReader } from "../src/scan/bundled";
import {
  makeDetector,
  nativeDetector,
  watch,
  type Detected,
  type Detector,
} from "../src/scan/detector";

vi.mock("../src/scan/bundled", () => ({ loadReader: vi.fn() }));

const bundled: Detector = { detect: async () => [] };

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

beforeEach(() => {
  vi.useFakeTimers();
  vi.mocked(loadReader).mockReset().mockResolvedValue(bundled);
});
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
    expect(await nativeDetector()).toBeNull();
  });

  it("asks only for the product formats it supports", async () => {
    const made = reader(["qr_code", "upc_e", "ean_13"]);
    expect(await nativeDetector()).not.toBeNull();
    expect(made).toEqual([{ formats: ["ean_13", "upc_e"] }]);
  });
});

describe("choosing a reader", () => {
  it("uses the browser's own reader and never loads the bundled one", async () => {
    reader(["ean_13"]);
    expect(await makeDetector()).not.toBe(bundled);
    expect(loadReader).not.toHaveBeenCalled();
  });

  it("loads the bundled reader where there is none or it reads no product codes", async () => {
    expect(await makeDetector()).toBe(bundled);
    reader(["qr_code"]);
    expect(await makeDetector()).toBe(bundled);
    expect(loadReader).toHaveBeenCalledTimes(2);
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

  it("never starts a second reading while one is running", async () => {
    let looks = 0;
    let finish: (found: Detected[]) => void = () => {};
    const slow: Detector = {
      detect: () => {
        looks += 1;
        return new Promise((done) => (finish = done));
      },
    };
    const video = { readyState: 4 } as HTMLVideoElement;
    const first = watch(video, slow, () => {});
    await vi.advanceTimersByTimeAsync(600);
    first();
    const second = watch(video, slow, () => {});
    await vi.advanceTimersByTimeAsync(600);
    expect(looks).toBe(1);
    finish([]);
    await vi.advanceTimersByTimeAsync(200);
    expect(looks).toBe(2);
    second();
  });

  it("reports a reader that only fails", async () => {
    const failing = (times: number, ...then: Detected[][]) => {
      let looks = 0;
      const codes: string[] = [];
      let broken = 0;
      const detector: Detector = {
        async detect() {
          const turn = looks++;
          if (turn < times) throw new Error("no");
          return then[turn - times] ?? [];
        },
      };
      watch(
        { readyState: 4 } as HTMLVideoElement,
        detector,
        (code) => codes.push(code),
        () => (broken += 1),
      );
      return { codes, broken: () => broken };
    };
    const dead = failing(100);
    await vi.advanceTimersByTimeAsync(200 * 15);
    expect(dead.broken()).toBe(1);
    expect(dead.codes).toEqual([]);
    const late = failing(9, seen("96385074"), seen("96385074"));
    await vi.advanceTimersByTimeAsync(200 * 15);
    expect(late.broken()).toBe(0);
    expect(late.codes).toEqual(["96385074"]);
  });
});
