// The quick screen: one game without a status after another, a status with one tap.
import { useEffect, useRef, useState } from "react";

import { typePath } from "../addresses";
import { api, ApiError, messageOf } from "../api/client";
import type { Status, Title, Unsorted } from "../api/types";
import { moduleFor } from "../categories";
import { showDay } from "../lib/days";
import { fromSteam } from "../lib/playtime";
import { useLink } from "../local/link";
import { Cover } from "../parts/Cover";
import { ErrorNote } from "../parts/ErrorNote";
import { Heading } from "../parts/Heading";
import { NeedsConnection } from "../parts/ServerButton";
import { statusLabel } from "../parts/StatusChoice";
import { CHANGED_ELSEWHERE } from "../parts/Stars";
import { pickQuery } from "../pick/address";
import { personName } from "../people";
import { Link, navigate } from "../router";
import { useSession } from "../session";

const number = new Intl.NumberFormat("en-AU");

/** What the server is asked: the filters of the Collection page, all but my status. */
export function unsortedPath(type: string, query: URLSearchParams): string {
  const filters = new URLSearchParams(query);
  filters.delete("mine");
  return `/unsorted?${pickQuery(type, filters)}`;
}

interface Queue {
  ids: string[];
  again: number; // where those played since begin
}

/** What was done to a game, for Undo. A skip saved nothing. */
type Done = { id: string; saved?: { version: number; before: string | null } };

export function SortOut({ type, query }: { type: string; query: URLSearchParams }) {
  const module = moduleFor(type)!;
  const statuses = module.statuses!;
  const { user, users } = useSession();
  const offline = useLink().state !== "online";
  const path = unsortedPath(type, query);
  // Read once: what a tap takes out of the server's list stays in this one, for Undo.
  const [queue, setQueue] = useState<Queue>();
  const [at, setAt] = useState(0);
  const [title, setTitle] = useState<Title>();
  const [history, setHistory] = useState<Done[]>([]);
  const [problem, setProblem] = useState("");
  const [said, setSaid] = useState("");
  const [busy, setBusy] = useState(false);
  const [turn, setTurn] = useState(0); // of Try again
  const going = useRef(false);
  const fetched = useRef(new Map<string, Promise<Title>>());

  function read(id: string): Promise<Title> {
    let found = fetched.current.get(id);
    if (!found) {
      found = api.get<Title>(`/titles/${id}`);
      fetched.current.set(id, found);
      found.catch(() => fetched.current.delete(id));
    }
    return found;
  }

  useEffect(() => {
    const abort = new AbortController();
    setQueue(undefined);
    setAt(0);
    setHistory([]);
    fetched.current.clear();
    api.get<Unsorted>(path, abort.signal).then(
      ({ ids, again }) => {
        if (!abort.signal.aborted) setQueue({ ids: [...ids, ...again], again: ids.length });
      },
      (error: unknown) => {
        if (!abort.signal.aborted) setProblem(messageOf(error));
      },
    );
    return () => abort.abort();
  }, [path, turn]);

  const id = queue?.ids[at];
  useEffect(() => {
    if (!id) return;
    let left = false;
    setTitle(undefined);
    read(id).then(
      (found) => {
        if (left) return;
        setTitle(found);
        // The next one is fetched ahead.
        const next = queue!.ids[at + 1];
        if (next) read(next).catch(() => {});
      },
      (error: unknown) => {
        if (left) return;
        if (error instanceof ApiError && error.status === 404) {
          // Deleted meanwhile: it is not one to go through.
          setQueue({
            ids: queue!.ids.filter((one) => one !== id),
            again: queue!.again - (at < queue!.again ? 1 : 0),
          });
        } else setProblem(messageOf(error));
      },
    );
    return () => void (left = true);
  }, [id, turn]);

  const mine = title?.statuses.find((status) => status.user_id === user.id);
  const shown = title?.id === id ? title : undefined;
  const left = queue ? queue.ids.length - at : 0;

  async function choose(status: string) {
    if (!shown || going.current) return;
    going.current = true;
    setBusy(true);
    setProblem("");
    try {
      const saved = await api.put<Status>(`/titles/${shown.id}/status`, {
        version: mine?.version ?? 0,
        status,
      });
      fetched.current.delete(shown.id); // its version has moved
      const before = mine?.status ?? null;
      setHistory([...history, { id: shown.id, saved: { version: saved.version, before } }]);
      setSaid(`${shown.name}: ${statusLabel(statuses, status)}`);
      setAt(at + 1);
    } catch (error) {
      if (error instanceof ApiError && error.code === "stale_version") {
        fetched.current.delete(shown.id);
        setTitle(await read(shown.id).catch(() => shown));
        setProblem(CHANGED_ELSEWHERE);
      } else setProblem(messageOf(error));
    }
    going.current = false;
    setBusy(false);
  }

  function skip() {
    if (!shown || going.current) return;
    setProblem("");
    setHistory([...history, { id: shown.id }]);
    setSaid(`Skipped ${shown.name}`);
    setAt(at + 1);
  }

  async function undo() {
    const last = history[history.length - 1];
    if (!last || going.current) return;
    going.current = true;
    setBusy(true);
    setProblem("");
    try {
      if (last.saved) {
        await api.put(`/titles/${last.id}/status`, {
          version: last.saved.version,
          status: last.saved.before,
        });
        fetched.current.delete(last.id);
      }
      setHistory(history.slice(0, -1));
      setSaid("Undone");
      setAt(queue!.ids.indexOf(last.id));
    } catch (error) {
      const stale = error instanceof ApiError && error.code === "stale_version";
      setProblem(stale ? CHANGED_ELSEWHERE : messageOf(error));
    }
    going.current = false;
    setBusy(false);
  }

  const owner = query.get("owner") ?? "";
  const setOwner = (value: string) => {
    const next = new URLSearchParams(query);
    if (value) next.set("owner", value);
    else next.delete("owner");
    navigate(typePath(type, "p/statuses", next), { replace: true });
  };
  const off = offline || busy || !shown;

  return (
    <div className="page sort-out">
      <Heading>Go through games</Heading>
      <div className="filters">
        <label>
          Owner
          <select value={owner} onChange={(event) => setOwner(event.target.value)}>
            <option value="">Anyone</option>
            <option value="shared">Shared</option>
            {users.map((one) => (
              <option key={one.id} value={one.id}>
                {one.display_name}
              </option>
            ))}
          </select>
        </label>
      </div>
      {queue ? <p className="muted">{number.format(left)} left</p> : null}
      <NeedsConnection />
      {problem ? (
        <div>
          <ErrorNote message={problem} />
          {!queue || (id && !shown) ? (
            <button
              type="button"
              onClick={() => {
                setProblem("");
                setTurn(turn + 1);
              }}
            >
              Try again
            </button>
          ) : null}
        </div>
      ) : null}
      {queue && !id ? (
        <div className="empty small">
          <h2>Nothing left to go through</h2>
          <Link className="button-link primary" to={typePath(type)}>
            Back to Collection
          </Link>
        </div>
      ) : null}
      {id && queue && at >= queue.again ? (
        <h2>In your Backlog, but played since</h2>
      ) : null}
      {shown ? (
        <div className="title-head">
          <Cover key={shown.id} cover={shown.cover} name={shown.name} large />
          <div>
            <h2>
              <Link to={`/title/${shown.id}`}>{shown.name}</Link>
            </h2>
            <p className="muted">
              {[shown.details.platform, shown.year].filter(Boolean).join(" · ")}
            </p>
            <p>
              {[...new Set(shown.copies.map((copy) => copy.owner))]
                .map((one) => personName(users, one))
                .join(", ")}
            </p>
            {shown.plays[0] ? (
              <p>
                {module.plays!.last} {showDay(shown.plays[0].played_on)}
              </p>
            ) : null}
            {fromSteam(shown.playtimes ?? [], users).map((line) => (
              <p key={line}>{line}</p>
            ))}
          </div>
        </div>
      ) : id ? (
        <p className="muted">Loading…</p>
      ) : null}
      {id ? (
        <ul className="choices-list">
          {statuses.map((status) => (
            <li key={status.key}>
              <button type="button" disabled={off} onClick={() => void choose(status.key)}>
                <b>{status.label}</b>
                <small>{status.meaning}</small>
              </button>
            </li>
          ))}
        </ul>
      ) : null}
      <div className="actions">
        {id ? (
          <button type="button" disabled={busy || !shown} onClick={skip}>
            Skip
          </button>
        ) : null}
        {history.length ? (
          <button type="button" disabled={busy} onClick={() => void undo()}>
            Undo
          </button>
        ) : null}
      </div>
      <p className="visually-hidden" role="status">
        {said}
      </p>
    </div>
  );
}
