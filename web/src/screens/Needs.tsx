// Saved barcodes that still need details, and records that may be the same thing.
import { useCallback, useEffect, useRef, useState } from "react";

import { typePath } from "../addresses";
import { api, ApiError, messageOf } from "../api/client";
import { useLoad } from "../api/load";
import type { CategoryInfo, Duplicate, Scan, ScanReply, Side } from "../api/types";
import { moduleFor } from "../categories";
import { current } from "../local/copy";
import { useLink } from "../local/link";
import type { Snapshot } from "../local/snapshot";
import { AddCopy } from "../parts/AddCopy";
import { Confirm } from "../parts/Confirm";
import { Empty } from "../parts/Empty";
import { ErrorNote } from "../parts/ErrorNote";
import { Heading } from "../parts/Heading";
import { NeedsConnection, ServerButton } from "../parts/ServerButton";
import { useUndo } from "../parts/useUndo";
import { personName } from "../people";
import { usePlace } from "../place";
import { Link, navigate } from "../router";
import { addByHand, askScan } from "../scan/ask";
import { Result } from "../scan/Result";
import { useSession } from "../session";

/** How many are looked up without being asked. */
const AT_FIRST = 5;

/** What the server said about a saved barcode, or why it could not. */
export type Asked = { reply: ScanReply } | { problem: string };

export type Results = Record<string, Asked>; // by scan

// Going on would only meet the same again. A missing key or a spent allowance does not: it is
// one service's, the server refuses it without a call, and other codes may not need it.
const BUSY = "lookup_busy";

function busy(reply: ScanReply): string {
  const said = [...reply.found, ...(reply.shop ? [reply.shop] : [])];
  const one = said.find(({ problem }) => problem?.code === BUSY);
  return one ? `${one.label}: ${one.problem!.message}` : "";
}

/**
 * Look barcodes up one after another, and report what was said about each. A busy service
 * stops the run, and its sentence is returned.
 */
export async function lookUpInTurn(
  scans: readonly { id: string; code: string }[],
  ask: (code: string) => Promise<ScanReply>,
  report: (scan: string, asked: Asked) => void,
  missed: (scans: string[]) => void = () => {},
): Promise<string> {
  for (const [index, scan] of scans.entries()) {
    try {
      const reply = await ask(scan.code);
      report(scan.id, { reply });
      const sentence = busy(reply);
      if (sentence) return sentence;
    } catch (error) {
      if (error instanceof ApiError && error.code === BUSY) return error.message;
      // No answer says nothing about the code: it is asked again later.
      if (error instanceof ApiError && error.status === 0) {
        missed(scans.slice(index).map((left) => left.id));
        return "";
      }
      report(scan.id, { problem: messageOf(error) });
    }
  }
  return "";
}

/**
 * Where "Add by hand" and "Use this" go: the form, filled in from the saved scan. Without a
 * type among the fields, the one the code claims, or the question which it is.
 */
export function addAddress(
  scan: Scan,
  { category, ...fields }: Record<string, string>,
  categories: readonly CategoryInfo[] = [],
  type?: string | null,
): { to: string; words: string } {
  const all = {
    ...fields,
    barcode: scan.code,
    owner: scan.owner,
    ...(scan.note ? { note: scan.note } : {}),
    scan: scan.id,
  };
  if (category) return { to: typePath(category, "add", all), words: "Add by hand" };
  return addByHand(scan.code, categories, type, all);
}

export interface Owned {
  id: string;
  name: string;
  category: string;
}

export function ScanItem({
  scan,
  asked,
  owned,
  online,
  onLookUp,
  onAgain,
  onAddCopy,
  onDismiss,
}: {
  scan: Scan;
  asked?: Asked;
  owned: Owned[]; // titles that have this barcode by now
  online: boolean;
  onLookUp: () => void;
  onAgain: () => void;
  onAddCopy: (title: Owned) => void;
  onDismiss: () => void;
}) {
  const { users, categories } = useSession();
  const { type } = usePlace();
  const byHand = addAddress(scan, {}, categories, type);
  const label = (key: string) => categories.find((one) => one.key === key)?.label ?? key;
  // A busy service is worth asking again.
  const again = !!asked && "reply" in asked && busy(asked.reply) !== "";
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
          Now in the collection, in {label(title.category)}:{" "}
          <Link to={`/title/${title.id}`}>{title.name}</Link>{" "}
          {moduleFor(title.category) ? (
            <button type="button" onClick={() => onAddCopy(title)}>
              Add a copy
            </button>
          ) : null}
        </p>
      ))}
      {asked && "problem" in asked ? <ErrorNote message={asked.problem} /> : null}
      {asked && "reply" in asked ? (
        <Result
          reply={asked.reply}
          go={(fields) => navigate(addAddress(scan, fields).to)}
          onAgain={onAgain}
        />
      ) : null}
      <div className="actions">
        {online && (!asked || again) ? (
          <button type="button" onClick={onLookUp}>
            Look up
          </button>
        ) : null}
        <Link className="button-link" to={byHand.to}>
          {byHand.words}
        </Link>
        <ServerButton disabled={scan.waiting} className="danger-quiet" onClick={onDismiss}>
          Dismiss
        </ServerButton>
      </div>
    </li>
  );
}

function Name({ side }: { side: Side }) {
  const { users, categories } = useSession();
  const label = categories.find((one) => one.key === side.category)?.label ?? side.category;
  return (
    <span>
      {label}: <Link to={`/title/${side.title_id}`}>{side.name}</Link>
      {side.owner ? ` (${personName(users, side.owner)}’s copy)` : ""}
    </span>
  );
}

export function Needs() {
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
  const started = useRef(new Set<string>());

  useEffect(() => void current().then(setCopy), [version, scans.data]);

  const lookUp = useCallback(async (wanted: Scan[], shop: boolean, again = false) => {
    for (const scan of wanted) started.current.add(scan.id);
    const report = (scan: string, said: Asked) =>
      setResults((before) => ({ ...before, [scan]: said }));
    const ask = (code: string) => askScan(code, { shop, again });
    const missed = (ids: string[]) => {
      for (const id of ids) started.current.delete(id);
    };
    setStopped(await lookUpInTurn(wanted, ask, report, missed));
  }, []);

  const items = scans.data?.items;
  useEffect(() => {
    if (!online || !items || stopped) return;
    const first = items.slice(0, AT_FIRST).filter((scan) => !started.current.has(scan.id));
    // Without a press, the daily allowance of the shop titles is never spent.
    if (first.length) void lookUp(first, false);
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
      <Heading>Needs details</Heading>
      <ErrorNote message={problem || scans.error?.message || flags.error?.message} />
      {items && items.length === 0 ? <Empty title="Nothing needs details" /> : null}
      {stopped ? <p role="status">{stopped}</p> : null}
      <NeedsConnection />
      <ul className="list">
        {items?.map((scan) => (
          <ScanItem
            key={scan.id}
            scan={scan}
            asked={results[scan.id]}
            owned={ownedWith(scan.code)}
            online={online}
            onLookUp={() => {
              setStopped("");
              void lookUp([scan], true);
            }}
            onAgain={() => void lookUp([scan], true, true)}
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
