// Candidates that can be told apart: their details arrive one by one, and what is typed from
// the record narrows them. Nothing is ever chosen for the person.
import { useEffect, useRef, useState } from "react";

import { api } from "../api/client";
import type { Candidate, Code, Comparison, SearchReply } from "../api/types";
import type { Badge } from "../categories/contract";
import { useSession } from "../session";
import { CandidateRow, Candidates, type Choosing, type Use } from "./Candidates";
import { isComparison, matching, narrows, sorted, type Loaded } from "./codes";
import { Field } from "../forms/Field";
import { AT_ONCE, inTurn, pause } from "./inTurn";
import { ServerButton } from "./ServerButton";
import { showsPictures, VendorBadge } from "./VendorBadge";

const FOLDED_CODES = 4;
const FOLDED_NOTES = 200;

function CodeList({ codes, marked }: { codes: Code[]; marked: Code[] }) {
  return (
    <ul className="codes">
      {codes.map((code, index) => (
        <li key={index}>
          {code.where ? `${code.where}: ` : ""}
          {marked.includes(code) ? <mark>{code.text}</mark> : code.text}
        </li>
      ))}
    </ul>
  );
}

function About({ held, typed }: { held: Comparison; typed: string }) {
  const marked = matching(held.codes, typed);
  const when = held.date || (held.year === null ? "Year not given" : String(held.year));
  return (
    <div className="about">
      <p>{[when, held.country, held.format].filter(Boolean).join(" · ")}</p>
      {held.companies.map(([role, name]) => (
        <p key={`${role}-${name}`}>
          {role}: {name}
        </p>
      ))}
      {held.codes.length === 0 ? (
        <p className="muted">No code listed</p>
      ) : held.codes.length > FOLDED_CODES ? (
        // Opened when one of them is what was typed, so that the mark is seen.
        <details open={marked.length > 0 || undefined}>
          <summary>{held.codes.length} runout and matrix codes</summary>
          <CodeList codes={held.codes} marked={marked} />
        </details>
      ) : (
        <CodeList codes={held.codes} marked={marked} />
      )}
      {!held.notes ? null : held.notes.length > FOLDED_NOTES ? (
        <details>
          <summary>Notes</summary>
          <p className="notes">{held.notes}</p>
        </details>
      ) : (
        <p className="notes">{held.notes}</p>
      )}
    </div>
  );
}

export function MatchList({
  reply,
  credit,
  badge,
  pictures,
  busy = false,
  loaded,
  typed,
  running,
  waiting,
  gaveUp,
  onType,
  onShow,
  onRest,
  tag,
  choices,
  onUse,
}: Choosing & {
  reply: SearchReply;
  credit: string;
  badge?: Badge;
  pictures?: boolean;
  busy?: boolean;
  loaded: Readonly<Record<string, Loaded>>;
  typed: string;
  running: readonly string[]; // asked for and not here yet
  waiting: number; // seconds of a pause, or 0
  gaveUp: boolean;
  onType: (typed: string) => void;
  onShow: (ref: string) => void;
  onRest: () => void;
  onUse: Use;
}) {
  const { candidates } = reply;
  const automatic = candidates.length <= AT_ONCE;
  const here = candidates.filter((candidate) => isComparison(loaded[candidate.ref])).length;
  const unloaded = candidates.some((candidate) => !loaded[candidate.ref]);

  const row = (candidate: Candidate) => {
    const held = loaded[candidate.ref];
    const asked = running.includes(candidate.ref);
    return (
      <CandidateRow
        key={candidate.ref}
        candidate={candidate}
        busy={busy}
        tag={tag}
        choices={choices}
        onUse={onUse}
      >
        {isComparison(held) ? (
          <About held={held} typed={typed} />
        ) : held ? (
          <div className="about">
            <p className="field-error">{held.problem}</p>
            <ServerButton
              disabled={asked}
              aria-label={`Try again: ${candidate.name}`}
              onClick={() => onShow(candidate.ref)}
            >
              Try again
            </ServerButton>
          </div>
        ) : !automatic ? (
          <div className="about">
            <ServerButton
              disabled={asked}
              aria-label={`Show details: ${candidate.name}`}
              onClick={() => onShow(candidate.ref)}
            >
              Show details
            </ServerButton>
          </div>
        ) : null}
      </CandidateRow>
    );
  };

  const group = (title: string, items: Candidate[], words?: string) =>
    items.length || words ? (
      <section aria-label={title}>
        <h4>{title}</h4>
        {words ? <p className="muted">{words}</p> : null}
        <ul className="list">{items.map(row)}</ul>
      </section>
    ) : null;

  const groups = narrows(typed) ? sorted(candidates, loaded, typed) : null;
  return (
    <>
      <p className="muted">{credit}</p>
      <VendorBadge badge={badge} pictures={pictures} />
      {here > 0 || running.length > 0 ? (
        <Field
          label="What is etched near the label?"
          hint="Part of it is enough. Type M or U for a circled letter."
        >
          {(props) => (
            <input
              {...props}
              type="text"
              autoCapitalize="characters"
              autoComplete="off"
              spellCheck={false}
              maxLength={500}
              value={typed}
              onChange={(event) => onType(event.target.value)}
            />
          )}
        </Field>
      ) : null}
      {automatic ? (
        <p role="status">
          Details for {here} of {candidates.length}
        </p>
      ) : null}
      {waiting ? <p role="status">Busy. Going on in {waiting} seconds</p> : null}
      {gaveUp && unloaded ? (
        <div>
          <ServerButton onClick={onRest}>Load the rest</ServerButton>
        </div>
      ) : null}
      {groups ? (
        <>
          {group(
            "Matches what you typed",
            groups.matching,
            groups.matching.length
              ? undefined
              : unloaded
                ? "None so far"
                : "None of these list that code",
          )}
          {group(running.length ? "Still loading" : "Details not loaded", groups.loading)}
          {group("No code listed", groups.none)}
          {group("Could not be loaded", groups.failed)}
          {groups.others.length ? (
            <details>
              <summary>Other matches ({groups.others.length})</summary>
              <ul className="list">{groups.others.map(row)}</ul>
            </details>
          ) : null}
        </>
      ) : (
        <ul className="list">{candidates.map(row)}</ul>
      )}
      {reply.more ? <p className="muted">There are more. Add a word to narrow it down</p> : null}
    </>
  );
}

function Comparing({
  category,
  lookup,
  reply,
  credit,
  badge,
  pictures,
  busy,
  tag,
  choices,
  onUse,
}: Props) {
  const [loaded, setLoaded] = useState<Record<string, Loaded>>({});
  const [typed, setTyped] = useState("");
  const [running, setRunning] = useState<string[]>([]);
  const [waiting, setWaiting] = useState(0);
  const [gaveUp, setGaveUp] = useState(false);
  const stop = useRef(new AbortController());

  function start(refs: string[]) {
    if (stop.current.signal.aborted) stop.current = new AbortController();
    const { signal } = stop.current;
    setRunning((before) => [...before, ...refs]);
    setGaveUp(false);
    const done = (ref: string) => setRunning((before) => before.filter((item) => item !== ref));
    void inTurn({
      refs,
      load: (ref) =>
        api.post<Comparison>(
          "/lookups/details",
          { category, lookup, ref },
          { quiet: true, wait: 30_000 },
        ),
      report: (ref, result) => {
        setLoaded((before) => ({ ...before, [ref]: result }));
        done(ref);
      },
      paused: setWaiting,
      wait: pause,
      signal,
    }).then((end) => {
      if (end === "stopped" && signal.aborted) return;
      for (const ref of refs) done(ref);
      if (end === "gave-up") setGaveUp(true);
    });
  }

  // A page may hand over the same matches in a new object each time it is drawn, so it is
  // the matches themselves, not the object, that start and stop the loading.
  const which = JSON.stringify(reply.candidates.map((candidate) => candidate.ref));
  useEffect(() => {
    const refs = JSON.parse(which) as string[];
    if (refs.length <= AT_ONCE) start(refs);
    return () => {
      stop.current.abort();
      setRunning([]);
    };
  }, [category, lookup, which]);

  return (
    <MatchList
      reply={reply}
      credit={credit}
      badge={badge}
      pictures={pictures}
      busy={busy}
      loaded={loaded}
      typed={typed}
      running={running}
      waiting={waiting}
      gaveUp={gaveUp}
      onType={setTyped}
      onShow={(ref) => start([ref])}
      onRest={() =>
        start(reply.candidates.map((item) => item.ref).filter((ref) => !loaded[ref]))
      }
      tag={tag}
      choices={choices}
      onUse={(candidate, choice) => {
        // Choosing stops the rest.
        stop.current.abort();
        setRunning([]);
        setWaiting(0);
        setGaveUp(true);
        onUse(candidate, typed, choice);
      }}
    />
  );
}

interface Props extends Choosing {
  category: string;
  lookup: string;
  reply: SearchReply;
  credit: string;
  badge?: Badge;
  pictures?: boolean;
  busy?: boolean;
  onUse: (candidate: Candidate, typed: string, choice?: string) => void;
}

/** The candidates of a lookup, with their differences when the server can tell them. */
export function Matches(props: Props) {
  const { categories } = useSession();
  const compares = categories
    .find((item) => item.key === props.category)
    ?.lookups.find((item) => item.key === props.lookup)?.compare;
  const pictures = showsPictures(categories, props.lookup);
  if (!compares || props.reply.candidates.length === 0) {
    return (
      <Candidates
        {...props}
        pictures={pictures}
        onUse={(candidate, choice) => props.onUse(candidate, "", choice)}
      />
    );
  }
  return <Comparing {...props} pictures={pictures} />;
}
