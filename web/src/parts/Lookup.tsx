// Ask a vendor, look at what it offers and choose. Nothing is filled in by itself.
import { useEffect, useRef, useState, type FormEvent } from "react";

import { api, ApiError, messageOf } from "../api/client";
import type { Candidate, FetchReply, SearchReply } from "../api/types";
import type { CategoryModule, LookupModule } from "../categories/contract";
import { applied, differences, type Difference } from "../forms/differences";
import { titleValues, type TitleDraft } from "../forms/drafts";
import { Field } from "../forms/Field";
import { Differences } from "./Differences";
import { ErrorNote } from "./ErrorNote";
import { NeedsConnection, ServerButton } from "./ServerButton";

const NOT_FOUND = "Not found. Try another search or add it by hand";

function problemWords(error: unknown, label: string): string {
  if (error instanceof ApiError && error.code === "lookup_not_configured") {
    return `${label} needs a key. You can still add this by hand`;
  }
  if (error instanceof ApiError && error.code === "not_found") return NOT_FOUND;
  return messageOf(error);
}

export function Candidates({
  reply,
  credit,
  busy = false,
  onUse,
}: {
  reply: SearchReply;
  credit: string;
  busy?: boolean;
  onUse: (candidate: Candidate) => void;
}) {
  if (reply.candidates.length === 0) return <p role="status">{NOT_FOUND}</p>;
  return (
    <>
      <p className="muted">{credit}</p>
      <ul className="list">
        {reply.candidates.map((candidate) => (
          <li key={candidate.ref} className="candidate">
            {candidate.image ? (
              <img className="cover whole" src={candidate.image} alt="" loading="lazy" />
            ) : null}
            <span className="row-text">
              <b>{candidate.name}</b>
              <small>{candidate.detail}</small>
              <small>
                <a href={candidate.link} target="_blank" rel="noopener">
                  View page
                </a>
              </small>
            </span>
            <button
              type="button"
              disabled={busy}
              aria-label={`Use this: ${candidate.name}`}
              onClick={() => onUse(candidate)}
            >
              Use this
            </button>
          </li>
        ))}
      </ul>
      {reply.more ? <p className="muted">There are more. Add a word to narrow it down</p> : null}
    </>
  );
}

export function Lookup({
  module,
  lookup,
  draft,
  onFill,
  chosen,
}: {
  module: CategoryModule;
  lookup: LookupModule;
  draft: TitleDraft;
  onFill: (draft: TitleDraft) => void;
  chosen?: string; // a candidate already picked elsewhere
}) {
  const [by, setBy] = useState(lookup.inputs[0]!.by);
  const [text, setText] = useState("");
  const [reply, setReply] = useState<SearchReply | null>(null);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const [offered, setOffered] = useState<Difference[] | null>(null);
  // The form as it is when a reply arrives, not as it was when it was asked for.
  const latest = useRef(draft);
  latest.current = draft;
  const asked = { category: module.key, lookup: lookup.key };
  const input = lookup.inputs.find((item) => item.by === by)!;

  async function run(work: () => Promise<void>) {
    setBusy(true);
    setProblem("");
    try {
      await work();
    } catch (error) {
      setProblem(problemWords(error, lookup.label));
    } finally {
      setBusy(false);
    }
  }

  function search(event: FormEvent) {
    event.preventDefault();
    if (!text.trim() || busy) return;
    setReply(null);
    void run(async () => {
      setReply(await api.post<SearchReply>("/lookups/search", { ...asked, by, text }));
    });
  }

  useEffect(() => {
    if (chosen) use(chosen);
  }, [chosen]);

  function use(ref: string) {
    void run(async () => {
      const body = { ...asked, ref };
      const fetched = await api.post<FetchReply>("/lookups/fetch", body);
      const found = differences(module, titleValues(module, latest.current), fetched.draft);
      // Anything typed that would change is shown first.
      if (found.some((item) => !item.empty)) setOffered(found);
      else onFill(applied(module, latest.current, found));
    });
  }

  return (
    <section className="block" aria-label={`Look up on ${lookup.label}`}>
      <h2>Look it up on {lookup.label}</h2>
      <form className="lookup" onSubmit={search} noValidate>
        <Field label="Search by">
          {(props) => (
            <select
              {...props}
              value={by}
              onChange={(event) => {
                setBy(event.target.value);
                setReply(null);
                setProblem("");
              }}
            >
              {lookup.inputs.map((item) => (
                <option key={item.by} value={item.by}>
                  {item.label}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field label="Look for" hint={input.hint ? `Such as ${input.hint}` : undefined}>
          {(props) => (
            <input
              {...props}
              type="search"
              maxLength={300}
              value={text}
              onChange={(event) => setText(event.target.value)}
            />
          )}
        </Field>
        <div>
          <ServerButton type="submit" disabled={busy}>
            Search
          </ServerButton>
        </div>
      </form>
      <NeedsConnection />
      <ErrorNote message={problem} />
      {reply ? (
        <Candidates
          reply={reply}
          credit={lookup.credit}
          busy={busy}
          onUse={(candidate) => use(candidate.ref)}
        />
      ) : null}
      {offered ? (
        <Differences
          module={module}
          source={lookup.label}
          found={offered}
          onClose={() => setOffered(null)}
          onUse={(chosen) => {
            onFill(applied(module, latest.current, chosen));
            setOffered(null);
          }}
        />
      ) : null}
    </section>
  );
}
