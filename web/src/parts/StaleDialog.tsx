import { fieldLabel, valueWords, type Words } from "../forms/labels";
import type { Stale } from "../forms/useSave";
import { usePlace } from "../place";
import { navigate } from "../router";
import { Dialog } from "./Dialog";

/** Someone saved first. Show both, and let the person choose. */
export function StaleDialog({
  stale,
  words,
  onKeepTheirs,
  onClose,
}: {
  stale: Stale;
  words: Words;
  onKeepTheirs: () => void;
  onClose: () => void;
}) {
  const { to } = usePlace();
  return (
    <Dialog title="Someone else changed this first" onClose={onClose}>
      {stale.deleted ? (
        <p>It has since been deleted, so your changes cannot be saved.</p>
      ) : stale.conflicts.length === 0 ? (
        <p>Your changes do not clash with theirs. Choose “Use mine” to save them as well.</p>
      ) : (
        <ul className="list">
          {stale.conflicts.map((conflict) => (
            <li key={conflict.field}>
              <h3>{fieldLabel(conflict.field, words)}</h3>
              <dl className="facts-list">
                <dt>Theirs</dt>
                <dd>{valueWords(conflict.field, conflict.current, words)}</dd>
                <dt>Yours</dt>
                <dd>{valueWords(conflict.field, conflict.yours, words)}</dd>
              </dl>
            </li>
          ))}
        </ul>
      )}
      <div className="dialog-actions">
        <button type="button" onClick={onClose}>
          Close
        </button>
        {stale.deleted ? (
          <button type="button" className="primary" onClick={() => navigate(to("/bin"))}>
            Open the bin
          </button>
        ) : (
          <>
            <button type="button" onClick={onKeepTheirs}>
              Keep theirs
            </button>
            <button type="button" className="primary" onClick={stale.useMine}>
              Use mine
            </button>
          </>
        )}
      </div>
    </Dialog>
  );
}
