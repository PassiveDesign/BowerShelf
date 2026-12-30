// What a vendor offers. One or many, none is taken for the person.
import type { ReactNode } from "react";

import type { Candidate, SearchReply } from "../api/types";
import type { Badge } from "../categories/contract";
import { ServerButton } from "./ServerButton";
import { VendorBadge } from "./VendorBadge";

export const NOT_FOUND = "Not found. Try another search or add it by hand";

export interface Choosing {
  /** What it is, shown with each candidate. */
  tag?: (candidate: Candidate) => string;
  /** What it can be used as. With two or more, each has its own button. */
  choices?: (candidate: Candidate) => readonly { key: string; words: string }[];
}

export type Use = (candidate: Candidate, choice?: string) => void;

export function CandidateRow({
  candidate,
  busy = false,
  tag,
  choices,
  children,
  onUse,
}: Choosing & {
  candidate: Candidate;
  busy?: boolean;
  children?: ReactNode; // more about it
  onUse: Use;
}) {
  const offered = choices?.(candidate) ?? [];
  const button = (words: string, choice?: string) => (
    <ServerButton
      key={choice ?? words}
      disabled={busy}
      aria-label={`${words}: ${candidate.name}`}
      onClick={() => onUse(candidate, choice)}
    >
      {words}
    </ServerButton>
  );
  return (
    <li className="candidate">
      {candidate.image ? (
        <img className="cover whole" src={candidate.image} alt="" loading="lazy" />
      ) : null}
      <span className="row-text">
        <b>{candidate.name}</b>
        {tag ? <small>{tag(candidate)}</small> : null}
        <small>{candidate.detail}</small>
        <small>
          <a href={candidate.link} target="_blank" rel="noopener">
            View page
          </a>
        </small>
      </span>
      {offered.length > 1
        ? offered.map((choice) => button(choice.words, choice.key))
        : button("Use this", offered[0]?.key)}
      {children}
    </li>
  );
}

export function Candidates({
  reply,
  credit,
  badge,
  pictures,
  busy = false,
  tag,
  choices,
  onUse,
}: Choosing & {
  reply: SearchReply;
  credit: string;
  badge?: Badge;
  pictures?: boolean;
  busy?: boolean;
  onUse: Use;
}) {
  if (reply.candidates.length === 0) return <p role="status">{NOT_FOUND}</p>;
  return (
    <>
      <p className="muted">{credit}</p>
      <VendorBadge badge={badge} pictures={pictures} />
      <ul className="list">
        {reply.candidates.map((candidate) => (
          <CandidateRow
            key={candidate.ref}
            candidate={candidate}
            busy={busy}
            tag={tag}
            choices={choices}
            onUse={onUse}
          />
        ))}
      </ul>
      {reply.more ? <p className="muted">There are more. Add a word to narrow it down</p> : null}
    </>
  );
}
