// Keys for other programs: made here, shown once, and revoked here.
import { useRef, useState } from "react";

import { api, ApiError, messageOf, type FieldError } from "../api/client";
import { useLoad } from "../api/load";
import type { AppKey, NewAppKey } from "../api/types";
import { errorFor, unplaced } from "../forms/errors";
import { Field } from "../forms/Field";
import { copyFrom } from "../lib/clipboard";
import { showDay, today } from "../lib/days";
import { personName } from "../people";
import { useSession } from "../session";
import { Confirm } from "./Confirm";
import { Dialog } from "./Dialog";
import { ErrorNote } from "./ErrorNote";
import { NeedsConnection, ServerButton } from "./ServerButton";
import { Sheet } from "./Sheet";
import { giveBackTo } from "./useModal";

type Permission = AppKey["permissions"][number];

const CHOICES: readonly (readonly [Permission, string])[] = [
  ["read", "Read games and people"],
  ["record", "Record plays"],
];

function may(permissions: readonly Permission[]): string {
  if (permissions.length > 1) return "May read games and people, and record plays";
  return permissions[0] === "read" ? "May read games and people" : "May record plays";
}

/** The phone's own day of a moment the server noted. */
const dayOf = (moment: string) => showDay(today(new Date(moment)));

function NewKey({ onMade, onClose }: { onMade: (key: NewAppKey) => void; onClose: () => void }) {
  const [name, setName] = useState("");
  const [permissions, setPermissions] = useState<Permission[]>(["read", "record"]);
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<FieldError[]>([]);
  const [problem, setProblem] = useState("");

  async function submit() {
    setBusy(true);
    setErrors([]);
    setProblem("");
    try {
      onMade(await api.post<NewAppKey>("/keys", { name, permissions }, { quiet: true }));
    } catch (error) {
      if (error instanceof ApiError && error.errors.length) {
        setErrors(error.errors);
        setProblem(unplaced(error.errors, ["name"]));
      } else setProblem(messageOf(error));
      setBusy(false);
    }
  }

  return (
    <Sheet
      title="New app key"
      submitLabel="Make key"
      onClose={onClose}
      onSubmit={() => void submit()}
      busy={busy}
    >
      <Field
        label="Name"
        hint="The program's name. Plays it records show this"
        error={errorFor(errors, "name")}
      >
        {(props) => (
          <input
            {...props}
            type="text"
            autoComplete="off"
            maxLength={64}
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
        )}
      </Field>
      <fieldset className="people">
        <legend>What it may do</legend>
        {CHOICES.map(([permission, words]) => {
          const ticked = permissions.includes(permission);
          return (
            <label key={permission} className="check-row">
              <input
                type="checkbox"
                checked={ticked}
                disabled={ticked && permissions.length === 1}
                onChange={() =>
                  setPermissions(
                    ticked
                      ? permissions.filter((one) => one !== permission)
                      : [...permissions, permission],
                  )
                }
              />
              {words}
            </label>
          );
        })}
      </fieldset>
      <ErrorNote message={problem} />
    </Sheet>
  );
}

/** The one time a key is shown. It is held here only, and dropped on closing. */
function ShownOnce({ made, onClose }: { made: NewAppKey; onClose: () => void }) {
  const field = useRef<HTMLInputElement>(null);
  const [said, setSaid] = useState("");

  async function copy() {
    setSaid("");
    const done = await copyFrom(field.current!);
    setSaid(done ? "Copied" : "Could not copy. The key is selected: copy it yourself");
  }

  return (
    <Dialog title={`Key for ${made.name}`} onClose={onClose}>
      <p>Copy it now and give it to the program. It is not shown again.</p>
      <Field label="Key">
        {(props) => (
          <input
            {...props}
            ref={field}
            type="text"
            readOnly
            autoComplete="off"
            spellCheck={false}
            value={made.key}
          />
        )}
      </Field>
      <p role="status">{said}</p>
      <div className="dialog-actions">
        <button type="button" className="primary" onClick={() => void copy()}>
          Copy
        </button>
        <button type="button" onClick={onClose}>
          Done
        </button>
      </div>
    </Dialog>
  );
}

export function AppKeys() {
  const { user, users } = useSession();
  const { data, error, reload } = useLoad<{ items: AppKey[] }>("/keys");
  const [making, setMaking] = useState(false);
  const [made, setMade] = useState<NewAppKey | null>(null);
  const [revoking, setRevoking] = useState<AppKey | null>(null);
  const actions = useRef<HTMLDivElement>(null);

  return (
    <section className="block" aria-label="App keys">
      <h2>App keys</h2>
      <p>
        Another program, such as a score keeper, can use a key to read your board games and the
        names of the people here, and to record plays. It sees nothing else.
      </p>
      {/* Without a connection there is nothing wrong to report. */}
      <ErrorNote message={error && error.status !== 0 ? error.message : ""} />
      <ul className="list">
        {data?.items.map((key) => (
          <li key={key.id} className="candidate">
            <span className="row-text">
              <b>{key.name}</b>
              <small>
                Made by {personName(users, key.user_id)} on {dayOf(key.created_at)}
              </small>
              <small>
                {key.last_used_at ? `Last used ${dayOf(key.last_used_at)}` : "Never used"}
              </small>
              <small>{may(key.permissions)}</small>
            </span>
            {user.is_admin || key.user_id === user.id ? (
              <ServerButton
                className="danger-quiet"
                aria-label={`Revoke ${key.name}`}
                onClick={() => setRevoking(key)}
              >
                Revoke
              </ServerButton>
            ) : null}
          </li>
        ))}
      </ul>
      <div className="actions" ref={actions}>
        <ServerButton onClick={() => setMaking(true)}>New key</ServerButton>
      </div>
      <NeedsConnection />
      {making ? (
        <NewKey
          onClose={() => setMaking(false)}
          onMade={(key) => {
            setMaking(false);
            setMade(key);
          }}
        />
      ) : null}
      {made ? (
        <ShownOnce
          made={made}
          onClose={() => {
            setMade(null);
            reload();
          }}
        />
      ) : null}
      {revoking ? (
        <Confirm
          title={`Revoke ${revoking.name}?`}
          message="It stops working at once. The plays it recorded stay."
          action="Revoke"
          onClose={() => setRevoking(null)}
          onConfirm={async () => {
            await api.remove(`/keys/${revoking.id}`);
            // Its row goes, and the button that opened this with it.
            giveBackTo(actions.current?.querySelector("button") ?? null);
            reload();
          }}
        />
      ) : null}
    </section>
  );
}
