// One title of a type, picked at random. The server and the phone's copy only say which titles
// match; which of them is shown, and what has been, is this page's and this device's.
import { useEffect, useRef, useState } from "react";

import { typePath } from "../addresses";
import { api, ApiError, messageOf } from "../api/client";
import { useLoad } from "../api/load";
import type { PickOffers, PickTitles, Title } from "../api/types";
import { moduleFor } from "../categories";
import type { CategoryModule } from "../categories/contract";
import { Cover } from "../parts/Cover";
import { ErrorNote } from "../parts/ErrorNote";
import { Heading } from "../parts/Heading";
import { PlayButton } from "../parts/PlayButton";
import { NO_STATUS } from "../parts/StatusChoice";
import { today } from "../lib/days";
import { starWords } from "../lib/stars";
import { DETAIL, narrowed, pickQuery } from "../pick/address";
import { favouring, setFavouring } from "../pick/favour";
import { recall, remember } from "../pick/memory";
import { appeared, choose } from "../pick/round";
import { arrivedByBack, Link, navigate } from "../router";
import { useSession } from "../session";

const number = new Intl.NumberFormat("en-AU");
const AGAIN = "Everything that matches has been shown. Starting again.";

type Choice = { value: string; label: string };

interface Shown {
  title: Title;
  again: boolean;
}

/** "Picked Blue Hour, 1973", as a screen reader is told it. */
const named = ({ name, year }: Title) => (year === null ? name : `${name}, ${year}`);

function Select({
  label,
  value,
  choices,
  onChange,
}: {
  label: string;
  value: string;
  choices: readonly Choice[];
  onChange: (value: string) => void;
}) {
  // What the address asks for is listed even when nothing offers it, to be seen and changed.
  const listed = !value || choices.some((choice) => choice.value === value);
  return (
    <label>
      {label}
      <select value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="">Any</option>
        {listed ? null : <option value={value}>{value}</option>}
        {choices.map((choice) => (
          <option key={choice.value} value={choice.value}>
            {choice.label}
          </option>
        ))}
      </select>
    </label>
  );
}

/** The narrowings that came along and have no control here, each with a way to drop it. */
function others(module: CategoryModule, query: URLSearchParams) {
  const found: { name: string; words: string }[] = [];
  const q = query.get("q");
  if (q) found.push({ name: "q", words: `Search: ${q}` });
  const rated = query.get("rated");
  if (rated) {
    found.push({ name: "rated", words: `My rating at least: ${starWords(Number(rated))}` });
  }
  const mine = query.get("mine");
  if (mine && !module.statuses) found.push({ name: "mine", words: `My status: ${mine}` });
  for (const [name, value] of query) {
    const key = name.slice(DETAIL.length);
    if (!name.startsWith(DETAIL) || !value || module.picker!.filters.includes(key)) continue;
    const filter = module.filters.find((one) => one.key === key);
    const option = filter?.options?.find((one) => one.value === value);
    found.push({ name, words: `${filter?.label ?? key}: ${option?.label ?? value}` });
  }
  return found;
}

export function Picker({
  type,
  query,
  random = Math.random,
}: {
  type: string;
  query: URLSearchParams;
  random?: () => number;
}) {
  const module = moduleFor(type)!;
  const picker = module.picker!;
  const { user, users, locations, categories } = useSession();
  const label = categories.find((one) => one.key === type)?.label ?? module.label;
  const [back] = useState(arrivedByBack);
  const matches = useLoad<PickTitles>(`/pick/titles?${pickQuery(type, query)}`);
  const offers = useLoad<PickOffers>(`/pick/offers?category=${encodeURIComponent(type)}`);

  // The last reply stays on screen while the next is on its way.
  const [known, setKnown] = useState<PickTitles>();
  const [shown, setShown] = useState<Shown | null>(null);
  const [busy, setBusy] = useState(true);
  const [said, setSaid] = useState("");
  const [problem, setProblem] = useState("");
  const onScreen = useRef<Shown | null>(null);
  const turn = useRef(0); // a reply of an earlier turn is ignored, and not counted
  const running = useRef(false);
  const pending = useRef<string | null>(null); // the title that has been asked for
  const newest = useRef<readonly string[]>([]); // what the last list read says matches
  const pressed = useRef(false); // a person's press that has not been answered yet
  const gone = useRef(new Set<string>()); // deleted since the list was made
  const restoring = useRef(back);
  const played = useRef<Map<string, string | null> | undefined>(undefined); // last played
  const [favour, setFavour] = useState(favouring);
  const favoured = useRef(favour);
  useEffect(() => () => void (turn.current += 1), []);

  function put(next: Shown | null) {
    onScreen.current = next;
    setShown(next);
  }

  function rest() {
    running.current = false;
    pending.current = null;
    pressed.current = false;
    setBusy(false);
  }

  /** Show one of the titles that match: the one that was last shown, or a new one. */
  async function draw(restore = false): Promise<void> {
    const mine = ++turn.current;
    running.current = true;
    pending.current = null;
    setBusy(true);
    setSaid("");
    setProblem("");
    try {
      const memory = await recall(user.id, type);
      if (mine !== turn.current) return;
      const ids = newest.current; // the list may have been read again meanwhile
      const same = restore && memory.last !== null && ids.includes(memory.last);
      const weights = module.plays && favoured.current ? played.current : undefined;
      const chosen = same
        ? { id: memory.last!, again: false }
        : choose(ids, memory, random, weights, today());
      if (!chosen) {
        // The list emptied meanwhile.
        put(null);
        setSaid("Nothing matches");
        rest();
        return;
      }
      pending.current = chosen.id;
      let title: Title;
      try {
        title = await api.get<Title>(`/titles/${chosen.id}`);
      } catch (error) {
        if (mine !== turn.current) return;
        if (!(error instanceof ApiError && error.status === 404)) throw error;
        gone.current.add(chosen.id);
        matches.reload();
        newest.current = newest.current.filter((id) => id !== chosen.id);
        if (newest.current.length) return draw();
        put(null);
        rest();
        return;
      }
      if (mine !== turn.current) return;
      const before = onScreen.current?.title.id;
      put({ title, again: chosen.again });
      rest();
      if (same) return; // Back shows what was there, and counts nothing
      const words = before === title.id ? "Picked again:" : "Picked";
      setSaid(`${words} ${named(title)}${chosen.again ? `. ${AGAIN}` : ""}`);
      await remember(user.id, type, (now) => appeared(newest.current, now, chosen.id));
    } catch (error) {
      if (mine !== turn.current) return;
      rest();
      setProblem(messageOf(error));
    }
  }

  const left = (data: PickTitles) => data.ids.filter((id) => !gone.current.has(id));

  useEffect(() => {
    const data = matches.data;
    if (!data) return;
    setKnown(data);
    const ids = left(data);
    newest.current = ids;
    played.current =
      data.last_played && new Map(data.ids.map((id, at) => [id, data.last_played![at] ?? null]));
    const restore = restoring.current;
    restoring.current = false;
    if (!ids.length) {
      turn.current += 1;
      put(null);
      setSaid("Nothing matches");
      rest();
    } else if (pending.current && ids.includes(pending.current)) {
      return; // it is on its way, and still matches
    } else {
      const stays = !!onScreen.current && ids.includes(onScreen.current.title.id);
      // A draw that has not chosen yet will choose from this list. One that a person asked
      // for is never given up because what is on screen still matches.
      if (running.current && !pending.current && (pressed.current || !stays)) return;
      if (stays && !pressed.current) {
        turn.current += 1;
        rest();
      } else void draw(restore);
    }
  }, [matches.data]);

  const set = (changes: Record<string, string>) => {
    const next = new URLSearchParams(window.location.search);
    for (const [name, value] of Object.entries(changes)) {
      if (value) next.set(name, value);
      else next.delete(name);
    }
    navigate(typePath(type, "p/pick", next), { replace: true });
  };
  const clear = () => navigate(typePath(type, "p/pick"), { replace: true });

  const waiting = busy || !matches.data;
  const again = () => {
    if (waiting || running.current) return;
    pressed.current = true;
    void draw();
  };

  const reading = (choices: Choice[]) =>
    choices.sort((a, b) => a.label.localeCompare(b.label, "en", { numeric: true }));
  const narrowing = narrowed(query);
  const count = known ? left(known).length : 0;
  const nothing = !!matches.data && count === 0;
  const owner = (key: string) =>
    key === "shared" ? "Shared" : (users.find((one) => one.id === key)?.display_name ?? key);
  const place = (id: string | null) =>
    id === null ? "No location" : (locations.find((one) => one.id === id)?.name ?? id);
  const problems = messageOf(matches.error ?? offers.error);
  const title = shown?.title;

  return (
    <div className="page">
      <Heading>Pick one for me</Heading>
      {/* Above the pick, so that they never move under a finger. */}
      {nothing ? null : (
        <div className="actions">
          <button type="button" className="primary" aria-disabled={waiting} onClick={again}>
            Pick again
          </button>
          {title ? (
            <Link className="button-link" to={`/title/${title.id}`}>
              Open
            </Link>
          ) : null}
        </div>
      )}
      {matches.error || offers.error || problem ? (
        <div>
          <ErrorNote message={matches.error || offers.error ? problems : problem} />
          <button
            type="button"
            onClick={() => {
              setProblem("");
              if (matches.error || offers.error) {
                matches.reload();
                offers.reload();
              } else if (matches.data) {
                pressed.current = true;
                void draw();
              }
            }}
          >
            Try again
          </button>
        </div>
      ) : null}
      {known ? (
        <div className="pick-counts">
          {count ? (
            <p className="muted">
              Choosing from {number.format(count)} {count === 1 ? "title" : "titles"}
            </p>
          ) : null}
          {known.skipped && picker.lacking ? (
            <p className="muted">
              {known.skipped === 1
                ? `1 title skipped: it does not say ${picker.lacking}.`
                : `${number.format(known.skipped)} titles skipped: they do not say ${picker.lacking}.`}
            </p>
          ) : null}
          {known.left_out && picker.leftOut ? (
            <p className="muted">{picker.leftOut(known.left_out)}</p>
          ) : null}
          {shown?.again ? <p className="muted">{AGAIN}</p> : null}
        </div>
      ) : matches.error ? null : (
        <p className="muted">Loading…</p>
      )}
      {nothing ? (
        <div className="empty small">
          <h2>{narrowing ? "Nothing matches" : `Nothing in ${label} to pick from yet`}</h2>
          {narrowing ? (
            <button type="button" onClick={clear}>
              Clear the filters
            </button>
          ) : (
            <Link className="button-link primary" to={typePath(type, "add")}>
              Add to {label}
            </Link>
          )}
        </div>
      ) : title ? (
        <div className="title-head">
          <Cover
            key={title.id}
            cover={title.cover}
            name={title.name}
            creators={module.creators(title.details)}
            large
          />
          <div>
            <h2>{title.name}</h2>
            <p className="muted">{module.summary(title)}</p>
            <ul className="pick-copies">
              {title.copies.map((held) => (
                <li key={held.id}>
                  {owner(held.owner)} · {module.where?.(held) || place(held.location_id)}
                </li>
              ))}
            </ul>
            {module.plays ? (
              <div className="actions">
                <PlayButton
                  key={title.id}
                  title={title}
                  spec={module.plays}
                  onChanged={matches.reload}
                />
              </div>
            ) : null}
          </div>
        </div>
      ) : null}
      {module.plays ? (
        <label className="check-row">
          <input
            type="checkbox"
            checked={favour}
            onChange={(event) => {
              favoured.current = event.target.checked;
              setFavour(event.target.checked);
              setFavouring(event.target.checked);
            }}
          />
          Favour what was not played lately
        </label>
      ) : null}
      <h2>Narrow it down</h2>
      <div className="filters">
        {module.statuses ? (
          <Select
            label="My status"
            value={query.get("mine") ?? ""}
            choices={[
              ...module.statuses.map((one) => ({ value: one.key, label: one.label })),
              { value: "none", label: NO_STATUS },
            ]}
            onChange={(value) => set({ mine: value })}
          />
        ) : null}
        {picker.filters.map((key) => {
          const filter = module.filters.find((one) => one.key === key)!;
          return (
            <Select
              key={key}
              label={filter.label}
              value={query.get(DETAIL + key) ?? ""}
              choices={
                filter.options ??
                reading((offers.data?.filters[key] ?? []).map((one) => ({ value: one, label: one })))
              }
              onChange={(value) => set({ [DETAIL + key]: value })}
            />
          );
        })}
        <Select
          label="Owner"
          value={query.get("owner") ?? ""}
          choices={reading(
            (offers.data?.owners ?? []).map((one) => ({ value: one, label: owner(one) })),
          )}
          onChange={(value) => set({ owner: value })}
        />
        <Select
          label="Location"
          value={query.get("location") ?? ""}
          choices={reading(
            (offers.data?.location_ids ?? []).map((one) => ({ value: one, label: place(one) })),
          )}
          onChange={(value) => set({ location: value })}
        />
      </div>
      {others(module, query).map(({ name, words }) => (
        <div key={name} className="pick-kept">
          <span>{words}</span>
          <button type="button" aria-label={`Remove ${words}`} onClick={() => set({ [name]: "" })}>
            Remove
          </button>
        </div>
      ))}
      {narrowing ? (
        <div>
          <button type="button" onClick={clear}>
            Clear
          </button>
        </div>
      ) : null}
      <p className="visually-hidden" role="status">
        {said}
      </p>
    </div>
  );
}
