// The one way to the server: the CSRF header, and every failure as an ApiError.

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

interface Options {
  json?: unknown;
  file?: Blob;
  signal?: AbortSignal;
}

async function send(method: string, path: string, options: Options = {}): Promise<Response> {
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
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, {
      method,
      headers,
      body,
      signal: options.signal,
      credentials: "same-origin",
    });
  } catch (error) {
    if (options.signal?.aborted) throw error;
    throw new ApiError(0, "offline", "Could not reach BowerShelf. Check your connection.");
  }
  if (!response.ok) {
    let parsed: unknown;
    try {
      parsed = await response.json();
    } catch {
      parsed = undefined;
    }
    const error = errorFrom(response.status, parsed, response.headers.get("Retry-After"));
    if (response.status === 401 && error.code === "not_signed_in") signedOut();
    throw error;
  }
  if (changes) for (const handler of written) handler();
  return response;
}

async function data<T>(method: string, path: string, options?: Options): Promise<T> {
  const response = await send(method, path, options);
  return (response.status === 204 ? undefined : await response.json()) as T;
}

export const api = {
  get: <T>(path: string, signal?: AbortSignal) => data<T>("GET", path, { signal }),
  post: <T>(path: string, json: unknown = {}) => data<T>("POST", path, { json }),
  patch: <T>(path: string, version: number, changes: object) =>
    data<T>("PATCH", path, { json: { version, changes } }),
  put: (path: string) => data<void>("PUT", path),
  upload: <T>(path: string, file: Blob) => data<T>("POST", path, { file }),
  /** Delete, and say which deletion it was so that it can be undone. */
  async remove(path: string): Promise<string | null> {
    const response = await send("DELETE", path);
    return response.headers.get(DELETION_HEADER);
  },
};

/** A sentence for anything that was thrown. */
export function messageOf(error: unknown): string {
  return error instanceof ApiError ? error.message : "Something went wrong. Try again.";
}
