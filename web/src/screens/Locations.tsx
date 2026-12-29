import { useState, type FormEvent } from "react";

import { api, messageOf } from "../api/client";
import { useLoad } from "../api/load";
import type { Location } from "../api/types";
import { Field } from "../forms/Field";
import { errorFor } from "../forms/errors";
import { useSave } from "../forms/useSave";
import { Confirm } from "../parts/Confirm";
import { ErrorNote } from "../parts/ErrorNote";
import { Heading } from "../parts/Heading";
import { NeedsConnection, ServerButton } from "../parts/ServerButton";
import { Sheet } from "../parts/Sheet";
import { StaleDialog } from "../parts/StaleDialog";
import { useUndo } from "../parts/useUndo";
import { unknownModule } from "../categories/unknown";
import { usePlace } from "../place";
import { Link } from "../router";
import { useSession } from "../session";

function Rename({ location, onDone, onClose }: {
  location: Location;
  onDone: () => void;
  onClose: () => void;
}) {
  const { users, locations } = useSession();
  const [name, setName] = useState(location.name);
  const form = useSave(["name"]);

  async function submit() {
    if (name.trim() === location.name) return onClose();
    await form.save(location.version, async (version) => {
      await api.patch(`/locations/${location.id}`, version, { name });
      onDone();
    });
  }

  return (
    <Sheet title="Rename location" onClose={onClose} onSubmit={() => void submit()} busy={form.busy}>
      <Field label="Name" error={errorFor(form.errors, "name")}>
        {(props) => (
          <input {...props} value={name} onChange={(event) => setName(event.target.value)} />
        )}
      </Field>
      <ErrorNote message={form.problem} />
      {form.stale ? (
        <StaleDialog
          stale={form.stale}
          words={{ module: unknownModule(""), users, locations }}
          onClose={form.dismiss}
          onKeepTheirs={onDone}
        />
      ) : null}
    </Sheet>
  );
}

export function Locations() {
  const { locations, refresh } = useSession();
  const { to } = usePlace();
  const counts = useLoad<Record<string, number>>("/locations/counts");
  const [name, setName] = useState("");
  const [problem, setProblem] = useState("");
  const [renaming, setRenaming] = useState<Location | null>(null);
  const [deleting, setDeleting] = useState<Location | null>(null);
  const changed = () => {
    void refresh();
    counts.reload();
  };
  const undo = useUndo(changed);

  async function add(event: FormEvent) {
    event.preventDefault();
    setProblem("");
    try {
      await api.post("/locations", { name });
      setName("");
      changed();
    } catch (error) {
      setProblem(messageOf(error));
    }
  }

  const held = (id: string) => {
    const number = counts.data?.[id] ?? 0;
    return `${number} ${number === 1 ? "item" : "items"}`;
  };

  return (
    <div className="page">
      <Heading>Locations</Heading>
      <form className="search-row" onSubmit={add}>
        <input
          aria-label="New location"
          placeholder="New location"
          value={name}
          onChange={(event) => setName(event.target.value)}
        />
        <ServerButton type="submit">Add location</ServerButton>
      </form>
      <NeedsConnection />
      <ErrorNote message={problem || counts.error?.message} />
      <ul className="list">
        {locations.map((location) => (
          <li key={location.id} className="wish">
            <span className="row-text">
              <b>
                <Link to={to(`/locations/${location.id}`)}>{location.name}</Link>
              </b>
              <small>{held(location.id)}</small>
            </span>
            <span className="actions">
              <ServerButton
                aria-label={`Rename ${location.name}`}
                onClick={() => setRenaming(location)}
              >
                Rename
              </ServerButton>
              <ServerButton
                className="danger-quiet"
                aria-label={`Delete ${location.name}`}
                onClick={() => setDeleting(location)}
              >
                Delete
              </ServerButton>
            </span>
          </li>
        ))}
        <li className="wish">
          <span className="row-text">
            <b>
              <Link to={to("/locations/none")}>No location</Link>
            </b>
            <small>{held("none")}</small>
          </span>
        </li>
      </ul>
      {renaming ? (
        <Rename
          location={renaming}
          onClose={() => setRenaming(null)}
          onDone={() => {
            setRenaming(null);
            changed();
          }}
        />
      ) : null}
      {deleting ? (
        <Confirm
          title={`Delete ${deleting.name}?`}
          message="It can be restored from the bin for 30 days."
          action="Delete"
          onClose={() => setDeleting(null)}
          onConfirm={() =>
            undo.remove(
              `/locations/${deleting.id}?version=${deleting.version}`,
              `Deleted ${deleting.name}`,
            )
          }
        />
      ) : null}
    </div>
  );
}
