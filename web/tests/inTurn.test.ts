// One request at a time, patient with a busy service, and stopped when told.
import { describe, expect, it, vi } from "vitest";

import { ApiError } from "../src/api/client";
import type { Comparison } from "../src/api/types";
import { inTurn, type Turn } from "../src/parts/inTurn";

const reply = (ref: string): Comparison => ({
  ref,
  year: null,
  date: "",
  country: "",
  format: "",
  companies: [],
  codes: [],
  notes: "",
});
const busy = () => new ApiError(503, "lookup_busy", "Busy", [], { seconds: 7 });

function turn(refs: string[], load: Turn["load"], over: Partial<Turn> = {}) {
  const reported: string[] = [];
  const pauses: number[] = [];
  const full: Turn = {
    refs,
    load,
    report: (ref, result) => reported.push("problem" in result ? `${ref}!` : ref),
    paused: (seconds) => pauses.push(seconds),
    wait: async () => {},
    signal: new AbortController().signal,
    ...over,
  };
  return { done: inTurn(full), reported, pauses };
}

describe("asking in turn", () => {
  it("asks one at a time, in order", async () => {
    let open = 0;
    let most = 0;
    const load = async (ref: string) => {
      most = Math.max(most, ++open);
      await new Promise((resolve) => setTimeout(resolve, 1));
      open -= 1;
      return reply(ref);
    };
    const first = turn(["a", "b"], load);
    const second = turn(["c", "d"], load);
    expect(await first.done).toBe("done");
    expect(await second.done).toBe("done");
    expect(most).toBe(1); // two lists share one queue
    expect(first.reported).toEqual(["a", "b"]);
    expect(second.reported).toEqual(["c", "d"]);
  });

  it("stops at no answer, with nothing said about that one", async () => {
    const run = turn(["a", "b", "c"], async (ref) => {
      if (ref === "b") throw new ApiError(0, "offline", "Gone");
      return reply(ref);
    });
    expect(await run.done).toBe("gave-up");
    expect(run.reported).toEqual(["a"]);
  });

  it("pauses when busy and asks for the same one again", async () => {
    const load = vi.fn(async (ref: string) => {
      if (load.mock.calls.length === 2) throw busy();
      return reply(ref);
    });
    const run = turn(["a", "b", "c"], load);
    expect(await run.done).toBe("done");
    expect(load.mock.calls.map(([ref]) => ref)).toEqual(["a", "b", "b", "c"]);
    expect(run.pauses).toEqual([7, 0]);
    expect(run.reported).toEqual(["a", "b", "c"]);
  });

  it("gives up after three pauses", async () => {
    const load = vi.fn(async () => {
      throw busy();
    });
    const run = turn(["a", "b"], load);
    expect(await run.done).toBe("gave-up");
    expect(load).toHaveBeenCalledTimes(4);
    expect(run.reported).toEqual([]);
  });

  it("goes on after one failure", async () => {
    const run = turn(["a", "b"], async (ref) => {
      if (ref === "a") throw new ApiError(502, "lookup_failed", "Odd reply");
      return reply(ref);
    });
    expect(await run.done).toBe("done");
    expect(run.reported).toEqual(["a!", "b"]);
  });

  it.each(["lookup_not_configured", "lookup_refused"])("says %s once and stops", async (code) => {
    const load = vi.fn(async () => {
      throw new ApiError(409, code, "No key");
    });
    const run = turn(["a", "b"], load);
    expect(await run.done).toBe("stopped");
    expect(run.reported).toEqual(["a!"]);
    expect(load).toHaveBeenCalledTimes(1);
  });

  it("starts nothing after it is stopped, and drops a late reply", async () => {
    const stop = new AbortController();
    const load = vi.fn(async (ref: string) => {
      stop.abort(); // chosen before the loading ends
      return reply(ref);
    });
    const run = turn(["a", "b"], load, { signal: stop.signal });
    expect(await run.done).toBe("stopped");
    expect(load).toHaveBeenCalledTimes(1);
    expect(run.reported).toEqual([]);
  });
});
