// Where each page is, and where the addresses of 1.2.0 and earlier lead now.

const query = (fields: URLSearchParams | Record<string, string>) => {
  const text = new URLSearchParams(fields).toString();
  return text ? `?${text}` : "";
};

/** A page of one type: its collection, or the page named. */
export const typePath = (
  type: string,
  page = "",
  fields: URLSearchParams | Record<string, string> = {},
): string => `/t/${encodeURIComponent(type)}${page && `/${page}`}${query(fields)}`;

const PAGE: Record<string, string> = {
  "/collection": "",
  "/add": "add",
  "/wishlists": "wishlist",
  "/import": "import",
};
const CARRIED = ["barcode", "owner", "note", "scan", "lookup", "ref", "etched", "waiting"];

/** Where an address of 1.2.0 or earlier leads now, or null when it is still a page. */
export function moved(path: string, asked: URLSearchParams): string | null {
  const page = PAGE[path];
  if (page === undefined) return null;
  const rest = new URLSearchParams(asked);
  rest.delete("category");
  const type = asked.get("category");
  if (type) return typePath(type, page, rest);
  if (path === "/wishlists") return null;
  if (path === "/add") return CARRIED.some((name) => rest.get(name)) ? null : "/";
  if (path === "/import") return "/";
  const words = rest.get("q")?.trim();
  if (words) return `/${query({ q: words })}`;
  return rest.get("status") === "wanted" ? "/wishlists" : "/";
}

/** Split `/t/K/rest` into the type and the path the rest stands for. */
export function placed(path: string): { type: string | null; page: string } {
  const [, mark, type, ...rest] = path.split("/");
  if (mark !== "t" || !type) return { type: null, page: path };
  try {
    return { type: decodeURIComponent(type), page: `/${rest.join("/")}` };
  } catch {
    return { type: null, page: path };
  }
}
