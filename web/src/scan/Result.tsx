// What a scan's answer offers, on Scan and on Needs details. Nothing is chosen for the person.
import { Fragment, useEffect, useRef, useState } from "react";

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
import { showsPictures } from "../parts/VendorBadge";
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

/** Said of a match of another type than the one it was scanned from. */
function Elsewhere({ category, type }: { category: string; type?: string }) {
  const label = useLabel();
  if (type === undefined || category === type) return null;
  return (
    <p className="muted">
      Choosing one adds it to {label(category)}, not {label(type)}.
    </p>
  );
}

function Found({ found, go, type }: { found: ScanFound; go: Go; type?: string }) {
  const label = useLabel();
  const first = found.categories[0]!;
  const known = lookupOf(first, found.lookup);
  const problem =
    found.problem?.code === "lookup_not_configured"
      ? `${found.label} needs a key`
      : found.problem?.message;
  const mine = (candidate: Candidate) => candidate.categories ?? [];

  // Inside a type: first what is of that type or of none, then each other type by itself.
  const sections = new Map<string | null, Candidate[]>();
  for (const candidate of found.candidates) {
    const of = mine(candidate);
    const other = type === undefined || !of.length || of.includes(type) ? null : of[0]!;
    sections.set(other, [...(sections.get(other) ?? []), candidate]);
  }
  const ordered = [...sections].sort(([a], [b]) => Number(a !== null) - Number(b !== null));

  const matches = (candidates: Candidate[], more: boolean) => (
    <Matches
      category={first}
      lookup={found.lookup}
      reply={{ candidates, more }}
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
  );

  return (
    <section className="block" aria-label={`Found on ${found.label}`}>
      <h3>{found.label}</h3>
      <ErrorNote message={problem} />
      {ordered.map(([other, candidates], index) => {
        const more = found.more && index === ordered.length - 1;
        return other === null ? (
          <Fragment key="">{matches(candidates, more)}</Fragment>
        ) : (
          <section key={other} className="block" aria-label={label(other)}>
            <h4>{label(other)}</h4>
            <Elsewhere category={other} type={type} />
            {matches(candidates, more)}
          </section>
        );
      })}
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
  rest,
  onNothing,
  type,
  go,
}: {
  code: string;
  title: string;
  choices: ByTitle[];
  first: ByTitle[]; // searched without a press
  rest: ByTitle[]; // searched when those find nothing
  onNothing?: () => void;
  type?: string;
  go: Go;
}) {
  const label = useLabel();
  const { categories } = useSession();
  const [text, setText] = useState(title);
  const [lists, setLists] = useState<Record<string, List>>(() =>
    Object.fromEntries(first.map((choice) => [choice.category, { words: title, busy: true }])),
  );
  const turns = useRef<Record<string, number>>({});

  /** Whether candidates came: false for an empty reply and for every error. */
  function show(
    choice: ByTitle,
    words: string,
    ask: () => Promise<SearchReply>,
  ): Promise<boolean> {
    const { category } = choice;
    const turn = (turns.current[category] ?? 0) + 1;
    turns.current[category] = turn;
    const put = (list: Omit<List, "words">) => {
      // A late reply to older words is not shown.
      if (turns.current[category] !== turn) return;
      setLists((before) => ({ ...before, [category]: { words, ...list } }));
    };
    put({ busy: true });
    return ask().then(
      (reply) => {
        put({ busy: false, reply });
        return reply.candidates.length > 0;
      },
      (error: unknown) => {
        const unset = error instanceof ApiError && error.code === "lookup_not_configured";
        put({ busy: false, problem: unset ? `${choice.label} needs a key` : messageOf(error) });
        return false;
      },
    );
  }

  // Once, when first drawn: drawing again asks nobody.
  useEffect(() => {
    let gone = false;
    const look = (choice: ByTitle) =>
      show(choice, title, () => searchOnce(code, choice, title));
    const came = first.map(look);
    if (onNothing) {
      void Promise.all(came).then((found) => {
        if (gone || found.some(Boolean)) return;
        onNothing();
        // A list the person has searched by hand is theirs.
        for (const choice of rest) if (!turns.current[choice.category]) void look(choice);
      });
    }
    return () => {
      gone = true;
    };
  }, []);

  function search(choice: ByTitle) {
    const { category, lookup } = choice;
    const asked = { category, lookup, by: "text", text };
    void show(choice, text, () =>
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
            <Elsewhere category={choice.category} type={type} />
            {list.busy ? <p role="status">Looking on {choice.label}…</p> : null}
            <ErrorNote message={list.problem} />
            {list.reply ? (
              <Candidates
                reply={list.reply}
                credit={known?.credit ?? ""}
                badge={known?.badge}
                pictures={showsPictures(categories, choice.lookup)}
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
  onNothing,
  type,
  go,
}: {
  onNothing?: () => void;
  type?: string;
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
  const first = shop.title ? firstLists(shop, choices, said, type) : [];
  // Only the type's own list is searched: then the server has not asked beyond the shop.
  const own = !said && first.length === 1 && first[0]!.category === type;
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
          first={first}
          rest={own ? choices.filter((choice) => choice.category !== type) : []}
          onNothing={own ? onNothing : undefined}
          type={type}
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

/** The other services' answer, asked after the type's own list found nothing. */
export interface WiderAnswer {
  found?: ScanFound[];
  problem?: string;
  onRetry: () => void;
}

export function Result({
  reply,
  go,
  onAgain,
  type,
  onNothing,
  wider,
}: {
  reply: ScanReply;
  go: Go;
  onAgain: () => void;
  type?: string;
  onNothing?: () => void;
  wider?: WiderAnswer;
}) {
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
                <Elsewhere category={item.category} type={type} />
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
        one.candidates.length || one.problem ? (
          <Found key={one.lookup} found={one} go={go} type={type} />
        ) : null,
      )}
      <Shop
        reply={reply}
        turn={turn.current.number}
        answer={answer}
        said={fresh?.said}
        onAnswer={setLater}
        onNothing={onNothing}
        type={type}
        go={go}
      />
      {!wider ? null : wider.problem ? (
        <>
          <ErrorNote message={wider.problem} />
          <div>
            <ServerButton onClick={wider.onRetry}>Look in the other lists</ServerButton>
          </div>
        </>
      ) : !wider.found ? (
        <p role="status">Looking in the other lists…</p>
      ) : (
        wider.found.map((one) =>
          one.candidates.length || one.problem ? (
            <Found key={one.lookup} found={one} go={go} type={type} />
          ) : null,
        )
      )}
    </>
  );
}
