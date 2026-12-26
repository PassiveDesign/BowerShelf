// Yours beside theirs, with a tick for each field to take.
import { useState, type ReactNode } from "react";

import type { CategoryModule } from "../categories/contract";
import type { Difference } from "../forms/differences";
import { fieldLabel, valueWords } from "../forms/labels";
import { useSession } from "../session";
import { Sheet } from "./Sheet";

export function Differences({
  module,
  source,
  found,
  onUse,
  onClose,
  busy,
  children,
}: {
  module: CategoryModule;
  source: string;
  found: readonly Difference[];
  onUse: (chosen: Difference[]) => void;
  onClose: () => void;
  busy?: boolean;
  children?: ReactNode;
}) {
  const { users, locations } = useSession();
  const words = { module, users, locations };
  // Only what would replace nothing starts ticked.
  const [ticked, setTicked] = useState(
    () => new Set(found.filter((item) => item.empty).map((item) => item.field)),
  );
  return (
    <Sheet
      title={`What ${source} says`}
      submitLabel="Use ticked"
      busy={busy}
      onClose={onClose}
      onSubmit={() => onUse(found.filter((item) => ticked.has(item.field)))}
    >
      <ul className="list">
        {found.map(({ field, yours, theirs }) => (
          <li key={field} className="difference">
            <label>
              <input
                type="checkbox"
                checked={ticked.has(field)}
                onChange={(event) => {
                  const next = new Set(ticked);
                  if (event.target.checked) next.add(field);
                  else next.delete(field);
                  setTicked(next);
                }}
              />
              <b>{fieldLabel(field, words)}</b>
            </label>
            <dl className="facts-list">
              <dt>Yours</dt>
              <dd>{valueWords(field, yours, words)}</dd>
              <dt>{source}</dt>
              <dd>{valueWords(field, theirs, words)}</dd>
            </dl>
          </li>
        ))}
      </ul>
      {children}
    </Sheet>
  );
}
