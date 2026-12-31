// My rating of a title, as ten radio buttons drawn as half stars, and the other person's.
import { useEffect, useId, useRef, useState, type FocusEvent } from "react";

import { api, ApiError, messageOf } from "../api/client";
import type { Rating, Title } from "../api/types";
import { useLink } from "../local/link";
import { starWords } from "../lib/stars";
import { personName } from "../people";
import { useSession } from "../session";
import { ErrorNote } from "./ErrorNote";
import { NEEDS } from "./ServerButton";
import { StarShape } from "./StarShape";

/** How long after the last change it is saved. Arrow keys pass through other stars. */
export const SETTLE = 600;

export const CHANGED_ELSEWHERE = "This was changed on another device";

const HALVES = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10];

export function Stars({ title, onChanged }: { title: Title; onChanged: () => void }) {
  const { user, users } = useSession();
  const offline = useLink().state !== "online";
  const name = useId();
  const mine = title.ratings.find((rating) => rating.user_id === user.id);
  const stored = mine?.half_stars ?? null;
  const [chosen, setChosen] = useState(stored);
  const [problem, setProblem] = useState("");
  // What the next save is made against, and what it has to say. Both outlive a redraw.
  const version = useRef(mine?.version ?? 0);
  const waiting = useRef<{ value: number | null; timer: number } | null>(null);
  const saving = useRef(Promise.resolve());

  useEffect(() => {
    version.current = Math.max(version.current, mine?.version ?? 0);
    if (!waiting.current) setChosen(stored);
  }, [mine?.version, stored]);

  function save(value: number | null) {
    saving.current = saving.current.then(async () => {
      try {
        const saved = await api.put<Rating>(`/titles/${title.id}/rating`, {
          version: version.current,
          half_stars: value,
        });
        version.current = saved.version;
        setProblem("");
      } catch (error) {
        const stale = error instanceof ApiError && error.code === "stale_version";
        if (stale) {
          const current = error.extra.current as Rating | null;
          version.current = current?.version ?? 0;
          setChosen(current?.half_stars ?? null);
        } else {
          setChosen(stored);
        }
        setProblem(stale ? CHANGED_ELSEWHERE : messageOf(error));
      }
      onChanged();
    });
  }

  function flush() {
    const due = waiting.current;
    if (!due) return;
    window.clearTimeout(due.timer);
    waiting.current = null;
    save(due.value);
  }
  // Leaving the page saves what was last chosen.
  const leaving = useRef(flush);
  leaving.current = flush;
  useEffect(() => () => leaving.current(), []);

  function choose(value: number) {
    setChosen(value);
    setProblem("");
    if (waiting.current) window.clearTimeout(waiting.current.timer);
    waiting.current = { value, timer: window.setTimeout(() => leaving.current(), SETTLE) };
  }

  function clear() {
    if (waiting.current) window.clearTimeout(waiting.current.timer);
    waiting.current = null;
    setChosen(null);
    save(null);
  }

  const others = title.ratings.filter(
    (rating) => rating.user_id !== user.id && rating.half_stars !== null,
  );
  const off = offline || !!title.waiting;

  return (
    <div className="rating">
      <fieldset
        className="stars"
        disabled={off}
        onBlur={(event: FocusEvent<HTMLFieldSetElement>) => {
          if (!event.currentTarget.contains(event.relatedTarget)) flush();
        }}
      >
        <legend>My rating</legend>
        <div className="star-row">
          {HALVES.map((halves) => (
            <label
              key={halves}
              className={halves % 2 ? "star-left" : "star-right"}
              data-on={chosen !== null && halves <= chosen ? "" : undefined}
            >
              <input
                type="radio"
                name={name}
                value={halves}
                checked={chosen === halves}
                onChange={() => choose(halves)}
              />
              <span className="visually-hidden">{starWords(halves)}</span>
              <span className="star" aria-hidden="true">
                <StarShape filled={chosen !== null && halves <= chosen} />
              </span>
            </label>
          ))}
        </div>
      </fieldset>
      <div className="actions">
        <button type="button" disabled={off || chosen === null} onClick={clear}>
          Clear my rating
        </button>
        <span className="muted">{chosen === null ? "Not rated" : starWords(chosen)}</span>
      </div>
      {offline ? <p className="muted">{NEEDS}</p> : null}
      <ErrorNote message={problem} />
      {others.map((rating) => (
        <p key={rating.id}>
          {personName(users, rating.user_id)}: {starWords(rating.half_stars!)}
        </p>
      ))}
    </div>
  );
}
