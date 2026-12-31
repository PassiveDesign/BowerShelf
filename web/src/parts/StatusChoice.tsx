// My status of a title, chosen in a sheet with what each word means, and the other person's.
import { useId, useState } from "react";

import { api, ApiError, messageOf } from "../api/client";
import type { Status, Title } from "../api/types";
import type { StatusSpec } from "../categories/contract";
import { personName } from "../people";
import { useSession } from "../session";
import { ErrorNote } from "./ErrorNote";
import { NeedsConnection, ServerButton } from "./ServerButton";
import { Sheet } from "./Sheet";
import { CHANGED_ELSEWHERE } from "./Stars";

export const NO_STATUS = "No status";

export const statusLabel = (statuses: readonly StatusSpec[], key: string | null) =>
  key === null ? NO_STATUS : (statuses.find((one) => one.key === key)?.label ?? key);

export function StatusChoice({
  title,
  statuses,
  onChanged,
}: {
  title: Title;
  statuses: readonly StatusSpec[];
  onChanged: () => void;
}) {
  const { user, users } = useSession();
  const name = useId();
  const mine = title.statuses.find((status) => status.user_id === user.id);
  const stored = mine?.status ?? null;
  const [open, setOpen] = useState<{ version: number; chosen: string | null } | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");

  async function save() {
    if (!open) return;
    setBusy(true);
    setProblem("");
    try {
      await api.put<Status>(`/titles/${title.id}/status`, {
        version: open.version,
        status: open.chosen,
      });
      setOpen(null);
    } catch (error) {
      setOpen(null);
      const stale = error instanceof ApiError && error.code === "stale_version";
      setProblem(stale ? CHANGED_ELSEWHERE : messageOf(error));
    }
    setBusy(false);
    onChanged();
  }

  const others = title.statuses.filter(
    (status) => status.user_id !== user.id && status.status !== null,
  );
  const choices: { key: string | null; label: string; meaning: string }[] = [
    ...statuses,
    { key: null, label: NO_STATUS, meaning: "" },
  ];

  return (
    <div className="status-choice">
      <div className="actions">
        <ServerButton
          disabled={title.waiting}
          onClick={() => {
            setProblem("");
            setOpen({ version: mine?.version ?? 0, chosen: stored });
          }}
        >
          My status: {statusLabel(statuses, stored)}
        </ServerButton>
      </div>
      <NeedsConnection />
      <ErrorNote message={problem} />
      {others.map((status) => (
        <p key={status.id}>
          {personName(users, status.user_id)}: {statusLabel(statuses, status.status)}
        </p>
      ))}
      {open ? (
        <Sheet title="My status" onClose={() => setOpen(null)} onSubmit={save} busy={busy}>
          <fieldset className="statuses">
            <legend className="visually-hidden">My status</legend>
            {choices.map((choice) => (
              <label key={choice.key ?? ""} className="check-row">
                <input
                  type="radio"
                  name={name}
                  checked={open.chosen === choice.key}
                  onChange={() => setOpen({ ...open, chosen: choice.key })}
                />
                <span className="row-text">
                  <b>{choice.label}</b>
                  {choice.meaning ? <small>{choice.meaning}</small> : null}
                </span>
              </label>
            ))}
          </fieldset>
        </Sheet>
      ) : null}
    </div>
  );
}
