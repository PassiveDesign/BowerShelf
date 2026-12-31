// Bring in a file or an account from elsewhere: preview, tick, then import. Nothing is ever deleted.
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";

import { typePath } from "../addresses";
import { api, ApiError, messageOf } from "../api/client";
import type {
  CategoryInfo,
  ImportDone,
  ImportJob,
  ImportPreview,
  Location,
  User,
} from "../api/types";
import { formatMoney } from "../forms/money";
import { Field } from "../forms/Field";
import { counted } from "../lib/words";
import { Empty } from "../parts/Empty";
import { ErrorNote } from "../parts/ErrorNote";
import { Heading } from "../parts/Heading";
import { NeedsConnection, ServerButton } from "../parts/ServerButton";
import { personName } from "../people";
import { Link } from "../router";
import { useSession } from "../session";
import { AccountImport, currentJob } from "./AccountImport";

const FIRST = 100;

export interface Asked {
  category: string;
  importer: string;
  text: string;
  owner: string;
  currency: string;
}

export interface Ticks {
  add: ReadonlySet<number>;
  change: ReadonlySet<number>;
}

/**
 * New rows are ticked, but not one that looks like an edited price. Nothing else is. For an
 * account, a game that may be here already is not ticked either.
 */
export const defaultTicks = (
  preview: ImportPreview,
  { skipHeld = false }: { skipHeld?: boolean } = {},
): Ticks => ({
  add: new Set(
    preview.new
      .filter((row) => !row.similar && !(skipHeld && (row.have || row.namesake)))
      .map((row) => row.line),
  ),
  change: new Set(),
});

/** What a preview says differently for an account than for a file. */
export interface Words {
  earlier: string;
  missing: string;
  /** Under "Not matched". */
  again?: ReactNode;
}

export const confirmation = (
  asked: Asked,
  preview: ImportPreview,
  ticks: Ticks,
  location: string,
) => ({
  ...asked,
  location_id: location || null,
  digest: preview.digest,
  add: [...ticks.add].sort((a, b) => a - b),
  change: [...ticks.change].sort((a, b) => a - b),
});

/** A heading, a note and a list that starts with its first hundred rows. */
function Rows<Row>({
  title,
  note,
  rows,
  show,
}: {
  title: string;
  note?: ReactNode;
  rows: readonly Row[];
  show: (row: Row) => ReactNode;
}) {
  const [all, setAll] = useState(false);
  if (rows.length === 0) return null;
  return (
    <section className="block">
      <h2>
        {title} ({rows.length})
      </h2>
      {note}
      <ul className="list">
        {(all ? rows : rows.slice(0, FIRST)).map((row, index) => (
          <li key={index}>{show(row)}</li>
        ))}
      </ul>
      {!all && rows.length > FIRST ? (
        <div>
          <button type="button" onClick={() => setAll(true)}>
            Show all {rows.length}
          </button>
        </div>
      ) : null}
    </section>
  );
}

function Named({ name, detail, note }: { name: string; detail: string; note: string }) {
  return (
    <span className="row-text">
      <b>{name}</b>
      <small>{[detail, note].filter(Boolean).join(" · ")}</small>
    </span>
  );
}

function download(text: string): void {
  const address = URL.createObjectURL(new Blob([text], { type: "text/csv" }));
  const link = document.createElement("a");
  link.href = address;
  link.download = "unmatched.csv";
  link.click();
  // Not at once: the browser may not have read it yet.
  setTimeout(() => URL.revokeObjectURL(address), 60_000);
}

export function Preview({
  preview,
  ticks,
  onTicks,
  users,
  words,
}: {
  preview: ImportPreview;
  ticks: Ticks;
  onTicks: (ticks: Ticks) => void;
  users: readonly User[];
  words?: Words; // an account's preview
}) {
  // An account's rows are one game each.
  const times = (quantity: number) => (words ? "" : `×${quantity}`);
  const { counts } = preview;
  const tick = (kind: keyof Ticks, line: number, label: string, children: ReactNode) => (
    <label className="check-row">
      <input
        type="checkbox"
        aria-label={label}
        checked={ticks[kind].has(line)}
        onChange={(event) => {
          const next = new Set(ticks[kind]);
          if (event.target.checked) next.add(line);
          else next.delete(line);
          onTicks({ ...ticks, [kind]: next });
        }}
      />
      {children}
    </label>
  );
  return (
    <>
      <p role="status">
        {counted(counts.rows, "row")}, {counted(counts.cards, "item")},{" "}
        {counted(counts.titles, "title")}. {counts.new} new, {counts.same} already here,{" "}
        {counts.changed} with another count, {counts.unmatched} not matched.
      </p>
      {preview.earlier.length ? (
        <p className="form-error" role="alert">
          {words?.earlier ?? "This same file was already imported for"}{" "}
          {[...new Set(preview.earlier.map((item) => personName([...users], item.owner)))].join(
            " and ",
          )}
          .
        </p>
      ) : null}
      <Rows
        title="New"
        rows={preview.new}
        show={(row) =>
          tick(
            "add",
            row.line,
            `Add row ${row.line}: ${row.name}`,
            <Named
              name={row.name}
              detail={row.detail}
              note={[
                times(row.quantity),
                row.price_cents === null ? "" : formatMoney(row.price_cents, preview.currency),
                row.have ? `you have ${row.have}` : "",
                row.similar ? "looks like a row imported before at another price" : "",
                row.namesake ? "a game with this name is here without a BoardGameGeek ID" : "",
              ]
                .filter(Boolean)
                .join(" · ")}
            />,
          )
        }
      />
      <Rows
        title="Count changed"
        rows={preview.changed}
        show={(row) =>
          tick(
            "change",
            row.line,
            `Change row ${row.line}: ${row.name}`,
            <Named name={row.name} detail={row.detail} note={`${row.from} → ${row.to}`} />,
          )
        }
      />
      <Rows
        title="Deleted here"
        note={<p className="muted">Tick one to add it again.</p>}
        rows={preview.removed}
        show={(row) =>
          tick(
            "add",
            row.line,
            `Add row ${row.line} again: ${row.name}`,
            <Named name={row.name} detail={row.detail} note={times(row.quantity)} />,
          )
        }
      />
      <Rows
        title={words?.missing ?? "Not in this file"}
        note={<p className="muted">Imported before and missing now. Nothing is deleted.</p>}
        rows={preview.missing}
        show={(row) => (
          <Named name={row.name} detail={row.detail} note={times(row.quantity)} />
        )}
      />
      <Rows
        title="Not matched"
        note={
          <div className="actions">
            <button type="button" onClick={() => download(preview.unmatched_csv)}>
              Download as CSV
            </button>
            {words?.again}
          </div>
        }
        rows={preview.unmatched}
        show={(row) => (
          <Named name={row.name} detail={`Row ${row.line}`} note={row.reason} />
        )}
      />
    </>
  );
}

type FileChoice = CategoryInfo["imports"][number] & { category: string };
export type AccountChoice = NonNullable<CategoryInfo["accounts"]>[number] & { category: string };
type Choice = ({ kind: "file" } & FileChoice) | ({ kind: "account" } & AccountChoice);

export function Import({ type }: { type: string }) {
  const { categories } = useSession();
  const own = categories.filter((category) => category.key === type);
  // Files first, so that what was the first choice stays the first choice.
  const choices: Choice[] = [
    ...own.flatMap((category) =>
      category.imports.map((spec) => ({ kind: "file" as const, ...spec, category: category.key })),
    ),
    ...own.flatMap((category) =>
      (category.accounts ?? [])
        .filter((spec) => !spec.only_with_key || spec.configured)
        .map((spec) => ({
        kind: "account" as const,
        ...spec,
        category: category.key,
      })),
    ),
  ];
  const [choice, setChoice] = useState(0);
  const [busy, setBusy] = useState(false);
  const [job, setJob] = useState<ImportJob | null>();
  const picked = useRef(false);
  const chosen = choices[choice];

  // Coming back: the job that was left is shown again, unless the person has chosen already.
  useEffect(() => {
    if (!choices.some((item) => item.kind === "account")) return;
    let left = false;
    currentJob().then(
      (found) => {
        if (left) return;
        setJob((now) => (now === undefined ? found : now));
        if (!found || picked.current || found.state === "done") return;
        const index = choices.findIndex(
          (item) =>
            item.kind === "account" &&
            item.category === found.category &&
            item.key === found.importer,
        );
        if (index >= 0) setChoice(index);
      },
      () => {}, // asked again by the account's own page
    );
    return () => {
      left = true;
    };
  }, []);

  if (!chosen) {
    return (
      <div className="page">
        <Heading>Import</Heading>
        <Empty title="Nothing here can be imported" />
      </div>
    );
  }

  return (
    <div className="page">
      <Heading>Import</Heading>
      {choices.length > 1 ? (
        <div className="block">
          <Field label="Import from">
            {(props) => (
              <select
                {...props}
                value={choice}
                disabled={busy}
                onChange={(e) => {
                  picked.current = true;
                  setChoice(Number(e.target.value));
                }}
              >
                {choices.map((item, index) => (
                  <option key={`${item.category}/${item.key}`} value={index}>
                    {item.label}
                  </option>
                ))}
              </select>
            )}
          </Field>
        </div>
      ) : null}
      {chosen.kind === "file" ? (
        <FileImport chosen={chosen} onBusy={setBusy} />
      ) : (
        <AccountImport
          key={`${chosen.category}/${chosen.key}`}
          spec={chosen}
          job={job}
          onJob={setJob}
        />
      )}
    </div>
  );
}

function FileImport({ chosen, onBusy }: { chosen: FileChoice; onBusy: (busy: boolean) => void }) {
  const { user, users, settings, locations, categories } = useSession();
  const label = categories.find((one) => one.key === chosen.category)?.label ?? chosen.category;
  const [file, setFile] = useState<File | null>(null);
  const [owner, setOwner] = useState(user.id);
  const [location, setLocation] = useState("");
  const [currency, setCurrency] = useState(settings.currency);
  const [seen, setSeen] = useState<{ asked: Asked; preview: ImportPreview } | null>(null);
  const [ticks, setTicks] = useState<Ticks>({ add: new Set(), change: new Set() });
  const [done, setDone] = useState<ImportDone | null>(null);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  // A preview is of one file for one owner in one currency, so none of those can be changed
  // while one is being made: the reply would be shown beside choices it was not made with.
  useEffect(() => {
    setSeen(null);
    setDone(null);
  }, [chosen.category, chosen.key, file, owner, currency]);
  useEffect(() => {
    onBusy(busy);
    return () => onBusy(false);
  }, [busy]);

  async function look(asked: Asked) {
    const preview = await api.post<ImportPreview>("/imports/preview", asked);
    setSeen({ asked, preview });
    setTicks(defaultTicks(preview));
  }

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

  function preview(event: FormEvent) {
    event.preventDefault();
    if (!file) return setProblem("Choose a file first");
    setDone(null);
    void run(async () =>
      look({
        category: chosen.category,
        importer: chosen.key,
        text: await file.text(),
        owner,
        currency: currency.trim().toUpperCase(),
      }),
    );
  }

  function bringIn() {
    const { asked, preview: shown } = seen!;
    void run(async () => {
      try {
        const body = confirmation(asked, shown, ticks, location);
        setDone(await api.post<ImportDone>("/imports", body));
        setSeen(null);
      } catch (error) {
        if (!(error instanceof ApiError && error.code === "preview_changed")) throw error;
        await look(asked);
        setProblem("Something changed since the preview, so here it is again. Check it over.");
      }
    });
  }

  const count = ticks.add.size + ticks.change.size;
  return (
    <>
      <form className="block" onSubmit={preview} noValidate>
        <Field label={`${chosen.label} file`} hint={chosen.hint}>
          {(props) => (
            <input
              {...props}
              type="file"
              accept=".csv,text/csv"
              disabled={busy}
              onChange={(event) => setFile(event.target.files?.[0] ?? null)}
            />
          )}
        </Field>
        <div className="pair">
          <Field label="Owner">
            {(props) => (
              <select
                {...props}
                value={owner}
                disabled={busy}
                onChange={(e) => setOwner(e.target.value)}
              >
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
              <select {...props} value={location} onChange={(e) => setLocation(e.target.value)}>
                <option value="">Not set</option>
                {locations.map((place: Location) => (
                  <option key={place.id} value={place.id}>
                    {place.name}
                  </option>
                ))}
              </select>
            )}
          </Field>
          <Field label="Currency" hint="The file does not say which currency its prices are in">
            {(props) => (
              <input
                {...props}
                value={currency}
                disabled={busy}
                onChange={(e) => setCurrency(e.target.value)}
              />
            )}
          </Field>
        </div>
        <div>
          <ServerButton type="submit" disabled={busy}>
            Preview
          </ServerButton>
        </div>
      </form>
      <NeedsConnection />
      <ErrorNote message={problem} />
      {busy ? <p role="status">Working. A large file can take a little while.</p> : null}
      {seen ? (
        <>
          <Preview
            key={seen.preview.digest}
            preview={seen.preview}
            ticks={ticks}
            onTicks={setTicks}
            users={users}
          />
          <div>
            <ServerButton
              className="primary"
              disabled={busy || count === 0}
              onClick={bringIn}
            >
              Import {counted(count, "row")}
            </ServerButton>
          </div>
        </>
      ) : null}
      {done ? (
        <section className="block" role="status">
          <h2>Imported</h2>
          <p>
            {done.added} added, {done.changed} changed, {counted(done.titles_added, "new title")}.
          </p>
          <p>
            <Link to={typePath(chosen.category)}>See {label}</Link>
          </p>
        </section>
      ) : null}
    </>
  );
}
