import { useEffect, useState, type FormEvent } from "react";

import { api, ApiError, messageOf, type FieldError } from "../api/client";
import { useLoad } from "../api/load";
import type { CoverCounts, Service } from "../api/types";
import { errorFor, unplaced } from "../forms/errors";
import { Field } from "../forms/Field";
import { current, database } from "../local/copy";
import { useSync } from "../local/sync";
import { queued } from "../local/queue";
import { AppKeys } from "../parts/AppKeys";
import { Backups } from "../parts/Backups";
import { Confirm } from "../parts/Confirm";
import { Export } from "../parts/Export";
import { ErrorNote } from "../parts/ErrorNote";
import { Heading } from "../parts/Heading";
import { NeedsConnection, ServerButton } from "../parts/ServerButton";
import { when } from "../parts/SyncBanner";
import { useToast } from "../parts/Toast";
import { useSession } from "../session";
import { getChoice, setChoice, type Choice } from "../theme";

const FIELDS = ["username", "display_name", "password"];
const NOBODY = { username: "", display_name: "", password: "" };

function AddPerson() {
  const { refresh } = useSession();
  const toast = useToast();
  const [form, setForm] = useState(NOBODY);
  const [errors, setErrors] = useState<FieldError[]>([]);
  const [problem, setProblem] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    setErrors([]);
    setProblem("");
    try {
      await api.post("/users", form);
      setForm(NOBODY);
      toast({ text: `${form.display_name} can now sign in` });
      await refresh();
    } catch (error) {
      if (error instanceof ApiError && error.errors.length) {
        setErrors(error.errors);
        setProblem(unplaced(error.errors, FIELDS));
      } else setProblem(messageOf(error));
    }
  }

  const input = (name: keyof typeof form, label: string, type: string, hint?: string) => (
    <Field label={label} hint={hint} error={errorFor(errors, name)}>
      {(props) => (
        <input
          {...props}
          type={type}
          autoComplete={type === "password" ? "new-password" : "off"}
          value={form[name]}
          onChange={(event) => setForm({ ...form, [name]: event.target.value })}
        />
      )}
    </Field>
  );

  return (
    <form className="block" onSubmit={submit} noValidate>
      <h3>Add a person</h3>
      <div className="pair">
        {input("username", "Their username", "text")}
        {input("display_name", "Their display name", "text")}
        {input("password", "Their password", "password", "15 characters or more")}
      </div>
      <ErrorNote message={problem} />
      <div>
        <ServerButton type="submit">Add person</ServerButton>
      </div>
    </form>
  );
}

const STATES: Record<Service["state"], string> = {
  no_key: "Not set up",
  unused: "Not used yet",
  ok: "Working",
  busy: "Busy, try again later",
  refused: "The key was not accepted",
  failed: "Did not answer properly",
};

function keyWords(service: Service): string {
  if (service.needs.length === 0) return "No key needed";
  return service.configured ? "Key set" : `No key. Set ${service.needs.join(" and ")}`;
}

function Lookups() {
  const { data, error, reload } = useLoad<Service[]>("/lookups");
  const [checking, setChecking] = useState("");
  const [problem, setProblem] = useState("");

  async function check(key: string) {
    setChecking(key);
    setProblem("");
    try {
      await api.post(`/lookups/${key}/check`);
    } catch (failure) {
      setProblem(messageOf(failure));
    }
    setChecking("");
    reload();
  }

  return (
    <section className="block">
      <h2>Lookups</h2>
      <ErrorNote message={error?.message ?? problem} />
      <ul className="list">
        {data?.map((service) => (
          <li key={service.key} className="candidate">
            <span className="row-text">
              <b>{service.label}</b>
              <small>
                {keyWords(service)} · {STATES[service.state]}
              </small>
              {service.notice ? <small>{service.notice}</small> : null}
              {service.stores_covers == null ? null : (
                <small>Saved covers: {service.stores_covers ? "on" : "off"}</small>
              )}
            </span>
            <ServerButton
              aria-label={`Check ${service.label}`}
              disabled={checking !== ""}
              onClick={() => void check(service.key)}
            >
              Check
            </ServerButton>
          </li>
        ))}
      </ul>
      <CoverLine />
    </section>
  );
}

/** How the covers stand. Only the server is asked, and it asks no service. */
function CoverLine() {
  const { data } = useLoad<CoverCounts>("/covers");
  if (!data) return null;
  const { waiting, not_found, failed = 0, unreachable = [] } = data;
  return (
    <>
      <p>
        {waiting || not_found || failed
          ? `Covers: ${waiting} waiting, ${not_found} not found, ${failed} could not be fetched.`
          : "No covers are waiting."}
      </p>
      {unreachable.map((service) => (
        <p key={service.key}>
          {service.label} cannot be reached at present. Its covers go on waiting and are tried
          again by themselves.
        </p>
      ))}
    </>
  );
}

/** The copy on this phone. */
function ThisPhone() {
  const { syncedAt, busy, picturesFull } = useSync();
  const [titles, setTitles] = useState<number | null>(null);
  const [kept, setKept] = useState<boolean | null>(null);
  useEffect(() => {
    void current().then((copy) => setTitles(copy?.titles.size ?? null));
    void navigator.storage?.persisted?.().then(setKept, () => setKept(null));
  }, [busy]);
  return (
    <section className="block">
      <h2>This phone</h2>
      <dl className="facts-list">
        <dt>Last synced</dt>
        <dd>{syncedAt ? when(syncedAt) : "Not yet"}</dd>
        <dt>Titles held</dt>
        <dd>{titles ?? "None"}</dd>
        <dt>Kept by the browser</dt>
        <dd>
          {kept ? "Promised" : "Not promised: it may clear them when short of room"}
        </dd>
      </dl>
      {picturesFull ? <p>There was no room for every cover picture.</p> : null}
    </section>
  );
}

export function Settings() {
  const { user, users, settings, signOut } = useSession();
  const [theme, setTheme] = useState<Choice>(getChoice);
  const [problem, setProblem] = useState("");
  const [leaving, setLeaving] = useState(0); // additions that would stay behind
  const leave = () => signOut().catch((error: unknown) => setProblem(messageOf(error)));

  async function ask() {
    const db = await database();
    const left = db ? (await queued(db)).filter((entry) => entry.state !== "sent").length : 0;
    if (left) setLeaving(left);
    else await leave();
  }

  return (
    <div className="page">
      <Heading>Settings</Heading>
      <Field label="Theme">
        {(props) => (
          <select
            {...props}
            value={theme}
            onChange={(event) => {
              const choice = event.target.value as Choice;
              setTheme(choice);
              setChoice(choice);
            }}
          >
            <option value="system">Follow the device</option>
            <option value="light">Light</option>
            <option value="dark">Dark</option>
          </select>
        )}
      </Field>
      <section className="block">
        <h2>People</h2>
        <ul className="list">
          {users.map((person) => (
            <li key={person.id} className="check-row">
              <b>{person.display_name}</b>
              <span className="muted">
                {person.username}
                {person.id === user.id ? " (you)" : ""}
              </span>
            </li>
          ))}
        </ul>
        {user.is_admin ? <AddPerson /> : null}
      </section>
      <NeedsConnection />
      <Lookups />
      <Backups />
      <AppKeys />
      <Export />
      <ThisPhone />
      <section className="block">
        <h2>About</h2>
        <dl className="facts-list">
          <dt>Currency</dt>
          <dd>{settings.currency}</dd>
          <dt>Version</dt>
          <dd>{settings.version}</dd>
        </dl>
        <p>
          <a href="/third-party.txt" target="_blank" rel="noopener noreferrer">
            Licences
          </a>
        </p>
      </section>
      <ErrorNote message={problem} />
      <div>
        <ServerButton onClick={() => void ask()}>Sign out</ServerButton>
      </div>
      <NeedsConnection />
      {leaving ? (
        <Confirm
          title="Sign out?"
          message={`${leaving} ${leaving === 1 ? "addition has" : "additions have"} not been uploaded. ${leaving === 1 ? "It stays" : "They stay"} on this phone until ${user.display_name} signs in here again.`}
          action="Sign out"
          onClose={() => setLeaving(0)}
          onConfirm={signOut}
        />
      ) : null}
    </div>
  );
}
