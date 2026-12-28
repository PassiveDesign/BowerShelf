// What a scan's answer offers, on Scan and on Needs details. Nothing is chosen for the person.
import { useState } from "react";

import { api, messageOf } from "../api/client";
import type {
  ByTitle,
  Candidate,
  ScanFound,
  ScanReply,
  SearchReply,
  ShopReply,
} from "../api/types";
import { moduleFor } from "../categories";
import { Candidates } from "../parts/Candidates";
import { ErrorNote } from "../parts/ErrorNote";
import { Matches } from "../parts/Matches";
import { ServerButton } from "../parts/ServerButton";
import { Link } from "../router";
import { useSession } from "../session";

/** Open the add form with these fields. */
export type Go = (fields: Record<string, string>) => void;

const lookupOf = (category: string, key: string) =>
  moduleFor(category)?.lookups?.find((item) => item.key === key);

function useLabel(): (key: string) => string {
  const { categories } = useSession();
  return (key) => categories.find((item) => item.key === key)?.label ?? key;
}

function Found({ found, go }: { found: ScanFound; go: Go }) {
  const label = useLabel();
  const first = found.categories[0]!;
  const known = lookupOf(first, found.lookup);
  const problem =
    found.problem?.code === "lookup_not_configured"
      ? `${found.label} needs a key`
      : found.problem?.message;
  const mine = (candidate: Candidate) => candidate.categories ?? [];
  return (
    <section className="block" aria-label={`Found on ${found.label}`}>
      <h3>{found.label}</h3>
      <ErrorNote message={problem} />
      {found.candidates.length ? (
        <Matches
          category={first}
          lookup={found.lookup}
          reply={{ candidates: found.candidates, more: found.more }}
          credit={known?.credit ?? ""}
          badge={known?.badge}
          tag={(candidate) => mine(candidate).map(label).join(", ") || "Other format"}
          choices={(candidate) =>
            (mine(candidate).length === 1 ? mine(candidate) : found.categories)
              .filter((key) => moduleFor(key))
              .map((key) => ({ key, words: `Use as ${label(key)}` }))
          }
          onUse={(candidate, typed, category) =>
            go({
              category: category ?? first,
              lookup: found.lookup,
              ref: candidate.ref,
              ...(typed.trim() ? { etched: typed.trim() } : {}),
            })
          }
        />
      ) : null}
    </section>
  );
}

/** Search by name with what a shop calls the thing, edited as the person likes. */
function ByName({ title, choices, go }: { title: string; choices: ByTitle[]; go: Go }) {
  const label = useLabel();
  const [text, setText] = useState(title);
  const [found, setFound] = useState<{ choice: ByTitle; reply: SearchReply } | null>(null);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  async function search(choice: ByTitle) {
    setBusy(true);
    setProblem("");
    setFound(null);
    try {
      const { category, lookup } = choice;
      const asked = { category, lookup, by: "text", text };
      const reply = await api.post<SearchReply>("/lookups/search", asked, { quiet: true });
      setFound({ choice, reply });
    } catch (error) {
      setProblem(messageOf(error));
    }
    setBusy(false);
  }

  const known = found && lookupOf(found.choice.category, found.choice.lookup);
  return (
    <>
      <label className="field">
        Search for
        <input type="search" maxLength={300} value={text} onChange={(e) => setText(e.target.value)} />
      </label>
      <div className="actions">
        {choices.map((choice) => (
          <ServerButton
            key={choice.category}
            disabled={busy || !text.trim()}
            onClick={() => void search(choice)}
          >
            {label(choice.category)}
          </ServerButton>
        ))}
      </div>
      <ErrorNote message={problem} />
      {found ? (
        <Candidates
          reply={found.reply}
          credit={known?.credit ?? ""}
          badge={known?.badge}
          onUse={(candidate) =>
            go({
              category: found.choice.category,
              lookup: found.choice.lookup,
              ref: candidate.ref,
            })
          }
        />
      ) : null}
    </>
  );
}

function Shop({ code, first, go }: { code: string; first: ShopReply; go: Go }) {
  const label = useLabel();
  // What was asked for here counts only until the page is given a newer reply.
  const [later, setLater] = useState<{ after: ShopReply; answer: ShopReply }>();
  const answer = later?.after === first ? later.answer : first;
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const choices = answer.by_title.filter((choice) => moduleFor(choice.category));
  const { shop } = answer;
  if (!shop || choices.length === 0) return null;

  async function ask() {
    setBusy(true);
    setProblem("");
    try {
      const said = await api.post<ShopReply>("/scan/shop", { code }, { quiet: true });
      setLater({ after: first, answer: said });
    } catch (error) {
      setProblem(messageOf(error));
    }
    setBusy(false);
  }

  return (
    <section className="block" aria-label="Search by name">
      {shop.asked ? (
        <>
          <ErrorNote message={shop.problem?.message} />
          {shop.title ? <p className="muted">Shop title from {shop.label}.</p> : null}
          <ByName key={shop.title} title={shop.title} choices={choices} go={go} />
        </>
      ) : (
        <>
          <h3>Is it one of these?</h3>
          <div className="actions">
            {choices.map((choice) => (
              <ServerButton key={choice.category} disabled={busy} onClick={() => void ask()}>
                {label(choice.category)}
              </ServerButton>
            ))}
          </div>
        </>
      )}
      <ErrorNote message={problem} />
    </section>
  );
}

export function Result({ reply, go, onAgain }: { reply: ScanReply; go: Go; onAgain: () => void }) {
  const label = useLabel();
  const { remembered, found, shop } = reply;
  if (remembered.length) {
    return (
      <section className="block" aria-label="Remembered">
        <h3>You have had this before</h3>
        <ul className="list">
          {remembered.map((item, index) => (
            <li key={index} className="wish">
              <span className="row-text">
                <b>
                  {item.title_id ? (
                    <Link to={`/title/${item.title_id}`}>{item.name}</Link>
                  ) : (
                    item.name
                  )}
                </b>
                <small>{label(item.category)}</small>
              </span>
              {moduleFor(item.category) ? (
                <button
                  type="button"
                  aria-label={`Add it again: ${item.name}`}
                  onClick={() =>
                    go({
                      category: item.category,
                      ...(item.lookup && item.ref ? { lookup: item.lookup, ref: item.ref } : {}),
                    })
                  }
                >
                  Add it again
                </button>
              ) : null}
            </li>
          ))}
        </ul>
        <div>
          <ServerButton onClick={onAgain}>Look it up again</ServerButton>
        </div>
      </section>
    );
  }
  const nothing =
    found.every((one) => !one.candidates.length && !one.problem) && !shop?.title && !shop?.problem;
  return (
    <>
      {nothing ? <p role="status">Not found. Search by name or add it by hand.</p> : null}
      {found.map((one) =>
        one.candidates.length || one.problem ? <Found key={one.lookup} found={one} go={go} /> : null,
      )}
      <Shop code={reply.code} first={reply} go={go} />
    </>
  );
}
