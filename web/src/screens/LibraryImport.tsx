// An account that lists your own games: what is said before asking, and what would be brought in.
import { useState, type FormEvent } from "react";

import type { LibraryPreview, LibraryRow, LibrarySection } from "../api/types";
import { Field } from "../forms/Field";
import { showDay } from "../lib/days";
import { hours } from "../lib/playtime";
import { counted } from "../lib/words";
import { ServerButton } from "../parts/ServerButton";

const FIRST = 100; // rows of a section shown at first
const MORE = 200; // and how many more at a time

const SECTIONS: readonly (readonly [LibrarySection, string, string])[] = [
  ["new", "New", "new"],
  ["joined", "Already here: gets a digital copy", "already here"],
  ["choose", "Needs a choice", "to choose"],
  ["unmatched", "Not matched: comes in under Steam’s name", "not matched"],
  ["apart", "Demos, tools and add-ons", "demos, tools and add-ons"],
  ["left_out", "Left out last time", "left out last time"],
  ["removed", "Deleted here", "deleted here"],
];
const TICKED: readonly LibrarySection[] = ["new", "joined", "unmatched"];

export function LibraryForm({
  label,
  hint,
  statement,
  account,
  onAccount,
  onStart,
  busy,
}: {
  label: string;
  hint: string;
  statement: readonly string[];
  account: string;
  onAccount: (account: string) => void;
  onStart: (event: FormEvent) => void;
  busy: boolean;
}) {
  return (
    <form className="block" onSubmit={onStart} noValidate>
      <Field label={label} hint={hint}>
        {(props) => (
          <input
            {...props}
            value={account}
            maxLength={200}
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
            onChange={(e) => onAccount(e.target.value)}
          />
        )}
      </Field>
      {statement.map((line) => (
        <p key={line}>{line}</p>
      ))}
      <div>
        <ServerButton type="submit" className="primary" disabled={busy}>
          I agree, ask Steam
        </ServerButton>
      </div>
    </form>
  );
}

/** What is chosen: each ticked line, and for those with several answers, which one. */
export interface Selection {
  add: number[];
  choices: Record<number, string>;
  backlog: boolean;
}

/** Ticked to begin with, unless a choice has to be made first. */
export const firstTicks = (preview: LibraryPreview): Set<number> =>
  new Set(
    TICKED.flatMap((section) => preview[section])
      .filter((row) => row.options.length === 0)
      .map((row) => row.line),
  );

function facts(row: LibraryRow): string {
  return [
    row.match && row.match !== row.name ? `Known as ${row.match}` : "",
    row.minutes ? hours(row.minutes) : "",
    row.last_played ? `last played ${showDay(row.last_played)}` : "",
    row.reason,
  ]
    .filter(Boolean)
    .join(" · ");
}

function Section({
  title,
  rows,
  find,
  ticks,
  choices,
  onTick,
  onChoose,
}: {
  title: string;
  rows: LibraryRow[];
  find: string;
  ticks: Set<number>;
  choices: Record<number, string>;
  onTick: (lines: number[], on: boolean) => void;
  onChoose: (line: number, choice: string) => void;
}) {
  const [shown, setShown] = useState(FIRST);
  const words = find.trim().toLowerCase();
  const found = words
    ? rows.filter((row) => `${row.name}\n${row.match}`.toLowerCase().includes(words))
    : rows;
  if (!found.length) return null;
  const simple = found.filter((row) => !row.options.length).map((row) => row.line);
  return (
    <section className="block">
      <h2>
        {title} ({found.length})
      </h2>
      {simple.length > 1 ? (
        <p className="actions">
          <button type="button" onClick={() => onTick(simple, true)}>
            Tick all
          </button>
          <button type="button" onClick={() => onTick(simple, false)}>
            Untick all
          </button>
        </p>
      ) : null}
      <ul className="library-rows">
        {found.slice(0, shown).map((row) => (
          <li key={row.line}>
            {row.options.length ? (
              <label className="field">
                <span>
                  <b>{row.name}</b>
                  <small>{facts(row)}</small>
                </span>
                <select
                  value={ticks.has(row.line) ? (choices[row.line] ?? "") : ""}
                  onChange={(event) => onChoose(row.line, event.target.value)}
                >
                  <option value="">Leave it out</option>
                  {row.options.map((option) => (
                    <option key={option.id} value={option.id}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </label>
            ) : (
              <label className="tick">
                <input
                  type="checkbox"
                  checked={ticks.has(row.line)}
                  onChange={(event) => onTick([row.line], event.target.checked)}
                />
                <span>
                  <b>{row.name}</b>
                  <small>{facts(row)}</small>
                </span>
              </label>
            )}
          </li>
        ))}
      </ul>
      {found.length > shown ? (
        <div>
          <button type="button" onClick={() => setShown(shown + MORE)}>
            Show more ({found.length - shown} not shown)
          </button>
        </div>
      ) : null}
    </section>
  );
}

export function LibraryPreviewView({
  preview,
  service,
  busy,
  again,
  onImport,
  onDrop,
}: {
  preview: LibraryPreview;
  service: string;
  busy: boolean;
  again: () => void;
  onImport: (selection: Selection) => void;
  onDrop: () => void;
}) {
  const [ticks, setTicks] = useState(() => firstTicks(preview));
  const [choices, setChoices] = useState<Record<number, string>>({});
  const [backlog, setBacklog] = useState(true);
  const [find, setFind] = useState("");

  const tick = (lines: number[], on: boolean) =>
    setTicks((held) => {
      const next = new Set(held);
      for (const line of lines) {
        if (on) next.add(line);
        else next.delete(line);
      }
      return next;
    });
  const choose = (line: number, choice: string) => {
    setChoices((held) => ({ ...held, [line]: choice }));
    tick([line], choice !== "");
  };
  const add = [...ticks].sort((a, b) => a - b);
  const summary = [
    ...SECTIONS.map(([section, , word]) =>
      preview.counts[section] ? `${preview.counts[section]} ${word}` : "",
    ),
    preview.counts.same ? `${preview.counts.same} imported before` : "",
  ].filter(Boolean);

  return (
    <>
      {preview.notes.map((note) => (
        <p key={note}>{note}</p>
      ))}
      <p role="status">{summary.join(", ")}</p>
      {preview.counts.same ? <p className="muted">What was imported before is refreshed.</p> : null}
      {preview.again ? (
        <div>
          <ServerButton disabled={busy} onClick={again}>
            Try the unmatched again
          </ServerButton>
        </div>
      ) : null}
      {preview.untimed ? (
        <section className="block">
          <p>
            No game has any playing time. {service} may be hiding it: on Steam open your profile,
            Edit Profile, Privacy Settings, and untick “Always keep my total playtime private”. Then
            start again.
          </p>
          <label className="tick">
            <input
              type="checkbox"
              checked={backlog}
              onChange={(event) => setBacklog(event.target.checked)}
            />
            <span>Put these games in my Backlog</span>
          </label>
        </section>
      ) : null}
      <Field label="Find in this list">
        {(props) => (
          <input {...props} type="search" value={find} onChange={(e) => setFind(e.target.value)} />
        )}
      </Field>
      {SECTIONS.map(([section, title]) => (
        <Section
          key={section}
          title={title}
          rows={preview[section]}
          find={find}
          ticks={ticks}
          choices={choices}
          onTick={tick}
          onChoose={choose}
        />
      ))}
      {preview.missing.length ? (
        <details className="block">
          <summary>
            No longer on {service} ({preview.missing.length}): they stay here
          </summary>
          <ul>
            {preview.missing.slice(0, MORE).map((one, index) => (
              <li key={index}>{one.name}</li>
            ))}
          </ul>
        </details>
      ) : null}
      <div className="actions">
        <ServerButton
          className="primary"
          disabled={busy}
          onClick={() =>
            onImport({
              add,
              choices: Object.fromEntries(
                add.flatMap((line) => (choices[line] ? [[line, choices[line]]] : [])),
              ),
              backlog: !preview.untimed || backlog,
            })
          }
        >
          {add.length ? `Import ${counted(add.length, "game")}` : "Refresh hours"}
        </ServerButton>
        <ServerButton disabled={busy} onClick={onDrop}>
          Start again
        </ServerButton>
      </div>
    </>
  );
}
