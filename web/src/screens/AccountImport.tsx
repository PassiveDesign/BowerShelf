// An account's collection: the server works on it in the background, and this page watches.
// The username stays in this page's memory: not in the address, not in browser storage.
import { useEffect, useRef, useState, type FormEvent } from "react";

import { typePath } from "../addresses";
import { api, ApiError, messageOf } from "../api/client";
import { useLoad } from "../api/load";
import type {
  AccountPreview,
  ImportDone,
  ImportJob,
  LibraryPreview,
  Location,
  Service,
  User,
} from "../api/types";
import { moduleFor } from "../categories";
import { Field } from "../forms/Field";
import { newId } from "../forms/drafts";
import { counted } from "../lib/words";
import { useLink } from "../local/link";
import { ErrorNote } from "../parts/ErrorNote";
import { NeedsConnection, ServerButton } from "../parts/ServerButton";
import { showsPictures, VendorBadge } from "../parts/VendorBadge";
import { personName } from "../people";
import { Link } from "../router";
import { useSession } from "../session";
import { defaultTicks, Preview, type AccountChoice, type Ticks } from "./Import";
import { LibraryForm, LibraryPreviewView, type Selection } from "./LibraryImport";

const POLL_MS = 2000;
const CHANGED = "Something changed since the preview, so here it is again. Check it over.";

export const currentJob = (): Promise<ImportJob | null> =>
  api.fetch<ImportJob | null>("/imports/jobs/current", undefined, 15_000);

const working = (job: ImportJob | null) => job?.state === "asking" || job?.state === "details";

export function AccountImport({
  spec,
  job,
  onJob,
}: {
  spec: AccountChoice;
  job: ImportJob | null | undefined; // undefined until the server has said
  onJob: (job: ImportJob | null) => void;
}) {
  const { user, users, locations, categories } = useSession();
  const label = categories.find((one) => one.key === spec.category)?.label ?? spec.category;
  const { state: link } = useLink();
  const services = useLoad<Service[]>("/lookups");
  const service = services.data?.find((item) => item.key === spec.service);
  const lookup = moduleFor(spec.category)?.lookups?.find((item) => item.key === spec.service);
  const mine = job && job.category === spec.category && job.importer === spec.key ? job : null;

  const [account, setAccount] = useState("");
  const [owner, setOwner] = useState(user.id);
  const [wanted, setWanted] = useState(""); // the location on the form
  const [place, setPlace] = useState<string | null>(null); // chosen beside the preview
  const [seen, setSeen] = useState<{ id: string; preview: AccountPreview } | null>(null);
  const [library, setLibrary] = useState<{ id: string; preview: LibraryPreview } | null>(null);
  const [ticks, setTicks] = useState<Ticks>({ add: new Set(), change: new Set() });
  const [turn, setTurn] = useState(0); // asks for the preview again
  const [problem, setProblem] = useState("");
  // The preview's own trouble, which is over once one has come.
  const [lost, setLost] = useState("");
  const [busy, setBusy] = useState(false);
  const id = useRef<string | null>(null); // of the job being started, until a job answers
  const acted = useRef(0); // a reply asked for before something was done here is out of date
  const known = (place: string) => locations.some((item: Location) => item.id === place);

  async function read(): Promise<ImportJob | null | undefined> {
    const before = acted.current;
    try {
      const found = await currentJob();
      if (before !== acted.current) return undefined;
      onJob(found);
      return found;
    } catch {
      return undefined; // no answer changes nothing
    }
  }
  const latest = useRef(read);
  latest.current = read;

  function took(next: ImportJob | null) {
    acted.current += 1;
    onJob(next);
  }

  // At once when the page is opened, seen again or back in reach.
  useEffect(() => {
    void latest.current();
  }, [link]);
  useEffect(() => {
    const visible = () => {
      if (document.visibilityState === "visible") void latest.current();
    };
    document.addEventListener("visibilitychange", visible);
    return () => document.removeEventListener("visibilitychange", visible);
  }, []);

  const atWork = working(mine);
  useEffect(() => {
    if (!atWork) return;
    let left = false;
    let timer: ReturnType<typeof setTimeout>;
    const next = () => {
      timer = setTimeout(() => {
        void latest.current().finally(() => {
          if (!left) next();
        });
      }, POLL_MS);
    };
    next();
    return () => {
      left = true;
      clearTimeout(timer);
    };
  }, [atWork]);

  const ready = mine?.state === "ready" ? mine.id : "";
  useEffect(() => {
    setSeen(null);
    setLibrary(null);
    setLost("");
    if (!ready) return;
    let left = false;
    const path = `/imports/jobs/${ready}/preview`;
    // A library of many thousands is a large preview.
    api.fetch<AccountPreview | LibraryPreview>(path, undefined, spec.library ? 120_000 : 30_000).then(
      (preview) => {
        if (left) return;
        if (spec.library) return setLibrary({ id: ready, preview: preview as LibraryPreview });
        setSeen({ id: ready, preview: preview as AccountPreview });
        setTicks(defaultTicks(preview as AccountPreview, { skipHeld: true }));
      },
      (error: unknown) => !left && setLost(messageOf(error)),
    );
    return () => {
      left = true;
    };
  }, [ready, turn]);

  // What could not be done is chosen again from where it was.
  const failed = mine?.state === "failed" ? mine.id : "";
  useEffect(() => {
    if (!failed || !mine) return;
    setOwner(mine.owner);
    setWanted(mine.location_id && known(mine.location_id) ? mine.location_id : "");
  }, [failed]);
  useEffect(() => setPlace(null), [mine?.id]);

  async function run(work: () => Promise<void>) {
    setBusy(true);
    setProblem("");
    try {
      await work();
    } catch (error) {
      setProblem(messageOf(error));
    } finally {
      setBusy(false);
    }
  }

  function start(event: FormEvent) {
    event.preventDefault();
    if (!account.trim()) {
      return setProblem(spec.library ? "Say which account first" : "Type a username first");
    }
    void run(async () => {
      id.current ??= newId();
      const body = {
        id: id.current,
        category: spec.category,
        importer: spec.key,
        account: account.trim(),
        // A library is your own, and its copies are nowhere.
        owner: spec.library ? user.id : owner,
        location_id: spec.library ? null : wanted || null,
        ...(spec.library ? { agreed: true } : {}),
      };
      try {
        const made = await api.post<ImportJob>("/imports/jobs", body, {
          quiet: true,
          wait: 30_000,
        });
        id.current = null;
        took(made);
      } catch (error) {
        // With no answer at all the same id is sent again, so that no second job is made.
        if (error instanceof ApiError && error.status !== 0) id.current = null;
        if (error instanceof ApiError && error.code === "import_running") {
          took(error.extra.job as ImportJob);
          return;
        }
        throw error;
      }
    });
  }

  /** Stop it, or forget how it ended. */
  function drop(job: ImportJob) {
    void run(async () => {
      try {
        await api.remove(`/imports/jobs/${job.id}`);
      } catch (error) {
        if (!(error instanceof ApiError && error.status === 404)) throw error;
      }
      took(null);
    });
  }

  function again(job: ImportJob) {
    void run(async () => took(await api.post<ImportJob>(`/imports/jobs/${job.id}/again`)));
  }

  function bringIn(job: ImportJob, preview: AccountPreview, location: string) {
    void run(async () => {
      const body = {
        location_id: location || null,
        digest: preview.digest,
        add: [...ticks.add].sort((a, b) => a - b),
        change: [...ticks.change].sort((a, b) => a - b),
      };
      try {
        const path = `/imports/jobs/${job.id}/confirm`;
        const result = await api.post<ImportDone>(path, body, { wait: 55_000 });
        took({ ...job, state: "done", result });
      } catch (error) {
        if (error instanceof ApiError && error.code === "preview_changed") {
          setTurn((value) => value + 1);
          setProblem(CHANGED);
          return;
        }
        // The reply may be what was lost: the job says whether it was done.
        if (error instanceof ApiError && (error.status === 0 || error.status === 404)) {
          if ((await read())?.state === "done") return;
        }
        throw error;
      }
    });
  }

  function bringLibrary(job: ImportJob, preview: LibraryPreview, selection: Selection) {
    void run(async () => {
      const body = { digest: preview.digest, change: [], ...selection };
      try {
        const path = `/imports/jobs/${job.id}/confirm`;
        const result = await api.post<ImportDone>(path, body, { wait: 120_000 });
        took({ ...job, state: "done", result });
      } catch (error) {
        if (error instanceof ApiError && error.code === "preview_changed") {
          setTurn((value) => value + 1);
          setProblem(CHANGED);
          return;
        }
        // The reply may be what was lost: the job says whether it was done.
        if (error instanceof ApiError && (error.status === 0 || error.status === 404)) {
          if ((await read())?.state === "done") return;
        }
        throw error;
      }
    });
  }

  const credit = (
    <>
      <p className="muted">{lookup?.credit}</p>
      <VendorBadge badge={lookup?.badge} pictures={showsPictures(categories, lookup?.key)} />
    </>
  );

  if (service && !service.configured) {
    return (
      <>
        {credit}
        <p role="status">
          This needs a {service.label} {spec.library ? "key" : "token"}. Set{" "}
          {service.needs.join(" and ")} on the server; the
          README says how to get one.
        </p>
      </>
    );
  }

  const whose = mine ? <p>For {personName(users, mine.owner)}</p> : null;
  const stop = mine ? (
    <div>
      <ServerButton disabled={busy} onClick={() => drop(mine)}>
        Stop
      </ServerButton>
    </div>
  ) : null;
  const leave = <p className="muted">You can leave this page and come back.</p>;

  if (mine?.state === "asking" || mine?.state === "details") {
    return (
      <section className="block">
        {credit}
        {whose}
        <p role="status">
          {mine.pause
            ? `${spec.label} is busy. Going on in ${counted(mine.pause, "second")}`
            : mine.state === "asking"
              ? `Waiting for ${spec.label}`
              : `${mine.done} of ${mine.total}`}
        </p>
        {mine.state === "details" ? (
          <progress aria-label="Games fetched" max={mine.total} value={mine.done} />
        ) : null}
        {leave}
        <ErrorNote message={problem} />
        {stop}
      </section>
    );
  }

  if (mine?.state === "ready" && spec.library) {
    const preview = library?.id === mine.id ? library.preview : null;
    return (
      <>
        {credit}
        <NeedsConnection />
        <ErrorNote message={problem || lost} />
        {preview ? (
          <LibraryPreviewView
            key={preview.digest}
            preview={preview}
            service={spec.label}
            busy={busy}
            again={() => again(mine)}
            onImport={(selection) => bringLibrary(mine, preview, selection)}
            onDrop={() => drop(mine)}
          />
        ) : (
          <>
            <p role="status">Getting the preview ready</p>
            <div className="actions">
              <ServerButton onClick={() => setTurn((value) => value + 1)}>
                Ask for it again
              </ServerButton>
              <ServerButton disabled={busy} onClick={() => drop(mine)}>
                Start again
              </ServerButton>
            </div>
          </>
        )}
      </>
    );
  }

  if (mine?.state === "ready") {
    const preview = seen?.id === mine.id ? seen.preview : null;
    const chosen = mine.location_id && known(mine.location_id) ? mine.location_id : "";
    const location = place ?? chosen;
    const count = ticks.add.size + ticks.change.size;
    return (
      <>
        {credit}
        {whose}
        <NeedsConnection />
        <ErrorNote message={problem || lost} />
        {preview ? (
          <>
            {preview.notes.map((note) => (
              <p key={note}>{note}</p>
            ))}
            <Preview
              key={preview.digest}
              preview={preview}
              ticks={ticks}
              onTicks={setTicks}
              users={users}
              words={{
                earlier: "This same collection was already imported for",
                missing: `No longer on ${spec.label}`,
                again: preview.again ? (
                  <ServerButton disabled={busy} onClick={() => again(mine)}>
                    Try these again
                  </ServerButton>
                ) : null,
              }}
            />
            <Field
              label="Location"
              hint={
                place === null && mine.location_id && !chosen
                  ? "The location chosen before is no longer there"
                  : undefined
              }
            >
              {(props) => (
                <select {...props} value={location} onChange={(e) => setPlace(e.target.value)}>
                  <option value="">Not set</option>
                  {locations.map((item: Location) => (
                    <option key={item.id} value={item.id}>
                      {item.name}
                    </option>
                  ))}
                </select>
              )}
            </Field>
          </>
        ) : (
          <>
            <p role="status">Getting the preview ready</p>
            <div>
              <ServerButton onClick={() => setTurn((value) => value + 1)}>
                Ask for it again
              </ServerButton>
            </div>
          </>
        )}
        <div className="actions">
          {preview ? (
            <ServerButton
              className="primary"
              disabled={busy || count === 0}
              onClick={() => bringIn(mine, preview, location)}
            >
              Import {counted(count, "game")}
            </ServerButton>
          ) : null}
          <ServerButton disabled={busy} onClick={() => drop(mine)}>
            Start again
          </ServerButton>
        </div>
      </>
    );
  }

  const done = mine?.state === "done" ? mine.result : null;
  return (
    <>
      {credit}
      {mine?.state === "failed" ? (
        <section className="block">
          <p className="form-error" role="alert">
            {mine.message}
          </p>
          <div>
            <ServerButton disabled={busy} onClick={() => drop(mine)}>
              Dismiss
            </ServerButton>
          </div>
        </section>
      ) : null}
      {mine && done ? (
        <section className="block" role="status">
          <h2>Imported</h2>
          {spec.library ? (
            <>
              <p>
                {done.titles_added} added, {done.joined} beside a copy you had, {done.backlog} in
                Backlog, {done.unmatched} to be looked up later.
                {done.refreshed ? ` Hours refreshed for ${counted(done.refreshed, "game")}.` : ""}
              </p>
              <p>
                <Link
                  to={typePath(
                    spec.category,
                    "p/statuses",
                    new URLSearchParams({ owner: user.id }),
                  )}
                >
                  Go through the games without a status
                </Link>
              </p>
            </>
          ) : (
            <p>
              {done.added} added, {done.changed} changed,{" "}
              {counted(done.titles_added, "new title")}.
            </p>
          )}
          <p>
            <Link to={typePath(spec.category)}>See {label}</Link>
          </p>
          <div>
            <ServerButton disabled={busy} onClick={() => drop(mine)}>
              Dismiss
            </ServerButton>
          </div>
        </section>
      ) : null}
      {spec.library ? (
        <LibraryForm
          label={spec.account_label}
          hint={spec.hint}
          statement={spec.statement ?? []}
          account={account}
          onAccount={setAccount}
          onStart={start}
          busy={busy}
        />
      ) : (
        <form className="block" onSubmit={start} noValidate>
          <Field label={spec.account_label} hint={spec.hint}>
            {(props) => (
              <input
                {...props}
                value={account}
                maxLength={100}
                autoComplete="off"
                autoCapitalize="none"
                spellCheck={false}
                onChange={(e) => setAccount(e.target.value)}
              />
            )}
          </Field>
          <div className="pair">
            <Field label="Owner">
              {(props) => (
                <select {...props} value={owner} onChange={(e) => setOwner(e.target.value)}>
                  <option value="shared">Shared</option>
                  {users.map((person: User) => (
                    <option key={person.id} value={person.id}>
                      {person.display_name}
                    </option>
                  ))}
                </select>
              )}
            </Field>
            <Field label="Location">
              {(props) => (
                <select {...props} value={wanted} onChange={(e) => setWanted(e.target.value)}>
                  <option value="">Not set</option>
                  {locations.map((item: Location) => (
                    <option key={item.id} value={item.id}>
                      {item.name}
                    </option>
                  ))}
                </select>
              )}
            </Field>
          </div>
          <div>
            <ServerButton type="submit" disabled={busy}>
              Preview
            </ServerButton>
          </div>
        </form>
      )}
      <NeedsConnection />
      <ErrorNote message={problem} />
    </>
  );
}
