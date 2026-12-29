// What one barcode is. The copy on this phone is asked first, connection or not.
import { useCallback, useEffect, useState } from "react";

import { typePath } from "../addresses";
import { api, messageOf } from "../api/client";
import type { ListItem, Page, ScanFound, ScanReply } from "../api/types";
import { moduleFor } from "../categories";
import { newId } from "../forms/drafts";
import { add, SAVED_HERE } from "../local/add";
import { current } from "../local/copy";
import { useLink } from "../local/link";
import type { Snapshot } from "../local/snapshot";
import { useSync } from "../local/sync";
import { AddCopy } from "../parts/AddCopy";
import { ErrorNote } from "../parts/ErrorNote";
import { useToast } from "../parts/Toast";
import { personName } from "../people";
import { Link, navigate } from "../router";
import { useSession } from "../session";
import { addByHand, askScan } from "./ask";
import { Result } from "./Result";

export interface Held {
  id: string;
  name: string;
  category: string;
  owners: string[];
  places: string[]; // location ids
  wantedBy: string[];
}

export interface Known {
  /** Undefined while looking, null when this phone has no copy yet. */
  titles: Held[] | null | undefined;
  savedForLater: boolean;
}

/** What the copy on the phone, with its queue, says about a code. */
export function knownAbout(code: string, copy: Snapshot | undefined): Known {
  if (!copy) return { titles: null, savedForLater: false };
  const titles = [...(copy.byBarcode.get(code) ?? [])].map((id) => {
    const title = copy.titles.get(id)!;
    const copies = copy.copiesOf.get(id) ?? [];
    return {
      id,
      name: title.name,
      category: title.category,
      owners: [...new Set(copies.map((item) => item.owner))],
      places: [...new Set(copies.flatMap((item) => item.location_id ?? []))],
      wantedBy: (copy.entriesOf.get(id) ?? []).map((entry) => entry.user_id),
    };
  });
  return { titles, savedForLater: copy.scans.some((scan) => scan.code === code) };
}

/** The other services' answer, beside the first one, which stays on the page. */
interface Wider {
  after: ScanReply;
  found?: ScanFound[];
  problem?: string;
}

/** The server's one answer about a code this phone does not know. */
function Scanned({ code, type }: { code: string; type?: string }) {
  const [answer, setAnswer] = useState<{ reply: ScanReply; again: boolean }>();
  const [wider, setWider] = useState<Wider>();
  const [problem, setProblem] = useState("");
  const [again, setAgain] = useState(false);
  const [turn, setTurn] = useState(0);
  useEffect(() => {
    let left = false;
    setProblem("");
    askScan(code, { again, type }).then(
      (reply) => !left && setAnswer({ reply, again }),
      (error: unknown) => !left && setProblem(messageOf(error)),
    );
    return () => {
      left = true;
    };
  }, [code, type, again, turn]);

  if (problem) {
    return (
      <>
        <ErrorNote message={problem} />
        <div>
          <button type="button" onClick={() => setTurn((value) => value + 1)}>
            Try again
          </button>
        </div>
      </>
    );
  }
  if (!answer || answer.again !== again) return <p role="status">Looking it up…</p>;
  const { reply } = answer;

  // The type's own list had nothing: the others are asked now, and never the shop again.
  function goWider() {
    const beside = (more: Omit<Wider, "after">) =>
      setWider((now) => (now?.after === reply ? { after: reply, ...more } : now));
    setWider({ after: reply });
    askScan(code, { again: answer!.again, shop: false, keep: true }).then(
      (told) => beside({ found: told.found }),
      (error: unknown) => beside({ problem: messageOf(error) }),
    );
  }

  return (
    <Result
      reply={reply}
      type={type}
      onNothing={type === undefined ? undefined : goWider}
      wider={wider?.after === reply ? { ...wider, onRetry: goWider } : undefined}
      // One or many, none is taken for the person.
      go={({ category, ...fields }) =>
        navigate(typePath(category!, "add", { ...fields, barcode: code }))
      }
      onAgain={() => setAgain(true)}
    />
  );
}

function SaveForLater({
  code,
  offline,
  type,
}: {
  code: string;
  offline: boolean;
  type?: string;
}) {
  const { user, users, categories } = useSession();
  const toast = useToast();
  const [id] = useState(newId);
  const [owner, setOwner] = useState(user.id);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [problem, setProblem] = useState("");

  async function save() {
    setBusy(true);
    setProblem("");
    try {
      const data = { code, owner, note: note.trim() || null };
      const how = await add({ type: "scan", id, data, user_id: user.id, label: code });
      setSaved(true);
      toast({ text: how === "added" ? "Saved for later" : SAVED_HERE });
    } catch (error) {
      setProblem(messageOf(error));
    }
    setBusy(false);
  }

  const byHand = addByHand(code, categories, type, {
    barcode: code,
    owner,
    ...(note.trim() ? { note: note.trim() } : {}),
  });

  return (
    <section className="block">
      {offline ? null : <h3>Not sure what it is?</h3>}
      <div className="field">
        <label htmlFor="scan-owner">Owner</label>
        <select id="scan-owner" value={owner} onChange={(event) => setOwner(event.target.value)}>
          <option value="shared">Shared</option>
          {users.map((person) => (
            <option key={person.id} value={person.id}>
              {person.display_name}
            </option>
          ))}
        </select>
      </div>
      <div className="field">
        <label htmlFor="scan-note">Note</label>
        <input id="scan-note" value={note} onChange={(event) => setNote(event.target.value)} />
      </div>
      <ErrorNote message={problem} />
      <div className="actions">
        <button
          type="button"
          className={offline ? "primary" : undefined}
          disabled={busy || saved}
          onClick={() => void save()}
        >
          Save for later
        </button>
        <Link className="button-link" to={byHand.to}>
          {byHand.words}
        </Link>
      </div>
    </section>
  );
}

export function FoundView({
  code,
  known,
  online,
  type,
  onAddCopy,
}: {
  code: string;
  known: Known;
  online: boolean;
  /** Where it was scanned from. */
  type?: string;
  onAddCopy: (title: Held) => void;
}) {
  const { users, locations, categories } = useSession();
  const { titles, savedForLater } = known;
  if (titles === undefined) return <p role="status">Looking…</p>;
  const owned = titles?.filter((title) => title.owners.length) ?? [];
  const wanted = titles?.filter((title) => !title.owners.length && title.wantedBy.length) ?? [];
  const people = (ids: string[]) => ids.map((id) => personName(users, id)).join(", ");
  const places = (ids: string[]) =>
    ids.flatMap((id) => locations.find((one) => one.id === id)?.name ?? []).join(", ");
  // Every type is checked, so each find says which it is in.
  const label = (key: string) => categories.find((one) => one.key === key)?.label ?? key;
  return (
    <section className="block" aria-label="Result">
      <p className="muted">Barcode {code}</p>
      {titles === null && online ? <p role="status">This phone has no copy yet</p> : null}
      {savedForLater ? <p role="status">This barcode is already saved for later</p> : null}
      {owned.length ? (
        <>
          <h2>You own this</h2>
          <ul className="list">
            {owned.map((title) => (
              <li key={title.id} className="wish">
                <span className="row-text">
                  <b>
                    <Link to={`/title/${title.id}`}>{title.name}</Link>
                  </b>
                  <small>
                    {[label(title.category), people(title.owners), places(title.places)]
                      .filter(Boolean)
                      .join(" · ")}
                  </small>
                </span>
                {moduleFor(title.category) ? (
                  <button type="button" onClick={() => onAddCopy(title)}>
                    Add a copy
                  </button>
                ) : null}
              </li>
            ))}
          </ul>
        </>
      ) : null}
      {wanted.map((title) => (
        <p key={title.id}>
          On {title.wantedBy.map((id) => `${personName(users, id)}’s`).join(" and ")} wishlist, in{" "}
          {label(title.category)}:{" "}
          <Link to={`/title/${title.id}`}>{title.name}</Link>
        </p>
      ))}
      {!owned.length && !wanted.length ? (
        <>
          {/* Keys of their own: two siblings with one key can leave the first one behind. */}
          {online && titles !== null ? (
            <Scanned key={`ask ${code}`} code={code} type={type} />
          ) : null}
          {online ? null : (
            <p role="status">
              {titles === null
                ? "This phone has no copy yet, so it cannot say whether you own this."
                : "This barcode is not in the collection on this phone, and it cannot be looked " +
                  "up now. Save it for later, or add it by hand."}
            </p>
          )}
          <SaveForLater key={`save ${code}`} code={code} offline={!online} type={type} />
        </>
      ) : null}
    </section>
  );
}

export function Found({ code, type }: { code: string; type?: string }) {
  const { version, state } = useLink();
  const { busy } = useSync();
  const [known, setKnown] = useState<Known & { code: string }>();
  const [adding, setAdding] = useState<Held | null>(null);
  const [copies, setCopies] = useState<Snapshot | undefined>();

  const load = useCallback(async () => {
    const copy = await current();
    let found = knownAbout(code, copy);
    setCopies(copy);
    // Not on the phone: the server may have had it added since the last sync.
    if (state === "online" && found.titles && !found.titles.length) {
      try {
        const page = await api.fetch<Page<ListItem>>(`/titles?barcode=${code}`, undefined, 5000);
        const titles = page.items.map((item) => ({
          id: item.id,
          name: item.name,
          category: item.category,
          owners: item.summary.owners,
          places: item.summary.location_ids,
          wantedBy: item.summary.wanted_by,
        }));
        found = { ...found, titles };
      } catch {
        // The phone's answer stands.
      }
    }
    setKnown({ ...found, code });
  }, [code, state]);
  useEffect(() => void load(), [load, version, busy]);

  const title = adding && {
    id: adding.id,
    name: adding.name,
    copies: copies?.copiesOf.get(adding.id) ?? [],
  };
  const module = adding ? moduleFor(adding.category) : undefined;
  return (
    <>
      <FoundView
        code={code}
        known={known?.code === code ? known : { titles: undefined, savedForLater: false }}
        online={state === "online"}
        type={type}
        onAddCopy={setAdding}
      />
      {title && module ? (
        <AddCopy
          title={title}
          module={module}
          onDone={() => {
            setAdding(null);
            void load();
          }}
          onClose={() => setAdding(null)}
        />
      ) : null}
    </>
  );
}
