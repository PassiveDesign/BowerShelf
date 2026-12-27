// Saved barcodes that still need details, and records that may be the same thing.
import { useCallback, useEffect, useRef, useState } from "react";

import { api, ApiError, messageOf } from "../api/client";
import { useLoad } from "../api/load";
import type { Candidate, Duplicate, Scan, SearchReply, Side } from "../api/types";
import { moduleFor } from "../categories";
import { current } from "../local/copy";
import { useLink } from "../local/link";
import type { Snapshot } from "../local/snapshot";
import { AddCopy } from "../parts/AddCopy";
import { Confirm } from "../parts/Confirm";
import { Empty } from "../parts/Empty";
import { ErrorNote } from "../parts/ErrorNote";
import { Matches } from "../parts/Matches";
import { NeedsConnection, ServerButton } from "../parts/ServerButton";
import { useUndo } from "../parts/useUndo";
import { personName } from "../people";
import { Link, navigate } from "../router";
import { barcodeLookups } from "../scan/Found";
import { useSession } from "../session";

/** How many are looked up without being asked. */
const AT_FIRST = 5;

type Lookup = ReturnType<typeof barcodeLookups>[number];

export interface Result {
  lookup: Lookup;
  reply?: SearchReply;
  problem?: string;
}

export type Results = Record<string, Result[]>; // by scan

/**
 * Look barcodes up one after another. A service that is busy or has no key stops the run,
 * and its sentence is returned.
 */
export async function lookUpInTurn(
  scans: readonly { id: string; code: string }[],
  lookups: readonly Lookup[],
  search: (lookup: Lookup, code: string) => Promise<SearchReply>,
  report: (scan: string, results: Result[]) => void,
): Promise<string> {
  for (const scan of scans) {
    const results: Result[] = [];
    for (const lookup of lookups) {
      try {
        results.push({ lookup, reply: await search(lookup, scan.code) });
      } catch (error) {
        const stops = ["lookup_busy", "lookup_not_configured"];
        if (error instanceof ApiError && stops.includes(error.code)) {
          return `${lookup.label}: ${error.message}`;
        }
        results.push({ lookup, problem: messageOf(error) });
      }
    }
    report(scan.id, results);
  }
  return "";
}

const search = (lookup: Lookup, code: string) =>
  api.post<SearchReply>(
    "/lookups/search",
    { category: lookup.category, lookup: lookup.key, by: "barcode", text: code },
    { quiet: true },
  );

/** Where "Add by hand" and "Use this" go: the form, filled in from the saved scan. */
export function addAddress(scan: Scan, fields: Record<string, string>): string {
  return `/add?${new URLSearchParams({
    ...fields,
    barcode: scan.code,
    owner: scan.owner,
    ...(scan.note ? { note: scan.note } : {}),
    scan: scan.id,
  })}`;
}

export interface Owned {
  id: string;
  name: string;
  category: string;
}

export function ScanItem({
  scan,
  results,
  owned,
  online,
  onLookUp,
  onAddCopy,
  onDismiss,
}: {
  scan: Scan;
  results?: Result[];
  owned: Owned[]; // titles that have this barcode by now
  online: boolean;
  onLookUp: () => void;
  onAddCopy: (title: Owned) => void;
  onDismiss: () => void;
}) {
  const { users, categories } = useSession();
  const byHand = categories.find((item) => moduleFor(item.key)?.barcodes)?.key;
  const use = (lookup: Lookup) => (candidate: Candidate, typed: string) =>
    navigate(
      addAddress(scan, {
        category: lookup.category,
        lookup: lookup.key,
        ref: candidate.ref,
        ...(typed.trim() ? { etched: typed.trim() } : {}),
      }),
    );
  const known = (lookup: Lookup) =>
    moduleFor(lookup.category)?.lookups?.find((item) => item.key === lookup.key);
  return (
    <li className="block">
      <h3>{scan.code}</h3>
      <p className="muted">
        {[
          `For ${personName(users, scan.owner)}`,
          `saved by ${personName(users, scan.user_id)}`,
          scan.waiting ? "waiting to upload" : "",
        ]
          .filter(Boolean)
          .join(" · ")}
      </p>
      {scan.note ? <p>{scan.note}</p> : null}
      {owned.map((title) => (
        <p key={title.id}>
          Now in the collection: <Link to={`/title/${title.id}`}>{title.name}</Link>{" "}
          {moduleFor(title.category) ? (
            <button type="button" onClick={() => onAddCopy(title)}>
              Add a copy
            </button>
          ) : null}
        </p>
      ))}
      {results?.map((result) => (
        <div key={`${result.lookup.category}-${result.lookup.key}`}>
          <ErrorNote message={result.problem} />
          {result.reply ? (
            <Matches
              category={result.lookup.category}
              lookup={result.lookup.key}
              reply={result.reply}
              credit={known(result.lookup)?.credit ?? ""}
              badge={known(result.lookup)?.badge}
              onUse={use(result.lookup)}
            />
          ) : null}
        </div>
      ))}
      <div className="actions">
        {online && !results ? (
          <button type="button" onClick={onLookUp}>
            Look up
          </button>
        ) : null}
        <Link
          className="button-link"
          to={addAddress(scan, byHand ? { category: byHand } : {})}
        >
          Add by hand
        </Link>
        <ServerButton disabled={scan.waiting} className="danger-quiet" onClick={onDismiss}>
          Dismiss
        </ServerButton>
      </div>
    </li>
  );
}

function Name({ side }: { side: Side }) {
  const { users } = useSession();
  return (
    <span>
      <Link to={`/title/${side.title_id}`}>{side.name}</Link>
      {side.owner ? ` (${personName(users, side.owner)}’s copy)` : ""}
    </span>
  );
}

export function Needs() {
  const { categories } = useSession();
  const { state, version } = useLink();
  const online = state === "online";
  const scans = useLoad<{ items: Scan[] }>("/scans");
  const flags = useLoad<{ items: Duplicate[] }>("/duplicates");
  const undo = useUndo(scans.reload);
  const [results, setResults] = useState<Results>({});
  const [stopped, setStopped] = useState("");
  const [problem, setProblem] = useState("");
  const [copy, setCopy] = useState<Snapshot>();
  const [dismissing, setDismissing] = useState<Scan | null>(null);
  const [adding, setAdding] = useState<{ scan: Scan; title: Owned } | null>(null);
  const asked = useRef(new Set<string>());

  useEffect(() => void current().then(setCopy), [version, scans.data]);

  const lookUp = useCallback(
    async (wanted: Scan[]) => {
      for (const scan of wanted) asked.current.add(scan.id);
      const report = (scan: string, found: Result[]) =>
        setResults((before) => ({ ...before, [scan]: found }));
      const sentence = await lookUpInTurn(wanted, barcodeLookups(categories), search, report);
      setStopped(sentence);
    },
    [categories],
  );

  const items = scans.data?.items;
  useEffect(() => {
    if (!online || !items || stopped) return;
    const first = items.slice(0, AT_FIRST).filter((scan) => !asked.current.has(scan.id));
    if (first.length) void lookUp(first);
  }, [online, items, stopped, lookUp]);

  async function keepBoth(flag: Duplicate) {
    setProblem("");
    try {
      await api.remove(`/duplicates/${flag.id}?version=${flag.version}`);
    } catch (error) {
      setProblem(messageOf(error));
    }
    flags.reload();
  }

  const ownedWith = (code: string): Owned[] =>
    [...(copy?.byBarcode.get(code) ?? [])].flatMap((id) => {
      const title = copy!.titles.get(id)!;
      return copy!.copiesOf.has(id)
        ? [{ id, name: title.name, category: title.category }]
        : [];
    });
  const module = adding ? moduleFor(adding.title.category) : undefined;

  return (
    <div className="page">
      <h1>Needs details</h1>
      <ErrorNote message={problem || scans.error?.message || flags.error?.message} />
      {items && items.length === 0 ? <Empty title="Nothing needs details" /> : null}
      {stopped ? <p role="status">{stopped}</p> : null}
      <NeedsConnection />
      <ul className="list">
        {items?.map((scan) => (
          <ScanItem
            key={scan.id}
            scan={scan}
            results={results[scan.id]}
            owned={ownedWith(scan.code)}
            online={online}
            onLookUp={() => {
              setStopped("");
              void lookUp([scan]);
            }}
            onAddCopy={(title) => setAdding({ scan, title })}
            onDismiss={() => setDismissing(scan)}
          />
        ))}
      </ul>
      {flags.data?.items.length ? (
        <section className="block">
          <h2>Possible duplicates</h2>
          <p className="muted">To remove one, open it and delete it as usual.</p>
          <ul className="list">
            {flags.data.items.map((flag) => (
              <li key={flag.id} className="wish">
                <span className="row-text">
                  <Name side={flag.first} />
                  <Name side={flag.second} />
                </span>
                <ServerButton onClick={() => void keepBoth(flag)}>Keep both</ServerButton>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      {dismissing ? (
        <Confirm
          title={`Dismiss ${dismissing.code}?`}
          message="It goes to the bin for 30 days."
          action="Dismiss"
          onClose={() => setDismissing(null)}
          onConfirm={() =>
            undo.remove(
              `/scans/${dismissing.id}?version=${dismissing.version}`,
              `Dismissed ${dismissing.code}`,
            )
          }
        />
      ) : null}
      {adding && module ? (
        <AddCopy
          title={{
            id: adding.title.id,
            name: adding.title.name,
            copies: copy?.copiesOf.get(adding.title.id) ?? [],
          }}
          module={module}
          scan={adding.scan.id}
          onDone={() => {
            setAdding(null);
            scans.reload();
          }}
          onClose={() => setAdding(null)}
        />
      ) : null}
    </div>
  );
}
