import { afterEach, describe, expect, it, vi } from "vitest";

import { api, ApiError, errorFrom, onSignedOut, onWrite, setCsrf } from "../src/api/client";

afterEach(() => {
  vi.unstubAllGlobals();
  setCsrf("");
  onSignedOut(() => {});
});

function reply(status: number, body?: unknown, headers: Record<string, string> = {}) {
  const calls: [string, RequestInit][] = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    calls.push([url, init]);
    const text = body === undefined ? null : typeof body === "string" ? body : JSON.stringify(body);
    return new Response(text, { status, headers });
  });
  return calls;
}

async function failure(run: Promise<unknown>): Promise<ApiError> {
  try {
    await run;
  } catch (error) {
    return error as ApiError;
  }
  throw new Error("it did not fail");
}

describe("client", () => {
  it("sends the CSRF header with anything that changes data", async () => {
    const calls = reply(200, {});
    await api.get("/titles");
    await api.post("/session", { username: "a" });
    setCsrf("abc");
    await api.patch("/titles/1", 2, { name: "x" });
    const header = (index: number) =>
      (calls[index]![1].headers as Record<string, string>)["X-BowerShelf-CSRF"];
    expect([header(0), header(1), header(2)]).toEqual([undefined, "1", "abc"]);
    expect(calls[2]![0]).toBe("/api/v1/titles/1");
    expect(calls[2]![1].body).toBe('{"version":2,"changes":{"name":"x"}}');
  });

  it("sends a photo as it is", async () => {
    const calls = reply(201, {});
    await api.upload("/copies/1/photos", new Blob(["x"], { type: "image/png" }));
    expect((calls[0]![1].headers as Record<string, string>)["Content-Type"]).toBe("image/png");
  });

  it("returns the deletion id and reports the write", async () => {
    reply(204, undefined, { "X-BowerShelf-Deletion-Id": "d1" });
    const seen = vi.fn();
    const stop = onWrite(seen);
    expect(await api.remove("/titles/1?version=1")).toBe("d1");
    expect(seen).toHaveBeenCalledOnce();
    stop();
  });

  it("reads this server's errors and the framework's", () => {
    const own = errorFrom(
      409,
      { detail: { code: "stale_version", message: "Changed", current: { version: 2 } } },
      null,
    );
    expect([own.code, own.message, own.extra]).toEqual([
      "stale_version",
      "Changed",
      { current: { version: 2 } },
    ]);
    const listed = errorFrom(422, { detail: [{ loc: ["body", "copies", 0], msg: "Bad" }] }, null);
    expect(listed.errors).toEqual([{ field: "copies.0", message: "Bad" }]);
    expect(errorFrom(413, undefined, null).code).toBe("too_large");
    expect(errorFrom(429, undefined, "121").message).toContain("3 minutes");
    expect(errorFrom(500, undefined, null).code).toBe("server_error");
  });

  it("copes with a reply that is not JSON and with no network", async () => {
    reply(500, "<html>");
    expect((await failure(api.get("/home"))).code).toBe("server_error");
    // A proxy's own page, or a hotel's sign-in page, is no answer from this server.
    for (const [status, body] of [
      [502, "<html>"],
      [503, "<html>"],
      [504, undefined],
      [200, "<html>"],
    ] as const) {
      reply(status, body);
      expect((await failure(api.get("/home"))).code).toBe("offline");
    }
    reply(503, { detail: { code: "lookup_busy", message: "Busy" } });
    expect((await failure(api.get("/home"))).code).toBe("lookup_busy");
    vi.stubGlobal("fetch", async () => {
      throw new TypeError("no network");
    });
    expect((await failure(api.get("/home"))).code).toBe("offline");
  });

  it("goes to sign-in only when the session is gone", async () => {
    const out = vi.fn();
    onSignedOut(out);
    reply(401, { detail: { code: "bad_credentials", message: "No" } });
    await failure(api.post("/session", {}));
    expect(out).not.toHaveBeenCalled();
    reply(401, { detail: { code: "not_signed_in", message: "Sign in first" } });
    await failure(api.get("/titles"));
    expect(out).toHaveBeenCalledOnce();
  });
});
