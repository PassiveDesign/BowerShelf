// The one way to the server: the CSRF header, and every failure as an ApiError. When the
// server is out of reach, what can be read is answered from the copy on this phone.
import { link } from "../local/link";
import { guard, lost } from "../local/reach";

export interface FieldError {
  field: string;
  message: string;
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly errors: FieldError[] = [],
    readonly extra: Record<string, unknown> = {},
  ) {
    super(message);
  }
}

const HEADER = "X-BowerShelf-CSRF";
const DELETION_HEADER = "X-BowerShelf-Deletion-Id";

let csrf = "";
let signedOut = () => {};
const written = new Set<() => void>();

export function setCsrf(token: string): void {
  csrf = token;
}

export function onSignedOut(handler: () => void): void {
  signedOut = handler;
}

/** Called after anything on the server changed, so that nothing stale is kept. */
export function onWrite(handler: () => void): () => void {
  written.add(handler);
  return () => written.delete(handler);
}

type Json = Record<string, unknown>;

const isObject = (value: unknown): value is Json =>
  typeof value === "object" && value !== null && !Array.isArray(value);

export function errorFrom(status: number, body: unknown, retryAfter: string | null): ApiError {
  const detail = isObject(body) ? body.detail : undefined;
  if (status === 429) {
    const seconds = Number(retryAfter) || 0;
    const minutes = Math.max(1, Math.ceil(seconds / 60));
    const wait = minutes === 1 ? "a minute" : `${minutes} minutes`;
    return new ApiError(status, "too_many_attempts", `Too many attempts. Wait ${wait}.`, [], {
      retryAfter: seconds,
    });
  }
  if (Array.isArray(detail)) {
    // The framework's own shape: a list of problems with where each one is.
    const errors = detail.filter(isObject).map((item) => ({
      field: Array.isArray(item.loc) ? item.loc.slice(1).join(".") : "",
      message: String(item.msg ?? "Not valid"),
    }));
    return new ApiError(status, "invalid", "Some of that is not valid", errors);
  }
  if (isObject(detail) && typeof detail.code === "string") {
    const { code, message, errors, ...extra } = detail;
    return new ApiError(
      status,
      code as string,
      String(message ?? "That did not work"),
      Array.isArray(errors) ? (errors as FieldError[]) : [],
      extra,
    );
  }
  if (status === 413) return new ApiError(status, "too_large", "That is too big to send");
  return new ApiError(status, "server_error", `The server could not do that (${status})`);
}

/** The copy on this phone, as far as reading goes. Registered by `main.tsx`. */
export interface Local {
  /** Whether this path can be answered from a copy. */
  handles(path: string): boolean;
  /** Whether there is a complete copy. */
  ready(): Promise<boolean>;
  /** The answer, or undefined when only the server can give one. */
  read(path: string): Promise<unknown>;
  queuedTitle(id: string): Promise<boolean>;
}

let local: Local | null = null;

export function setLocal(copy: Local | null): void {
  local = copy;
}

/** How long to wait for a page the phone could answer itself. */
const PATIENCE = 5000;

const noAnswer = () =>
  new ApiError(0, "offline", "Could not reach BowerShelf. Check your connection.");

/** The server is there, and this one request still had no answer. */
const tooSlow = () => new ApiError(0, "no_answer", "BowerShelf did not answer in time. Try again");

const NO_COPY = "This phone has no copy yet. Connect once and wait for Up to date";

interface Options {
  json?: unknown;
  file?: Blob;
  signal?: AbortSignal;
  wait?: number; // milliseconds
  quiet?: boolean; // do not report the write
  judge?: false; // the caller decides what no answer means
}

interface Reply {
  value: unknown;
  headers: Headers;
}

/** A proxy's own page is not this server answering. */
const ours = (body: unknown) =>
  isObject(body) && isObject(body.detail) && typeof body.detail.code === "string";

async function exchange(
  method: string,
  path: string,
  options: Options,
  signal: AbortSignal | undefined,
): Promise<Reply> {
  const headers: Record<string, string> = { Accept: "application/json" };
  const changes = method !== "GET";
  // Signing in has no session yet: any value will do there.
  if (changes) headers[HEADER] = csrf || "1";
  let body: BodyInit | undefined;
  if (options.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.json);
  } else if (options.file) {
    headers["Content-Type"] = options.file.type || "application/octet-stream";
    body = options.file;
  }
  const response = await fetch(`/api/v1${path}`, {
    method,
    headers,
    body,
    signal,
    credentials: "same-origin",
  });
  if (!response.ok) {
    let parsed: unknown;
    try {
      parsed = await response.json();
    } catch {
      parsed = undefined;
    }
    if ([502, 503, 504].includes(response.status) && !ours(parsed)) throw noAnswer();
    const error = errorFrom(response.status, parsed, response.headers.get("Retry-After"));
    if (response.status === 401 && error.code === "not_signed_in") signedOut();
    throw error;
  }
  if (changes && !options.quiet) for (const handler of written) handler();
  let value: unknown;
  // Accepted (202) and nothing to say (204) have no body to read.
  if (![202, 204].includes(response.status) && method !== "DELETE") {
    try {
      value = await response.json();
    } catch (error) {
      // A hotel's sign-in page answers 200 with something that is not ours.
      if (response.status === 200) throw noAnswer();
      throw error;
    }
  }
  return { value, headers: response.headers };
}

async function send(method: string, path: string, options: Options = {}): Promise<Reply> {
  const limit = new AbortController();
  const stop = () => limit.abort();
  if (options.signal?.aborted) stop();
  else options.signal?.addEventListener("abort", stop);
  const timer = options.wait === undefined ? undefined : setTimeout(stop, options.wait);
  const unwatch = options.judge === false ? () => {} : guard(stop);
  try {
    return await exchange(method, path, options, limit.signal);
  } catch (error) {
    if (options.signal?.aborted) throw error;
    if (error instanceof ApiError && error.status !== 0) throw error;
    if (error instanceof SyntaxError && !limit.signal.aborted) throw error;
    if (options.judge === false) throw noAnswer();
    throw (await lost()) ? noAnswer() : tooSlow();
  } finally {
    unwatch();
    clearTimeout(timer);
    options.signal?.removeEventListener("abort", stop);
  }
}

async function data<T>(method: string, path: string, options?: Options): Promise<T> {
  return (await send(method, path, options)).value as T;
}

/** The server's answer, or the phone's when the server is out of reach. */
async function read<T>(path: string, signal?: AbortSignal): Promise<T> {
  const copy = local;
  if (!copy) return data<T>("GET", path, { signal });
  if (link.get().state === "online") {
    try {
      const wait = copy.handles(path) ? PATIENCE : undefined;
      return await data<T>("GET", path, { signal, wait });
    } catch (error) {
      if (!(error instanceof ApiError)) throw error;
      const title = /^\/titles\/([^/?]+)$/.exec(path);
      if (error.status === 0) {
        // The phone answers this one, whether or not the server has gone.
        if (!copy.handles(path) || !(await copy.ready())) {
          if (link.get().state === "offline" && !(await copy.ready())) {
            throw new ApiError(0, "offline", NO_COPY);
          }
          throw error;
        }
      } else if (error.status === 401 && link.get().state !== "online") {
        // The session ended and the page stays, on the copy.
      } else if (!(error.status === 404 && title && (await copy.queuedTitle(title[1]!)))) {
        throw error;
      }
    }
  }
  const found = await copy.read(path);
  if (found === undefined) {
    const none = link.get().state === "offline" && !(await copy.ready());
    throw new ApiError(0, "offline", none ? NO_COPY : "Needs a connection");
  }
  return found as T;
}

export const api = {
  /** Always the server. */
  fetch: <T>(path: string, signal?: AbortSignal, wait?: number, judge?: false) =>
    data<T>("GET", path, { signal, wait, judge }),
  get: <T>(path: string, signal?: AbortSignal) => read<T>(path, signal),
  post: <T>(path: string, json: unknown = {}, options: { wait?: number; quiet?: boolean } = {}) =>
    data<T>("POST", path, { json, ...options }),
  patch: <T>(path: string, version: number, changes: object) =>
    data<T>("PATCH", path, { json: { version, changes } }),
  put: <T = void>(path: string, json?: unknown) => data<T>("PUT", path, { json }),
  upload: <T>(path: string, file: Blob) => data<T>("POST", path, { file }),
  /** Delete, and say which deletion it was so that it can be undone. */
  async remove(path: string): Promise<string | null> {
    const reply = await send("DELETE", path);
    return reply.headers.get(DELETION_HEADER);
  },
};

/** A sentence for anything that was thrown. */
export function messageOf(error: unknown): string {
  return error instanceof ApiError ? error.message : "Something went wrong. Try again.";
}
