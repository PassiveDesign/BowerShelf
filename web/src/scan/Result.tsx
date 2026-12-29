// What a scan's answer offers, on Scan and on Needs details. Nothing is chosen for the person.
import { useEffect, useRef, useState } from "react";

import { api, ApiError, messageOf } from "../api/client";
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
import { firstLists, searchOnce } from "./ask";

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

/** One category's matches for a name. */
interface List {
  words: string;
  busy: boolean;
  reply?: SearchReply;
  problem?: string;
}

/** Search by name: at first with what a shop calls the thing, then as the person likes. */
function ByName({
  code,
  title,
  choices,
  first,
  go,
}: {
  code: string;
  title: string;
  choices: ByTitle[];
  first: ByTitle[]; // searched without a press
  go: Go;
}) {
  const label = useLabel();
  const [text, setText] = useState(title);
  const [lists, setLists] = useState<Record<string, List>>(() =>
    Object.fromEntries(first.map((choice) => [choice.category, { words: title, busy: true }])),
  );
  const turns = useRef<Record<string, number>>({});

  function show(choice: ByTitle, words: string, ask: () => Promise<SearchReply>) {
    const { category } = choice;
    const turn = (turns.current[category] ?? 0) + 1;
    turns.current[category] = turn;
    const put = (list: Omit<List, "words">) => {
      // A late reply to older words is not shown.
      if (turns.current[category] !== turn) return;
      setLists((before) => ({ ...before, [category]: { words, ...list } }));
    };
    put({ busy: true });
    ask().then(
      (reply) => put({ busy: false, reply }),
      (error: unknown) => {
        const unset = error instanceof ApiError && error.code === "lookup_not_configured";
        put({ busy: false, problem: unset ? `${choice.label} needs a key` : messageOf(error) });
      },
    );
  }

  // Once, when first drawn: drawing again asks nobody.
  useEffect(() => {
    for (const choice of first) show(choice, title, () => searchOnce(code, choice, title));
  }, []);

  function search(choice: ByTitle) {
    const { category, lookup } = choice;
    const asked = { category, lookup, by: "text", text };
    show(choice, text, () =>
      api.post<SearchReply>("/lookups/search", asked, { quiet: true, wait: 60_000 }),
    );
  }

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
            disabled={!text.trim()}
            onClick={() => search(choice)}
          >
            {label(choice.category)}
          </ServerButton>
        ))}
      </div>
      {choices.map((choice) => {
        const list = lists[choice.category];
        if (!list) return null;
        const known = lookupOf(choice.category, choice.lookup);
        return (
          <section key={choice.category} className="block" aria-label={label(choice.category)}>
            <h4>{label(choice.category)}</h4>
            <p className="muted">Searched for “{list.words}”</p>
            {list.busy ? <p role="status">Looking on {choice.label}…</p> : null}
            <ErrorNote message={list.problem} />
            {list.reply ? (
              <Candidates
                reply={list.reply}
                credit={known?.credit ?? ""}
                badge={known?.badge}
                onUse={(candidate) =>
                  go({ category: choice.category, lookup: choice.lookup, ref: candidate.ref })
                }
              />
            ) : null}
          </section>
        );
      })}
    </>
  );
}

/** What was asked of the shop from here, and which category the person said it was. */
interface Later {
  after: ScanReply;
  answer: ShopReply;
  said?: string;
}

function Shop({
  reply,
  turn,
  answer,
  said,
  onAnswer,
  go,
}: {
  reply: ScanReply;
  turn: number;
  answer: ShopReply;
  said?: string;
  onAnswer: (later: Later) => void;
  go: Go;
}) {
  const label = useLabel();
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const choices = answer.by_title.filter((choice) => moduleFor(choice.category));
  const { shop } = answer;
  if (!shop || choices.length === 0) return null;
  const elsewhere = reply.found.some((one) => one.candidates.length);

  async function ask(category?: string) {
    setBusy(true);
    setProblem("");
    try {
      const { code } = reply;
      const told = await api.post<ShopReply>("/scan/shop", { code }, { quiet: true });
      onAnswer({ after: reply, answer: told, said: category });
    } catch (error) {
      setProblem(messageOf(error));
    }
    setBusy(false);
  }

  const byName = shop.asked || !elsewhere;
  return (
    <section className="block" aria-label="Search by name">
      {shop.asked ? (
        <>
          <ErrorNote message={shop.problem?.message} />
          {shop.title ? <p className="muted">Shop title from {shop.label}.</p> : null}
        </>
      ) : (
        <h3>Is it one of these?</h3>
      )}
      {byName ? (
        // A title that arrives later, or a new answer, starts the search afresh.
        <ByName
          key={`${turn} ${shop.title}`}
          code={reply.code}
          title={shop.title}
          choices={choices}
          first={shop.title ? firstLists(shop, choices, said) : []}
          go={go}
        />
      ) : (
        <div className="actions">
          {choices.map((choice) => (
            <ServerButton
              key={choice.category}
              disabled={busy}
              onClick={() => void ask(choice.category)}
            >
              {label(choice.category)}
            </ServerButton>
          ))}
        </div>
      )}
      {byName && !shop.asked ? (
        <div>
          <ServerButton disabled={busy} onClick={() => void ask()}>
            Look for its name in a shop list
          </ServerButton>
        </div>
      ) : null}
      <ErrorNote message={problem} />
    </section>
  );
}

const NOWHERE = "This barcode is not in the lists BowerShelf can ask.";

export function Result({ reply, go, onAgain }: { reply: ScanReply; go: Go; onAgain: () => void }) {
  const label = useLabel();
  // What was asked for here counts only until the page is given a newer reply.
  const [later, setLater] = useState<Later>();
  // Which reply this is. Drawing the same one again keeps the number.
  const turn = useRef({ reply, number: 0 });
  if (turn.current.reply !== reply) turn.current = { reply, number: turn.current.number + 1 };
  const fresh = later?.after === reply ? later : undefined;
  const answer: ShopReply = fresh?.answer ?? reply;
  const { remembered, found } = reply;
  const { shop } = answer;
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
      {nothing ? (
        <p role="status">
          {!shop
            ? `${NOWHERE} Add it by hand: you can search by name there.`
            : shop.asked
              ? `${NOWHERE} Searching by name works.`
              : "Not found so far."}
        </p>
      ) : null}
      {found.map((one) =>
        one.candidates.length || one.problem ? <Found key={one.lookup} found={one} go={go} /> : null,
      )}
      <Shop
        reply={reply}
        turn={turn.current.number}
        answer={answer}
        said={fresh?.said}
        onAnswer={setLater}
        go={go}
      />
    </>
  );
}
