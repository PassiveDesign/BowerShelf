// When a title was played, how often and by whom, with each play.
import { useId, useState } from "react";

import { api, messageOf } from "../api/client";
import type { Play, Title, User } from "../api/types";
import type { PlaySpec } from "../categories/contract";
import { newId } from "../forms/drafts";
import { showDay, today } from "../lib/days";
import { useLink } from "../local/link";
import { personName } from "../people";
import { useSession } from "../session";
import { Confirm } from "./Confirm";
import { ErrorNote } from "./ErrorNote";
import { PlayButton } from "./PlayButton";
import { usePlay } from "./playing";
import { ServerButton } from "./ServerButton";
import { Sheet } from "./Sheet";
import { useUndo } from "./useUndo";

const FIRST = 10;

/** In the household's order: a play keeps its people by ID, which says nothing to read. */
function names(users: readonly User[], ids: readonly string[]): string {
  const at = (id: string) => users.findIndex((user) => user.id === id);
  return [...ids]
    .sort((a, b) => at(a) - at(b))
    .map((id) => personName(users, id))
    .join(" and ");
}

/** "Last played 31 Dec 2026 by First. 12 plays: First 8, Second 6" */
export function playsSummary(plays: readonly Play[], spec: PlaySpec, users: readonly User[]) {
  const [newest] = plays;
  if (!newest) return `No ${spec.times[1]} yet`;
  const last = [
    ...new Set(
      plays.filter((play) => play.played_on === newest.played_on).flatMap((play) => play.user_ids),
    ),
  ];
  const each = users
    .map((user) => ({
      user,
      times: plays.filter((play) => play.user_ids.includes(user.id)).length,
    }))
    .filter(({ times }) => times > 0)
    .map(({ user, times }) => `${user.display_name} ${times}`);
  const count = `${plays.length} ${spec.times[plays.length === 1 ? 0 : 1]}`;
  return `${spec.last} ${showDay(newest.played_on)} by ${names(users, last)}. ${count}: ${each.join(", ")}`;
}

/** The date and people of a new play, or of one already recorded. */
function PlaySheet({
  title,
  spec,
  play,
  onDone,
  onClose,
}: {
  title: Title;
  spec: PlaySpec;
  play?: Play;
  onDone: () => void;
  onClose: () => void;
}) {
  const { user, users } = useSession();
  const record = usePlay(onDone);
  const [id] = useState(newId);
  const [opened] = useState(play);
  const [day, setDay] = useState(opened?.played_on ?? today());
  const [people, setPeople] = useState<string[]>(opened?.user_ids ?? [user.id]);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const date = useId();

  async function submit() {
    if (!day) return setProblem("Choose a date");
    if (day > today()) return setProblem("A play cannot be in the future");
    setBusy(true);
    setProblem("");
    try {
      if (opened) {
        await api.patch(`/plays/${opened.id}`, opened.version, {
          played_on: day,
          user_ids: people,
        });
        onDone();
      } else {
        await record({ title, spec, id, played_on: day, user_ids: people });
      }
      onClose();
    } catch (error) {
      setProblem(messageOf(error));
      if (opened) onDone();
    }
    setBusy(false);
  }

  return (
    <Sheet
      title={opened ? "Edit play" : "Another day or people"}
      onClose={onClose}
      onSubmit={() => void submit()}
      busy={busy}
    >
      <div className="field">
        <label htmlFor={date}>Date</label>
        <input
          id={date}
          type="date"
          max={today()}
          value={day}
          onChange={(event) => setDay(event.target.value)}
        />
      </div>
      <fieldset className="people">
        <legend>Who took part</legend>
        {users.map((person) => {
          const ticked = people.includes(person.id);
          return (
            <label key={person.id} className="check-row">
              <input
                type="checkbox"
                checked={ticked}
                disabled={ticked && people.length === 1}
                onChange={() =>
                  setPeople(
                    ticked ? people.filter((id) => id !== person.id) : [...people, person.id],
                  )
                }
              />
              {person.display_name}
            </label>
          );
        })}
        {people.length === 1 ? <p className="muted">At least one person stays ticked</p> : null}
      </fieldset>
      <ErrorNote message={problem} />
    </Sheet>
  );
}

export function Plays({
  title,
  spec,
  onChanged,
}: {
  title: Title;
  spec: PlaySpec;
  onChanged: () => void;
}) {
  const { users } = useSession();
  const [sheet, setSheet] = useState<{ play?: Play } | null>(null);
  const [deleting, setDeleting] = useState<Play | null>(null);
  const [all, setAll] = useState(false);
  const undo = useUndo(onChanged);
  const offline = useLink().state !== "online";
  const shown = all ? title.plays : title.plays.slice(0, FIRST);

  return (
    <section className="block plays">
      <h2>{spec.times[1].replace(/^./, (first) => first.toUpperCase())}</h2>
      <p>{playsSummary(title.plays, spec, users)}</p>
      <div className="actions">
        <PlayButton title={title} spec={spec} onChanged={onChanged} />
        <button type="button" onClick={() => setSheet({})}>
          Another day or people
        </button>
      </div>
      <ul className="list">
        {shown.map((play) => {
          const what = `the ${spec.times[0]} of ${showDay(play.played_on)} by ${names(users, play.user_ids)}`;
          return (
            <li key={play.id} className="play">
              <span className="row-text">
                <b>{showDay(play.played_on)}</b>
                <small>{names(users, play.user_ids)}</small>
                {play.app ? <small>From the app {play.app}</small> : null}
                {play.waiting ? <small>Waiting to upload</small> : null}
              </span>
              <span className="actions">
                <ServerButton
                  disabled={play.waiting}
                  aria-label={`Edit ${what}`}
                  onClick={() => setSheet({ play })}
                >
                  Edit
                </ServerButton>
                <ServerButton
                  disabled={play.waiting}
                  className="danger-quiet"
                  aria-label={`Delete ${what}`}
                  onClick={() => setDeleting(play)}
                >
                  Delete
                </ServerButton>
              </span>
            </li>
          );
        })}
      </ul>
      {offline && title.plays.length ? (
        // Recording works offline, so the line names what does not, below the plays.
        <p className="muted">Edit and Delete need a connection</p>
      ) : null}
      {!all && title.plays.length > FIRST ? (
        <div className="actions">
          <button type="button" onClick={() => setAll(true)}>
            Show all
          </button>
        </div>
      ) : null}
      {sheet ? (
        <PlaySheet
          title={title}
          spec={spec}
          play={sheet.play}
          onDone={onChanged}
          onClose={() => setSheet(null)}
        />
      ) : null}
      {deleting ? (
        <Confirm
          title={`Delete this ${spec.times[0]}?`}
          message="It can be restored from the bin for 30 days."
          action="Delete"
          onClose={() => setDeleting(null)}
          onConfirm={() =>
            undo.remove(`/plays/${deleting.id}?version=${deleting.version}`, "Deleted")
          }
        />
      ) : null}
    </section>
  );
}
