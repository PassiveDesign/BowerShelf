// What is in one location, with moving several at once.
import { useState } from "react";

import { api, ApiError, messageOf } from "../api/client";
import { useLoad } from "../api/load";
import type { LocatedCopy, Page } from "../api/types";
import { moduleFor } from "../categories";
import { Dialog } from "../parts/Dialog";
import { Empty } from "../parts/Empty";
import { ErrorNote } from "../parts/ErrorNote";
import { Heading } from "../parts/Heading";
import { Pager } from "../parts/Pager";
import { NeedsConnection, ServerButton } from "../parts/ServerButton";
import { useToast } from "../parts/Toast";
import { personName } from "../people";
import { Link } from "../router";
import { useSession } from "../session";

const SIZE = 500; // the most that can be moved at once

export function LocationPage({ id }: { id: string }) {
  const { users, locations, categories } = useSession();
  const toast = useToast();
  const [offset, setOffset] = useState(0);
  const { data, error, reload } = useLoad<Page<LocatedCopy>>(
    `/copies?location_id=${encodeURIComponent(id)}&limit=${SIZE}&offset=${offset}`,
  );
  const [chosen, setChosen] = useState<ReadonlySet<string>>(new Set());
  const [moving, setMoving] = useState(false);
  const [target, setTarget] = useState("");
  const [problem, setProblem] = useState("");
  const name =
    id === "none" ? "No location" : (locations.find((one) => one.id === id)?.name ?? "Location");
  const items = data?.items ?? [];
  const picked = items.filter((item) => chosen.has(item.id));

  async function move() {
    setProblem("");
    try {
      await api.post("/copies/move", {
        copies: picked.map(({ id, version }) => ({ id, version })),
        location_id: target || null,
      });
      toast({ text: `Moved ${picked.length}` });
    } catch (failure) {
      const stale = failure instanceof ApiError && failure.code === "stale_copies";
      setProblem(
        stale
          ? "Someone else changed some of these first, so nothing was moved. The list is up to date now."
          : messageOf(failure),
      );
    }
    setMoving(false);
    setChosen(new Set());
    reload();
  }

  const toggle = (copyId: string, on: boolean) => {
    const next = new Set(chosen);
    if (on) next.add(copyId);
    else next.delete(copyId);
    setChosen(next);
  };

  return (
    <div className="page">
      <Heading>{name}</Heading>
      <ErrorNote message={problem || error?.message} />
      {data && data.total === 0 ? <Empty title="Nothing here" /> : null}
      {items.length > 0 ? (
        <div className="actions">
          <button
            type="button"
            onClick={() =>
              setChosen(
                picked.length === items.length ? new Set() : new Set(items.map((item) => item.id)),
              )
            }
          >
            {picked.length === items.length ? "Select none" : "Select all"}
          </button>
          <ServerButton
            className="primary"
            disabled={picked.length === 0}
            onClick={() => {
              setTarget("");
              setMoving(true);
            }}
          >
            Move to…
          </ServerButton>
          <span className="muted">{picked.length} selected</span>
        </div>
      ) : null}
      <NeedsConnection />
      <ul className="list">
        {items.map((item) => (
          <li key={item.id} className="check-row">
            <input
              type="checkbox"
              aria-label={`Select ${item.title.name}`}
              checked={chosen.has(item.id)}
              onChange={(event) => toggle(item.id, event.target.checked)}
            />
            <span className="row-text">
              <b>
                <Link to={`/title/${item.title.id}`}>{item.title.name}</Link>
              </b>
              <small>
                {[
                  categories.find((one) => one.key === item.title.category)?.label ??
                    item.title.category,
                  personName(users, item.owner),
                  moduleFor(item.title.category)?.condition(item),
                  item.quantity > 1 ? `×${item.quantity}` : "",
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </small>
            </span>
          </li>
        ))}
      </ul>
      <Pager
        offset={offset}
        size={SIZE}
        total={data?.total ?? 0}
        onChange={(next) => {
          setChosen(new Set());
          setOffset(next);
        }}
      />
      {moving ? (
        <Dialog title={`Move ${picked.length}`} onClose={() => setMoving(false)}>
          <div className="field">
            <label htmlFor="target">Move to</label>
            <select id="target" value={target} onChange={(event) => setTarget(event.target.value)}>
              <option value="">No location</option>
              {locations.map((location) => (
                <option key={location.id} value={location.id}>
                  {location.name}
                </option>
              ))}
            </select>
          </div>
          <div className="dialog-actions">
            <button type="button" onClick={() => setMoving(false)}>
              Cancel
            </button>
            <ServerButton className="primary" onClick={() => void move()}>
              Move
            </ServerButton>
          </div>
        </Dialog>
      ) : null}
    </div>
  );
}
