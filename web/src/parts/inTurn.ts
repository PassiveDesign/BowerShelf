// Details are asked for one at a time, across the whole app, and politely.
import { ApiError, messageOf } from "../api/client";
import type { Comparison } from "../api/types";

/** Up to this many load by themselves. */
export const AT_ONCE = 12;
const PAUSES = 3;

export interface Turn {
  refs: readonly string[];
  load: (ref: string) => Promise<Comparison>;
  report: (ref: string, result: Comparison | { problem: string }) => void;
  paused: (seconds: number) => void; // 0 when it goes on
  wait: (seconds: number, signal: AbortSignal) => Promise<void>;
  signal: AbortSignal;
}

// One queue for every list, so that several take turns.
let chain: Promise<unknown> = Promise.resolve();

function inQueue<T>(work: () => Promise<T>): Promise<T> {
  const next = chain.then(work);
  chain = next.catch(() => {});
  return next;
}

/** Wait, or stop waiting when told to stop. */
export const pause = (seconds: number, signal: AbortSignal): Promise<void> =>
  new Promise((resolve) => {
    const timer = setTimeout(resolve, seconds * 1000);
    signal.addEventListener("abort", () => {
      clearTimeout(timer);
      resolve();
    });
  });

export async function inTurn(turn: Turn): Promise<"done" | "stopped" | "gave-up"> {
  const { signal } = turn;
  let pauses = 0;
  for (const ref of turn.refs) {
    for (;;) {
      if (signal.aborted) return "stopped";
      try {
        const result = await inQueue(async () => (signal.aborted ? null : turn.load(ref)));
        if (signal.aborted || !result) return "stopped";
        turn.report(ref, result);
      } catch (error) {
        if (signal.aborted) return "stopped";
        // No answer: it stops here, and the rest can be asked for later.
        if (error instanceof ApiError && error.status === 0) return "gave-up";
        const code = error instanceof ApiError ? error.code : "";
        if (error instanceof ApiError && code === "lookup_busy") {
          if (pauses === PAUSES) return "gave-up";
          pauses += 1;
          const seconds = Number(error.extra.seconds) || 30;
          turn.paused(seconds);
          await turn.wait(seconds, signal);
          if (signal.aborted) return "stopped";
          turn.paused(0);
          continue; // the same one again
        }
        turn.report(ref, { problem: messageOf(error) });
        // Without a key that works, the rest would fail the same way.
        if (code === "lookup_not_configured" || code === "lookup_refused") return "stopped";
      }
      break;
    }
  }
  return "done";
}
