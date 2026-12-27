// What a vendor offers. One or many, none is taken for the person.
import type { ReactNode } from "react";

import type { Candidate, SearchReply } from "../api/types";
import type { Badge } from "../categories/contract";
import { VendorBadge } from "./VendorBadge";

export const NOT_FOUND = "Not found. Try another search or add it by hand";

export function CandidateRow({
  candidate,
  busy = false,
  actions,
  children,
  onUse,
}: {
  candidate: Candidate;
  busy?: boolean;
  actions?: ReactNode; // instead of "Use this"
  children?: ReactNode; // more about it
  onUse: (candidate: Candidate) => void;
}) {
  return (
    <li className="candidate">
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
      {actions ?? (
        <button
          type="button"
          disabled={busy}
          aria-label={`Use this: ${candidate.name}`}
          onClick={() => onUse(candidate)}
        >
          Use this
        </button>
      )}
      {children}
    </li>
  );
}

export function Candidates({
  reply,
  credit,
  badge,
  busy = false,
  onUse,
}: {
  reply: SearchReply;
  credit: string;
  badge?: Badge;
  busy?: boolean;
  onUse: (candidate: Candidate) => void;
}) {
  if (reply.candidates.length === 0) return <p role="status">{NOT_FOUND}</p>;
  return (
    <>
      <p className="muted">{credit}</p>
      <VendorBadge badge={badge} />
      <ul className="list">
        {reply.candidates.map((candidate) => (
          <CandidateRow key={candidate.ref} candidate={candidate} busy={busy} onUse={onUse} />
        ))}
      </ul>
      {reply.more ? <p className="muted">There are more. Add a word to narrow it down</p> : null}
    </>
  );
}
