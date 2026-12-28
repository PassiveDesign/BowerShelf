// Ask a vendor, look at what it offers and choose. Nothing is filled in by itself.
import { useEffect, useRef, useState, type FormEvent } from "react";

import { api, ApiError, messageOf } from "../api/client";
import type { FetchReply, SearchReply } from "../api/types";
import type { CategoryModule, LookupModule } from "../categories/contract";
import { applied, differences, type Difference } from "../forms/differences";
import { titleValues, type TitleDraft } from "../forms/drafts";
import { Field } from "../forms/Field";
import { link, useLink } from "../local/link";
import { NOT_FOUND } from "./Candidates";
import { Differences } from "./Differences";
import { ErrorNote } from "./ErrorNote";
import { Matches } from "./Matches";
import { NeedsConnection, ServerButton } from "./ServerButton";

export { Candidates } from "./Candidates";

function problemWords(error: unknown, label: string): string {
  if (error instanceof ApiError && error.code === "lookup_not_configured") {
    return `${label} needs a key. You can still add this by hand`;
  }
  if (error instanceof ApiError && error.code === "not_found") return NOT_FOUND;
  return messageOf(error);
}

export function Lookup({
  module,
  lookup,
  draft,
  onFill,
  chosen,
  onEtched,
}: {
  module: CategoryModule;
  lookup: LookupModule;
  draft: TitleDraft;
  onFill: (draft: TitleDraft) => void;
  chosen?: string; // a candidate already picked elsewhere
  onEtched?: (typed: string) => void; // what was typed from the record
}) {
  const [by, setBy] = useState(lookup.inputs[0]!.by);
  const [text, setText] = useState("");
  const [reply, setReply] = useState<SearchReply | null>(null);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const [offered, setOffered] = useState<Difference[] | null>(null);
  // The form as it is when a reply arrives, not as it was when it was asked for.
  const offline = useLink().state !== "online";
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
      // A lost connection is said by the page, not as something that went wrong here.
      const gone = error instanceof ApiError && error.status === 0;
      if (!(gone && link.get().state === "offline")) {
        setProblem(problemWords(error, lookup.label));
      }
    } finally {
      setBusy(false);
    }
  }

  function search(event: FormEvent) {
    event.preventDefault();
    if (offline || !text.trim() || busy) return;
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
        <div className="actions">
          <ServerButton type="submit" disabled={busy}>
            Search
          </ServerButton>
          <NeedsConnection />
        </div>
      </form>
      <ErrorNote message={offline ? "" : problem} />
      {reply ? (
        <Matches
          category={module.key}
          lookup={lookup.key}
          reply={reply}
          credit={lookup.credit}
          badge={lookup.badge}
          busy={busy}
          onUse={(candidate, typed) => {
            onEtched?.(typed.trim());
            use(candidate.ref);
          }}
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
