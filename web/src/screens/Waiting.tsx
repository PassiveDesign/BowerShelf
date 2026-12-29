// What was added on this phone and is not on the server yet.
import { useCallback, useEffect, useState } from "react";

import { database } from "../local/copy";
import type { Queued } from "../local/db";
import { useLink } from "../local/link";
import { discard, queued, retry } from "../local/queue";
import { countQueue, run, useSync } from "../local/sync";
import { Confirm } from "../parts/Confirm";
import { Empty } from "../parts/Empty";
import { Heading } from "../parts/Heading";
import { personName } from "../people";
import { Link } from "../router";
import { useSession } from "../session";

const KINDS: Record<Queued["type"], string> = {
  title: "Title",
  copy: "Copy",
  wishlist: "Wishlist entry",
  scan: "Scanned barcode",
};

const STATES: Record<Queued["state"], string> = {
  waiting: "Waiting to upload",
  refused: "Not accepted",
  sent: "Uploaded",
};

export function Waiting() {
  const { user, users } = useSession();
  const { version } = useLink();
  const { busy } = useSync();
  const [entries, setEntries] = useState<Queued[]>();
  const [dropping, setDropping] = useState<Queued | null>(null);

  const load = useCallback(async () => {
    const db = await database();
    setEntries(db ? await queued(db) : []);
  }, []);
  useEffect(() => void load(), [load, version, busy]);

  async function again(entry: Queued) {
    await retry((await database())!, entry.id);
    await load();
    await run();
  }

  return (
    <div className="page">
      <Heading>Waiting to upload</Heading>
      {entries && entries.length === 0 ? <Empty title="Nothing is waiting" /> : null}
      <ul className="list">
        {entries?.map((entry) => {
          const mine = entry.user_id === user.id;
          const name = entry.label || String(entry.data.code ?? "") || KINDS[entry.type];
          return (
            <li key={entry.id} className="wish">
              <span className="row-text">
                <b>{name}</b>
                <small>
                  {[KINDS[entry.type], personName(users, entry.user_id), STATES[entry.state]].join(
                    " · ",
                  )}
                </small>
                {entry.problem ? (
                  <small>
                    {[
                      entry.problem.message,
                      ...entry.problem.errors.map((error) => `${error.field}: ${error.message}`),
                    ].join(". ")}
                  </small>
                ) : null}
                {mine ? null : (
                  <small>Waiting for {personName(users, entry.user_id)} to sign in here</small>
                )}
              </span>
              {mine && entry.state === "refused" ? (
                <span className="actions">
                  <button type="button" onClick={() => void again(entry)}>
                    Try again
                  </button>
                  {entry.type === "title" ? (
                    <Link
                      className="button-link"
                      to={`/add?${new URLSearchParams({
                        category: String(entry.data.category),
                        waiting: entry.id,
                      })}`}
                    >
                      Correct
                    </Link>
                  ) : null}
                  <button type="button" className="danger-quiet" onClick={() => setDropping(entry)}>
                    Discard
                  </button>
                </span>
              ) : null}
            </li>
          );
        })}
      </ul>
      {dropping ? (
        <Confirm
          title="Discard this addition?"
          message="It is only on this phone and cannot be brought back."
          action="Discard"
          onClose={() => setDropping(null)}
          onConfirm={async () => {
            await discard((await database())!, dropping.id);
            await countQueue();
            await load();
          }}
        />
      ) : null}
    </div>
  );
}
