// What narrows the picker is in its address, written as on Collection.
const KEPT = ["q", "owner", "location", "mine", "rated"];
export const DETAIL = "f.";

/** What Collection passes on: the search as typed and the filters, not the status or the sort. */
export function carried(query: URLSearchParams, typed: string): URLSearchParams {
  const kept = new URLSearchParams();
  if (typed) kept.set("q", typed);
  for (const [name, value] of query) {
    const narrows = ["owner", "location", "mine", "rated"].includes(name) || name.startsWith(DETAIL);
    if (value && narrows) kept.append(name, value);
  }
  return kept;
}

export const narrowed = (query: URLSearchParams) =>
  [...query].some(([name, value]) => value && (KEPT.includes(name) || name.startsWith(DETAIL)));

/** What the server is asked. */
export function pickQuery(type: string, query: URLSearchParams): URLSearchParams {
  const asked = new URLSearchParams({ category: type });
  for (const [name, value] of query) {
    if (!value) continue;
    if (name === "q" || name === "owner" || name === "rated") asked.set(name, value);
    else if (name === "mine") asked.set("play_status", value);
    else if (name === "location") asked.set("location_id", value);
    else if (name.startsWith(DETAIL)) {
      asked.append("filter", `${name.slice(DETAIL.length)}:${value}`);
    }
  }
  return asked;
}
