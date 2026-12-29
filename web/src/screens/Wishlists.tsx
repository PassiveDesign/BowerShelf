// Each person's list. Both see both; a mark on an entry is hidden from the list's owner.
import { useState } from "react";

import { api, messageOf } from "../api/client";
import { useLoad } from "../api/load";
import type { WishItem } from "../api/types";
import { moduleFor } from "../categories";
import { PRIORITIES } from "../forms/labels";
import { formatMoney } from "../forms/money";
import { Confirm } from "../parts/Confirm";
import { CopySheet } from "../parts/CopyForm";
import { Cover } from "../parts/Cover";
import { Empty } from "../parts/Empty";
import { Heading } from "../parts/Heading";
import { NeedsConnection, ServerButton } from "../parts/ServerButton";
import { ErrorNote } from "../parts/ErrorNote";
import { useToast } from "../parts/Toast";
import { useUndo } from "../parts/useUndo";
import { WishSheet } from "../parts/WishSheet";
import { Link, navigate } from "../router";
import { useSession } from "../session";

type Open = { what: "edit" | "delete" | "got"; item: WishItem } | null;

function Item({
  item,
  own,
  ownerName,
  onOpen,
  onChanged,
}: {
  item: WishItem;
  own: boolean;
  ownerName: string;
  onOpen: (open: Open) => void;
  onChanged: () => void;
}) {
  const { user } = useSession();
  const [problem, setProblem] = useState("");
  const module = moduleFor(item.title.category);
  const link = item.link && /^https?:/i.test(item.link) ? item.link : null;
  const name = item.title.name;

  async function mark(on: boolean) {
    setProblem("");
    try {
      const path = `/wishlist/${item.id}/mark`;
      await (on ? api.put(path) : api.remove(path));
    } catch (error) {
      setProblem(messageOf(error));
    }
    onChanged();
  }

  return (
    <li className="wish">
      <Cover cover={item.title.cover} name={name} creators={module?.creators(item.title.details)} />
      <span className="row-text">
        <b>
          <Link to={`/title/${item.title.id}`}>{name}</Link>
        </b>
        <small>{module?.summary(item.title)}</small>
        <small>
          {PRIORITIES[String(item.priority)]} priority
          {item.target_price_cents === null
            ? ""
            : ` · up to ${formatMoney(item.target_price_cents, item.currency)}`}
          {item.title.copies.length ? " · Already owned" : ""}
          {item.waiting ? " · Waiting to upload" : ""}
        </small>
        {item.notes ? <small>{item.notes}</small> : null}
        {!own && item.marked_by ? (
          <small>
            <b>Someone is on it</b>. Only you and others can see this, not {ownerName}.
          </small>
        ) : null}
        <ErrorNote message={problem} />
      </span>
      <span className="actions">
        {link ? (
          <a href={link} target="_blank" rel="noopener noreferrer">
            Link
          </a>
        ) : null}
        {own ? (
          <>
            {module ? (
              <ServerButton
                disabled={item.waiting}
                className="primary"
                aria-label={`Got it: ${name}`}
                onClick={() => onOpen({ what: "got", item })}
              >
                Got it
              </ServerButton>
            ) : (
              <span className="muted">Update BowerShelf to add this.</span>
            )}
            <ServerButton
              disabled={item.waiting}
              aria-label={`Edit ${name}`}
              onClick={() => onOpen({ what: "edit", item })}
            >
              Edit
            </ServerButton>
            <ServerButton
              disabled={item.waiting}
              className="danger-quiet"
              aria-label={`Delete ${name}`}
              onClick={() => onOpen({ what: "delete", item })}
            >
              Delete
            </ServerButton>
          </>
        ) : null}
        {!own && !item.marked_by ? (
          <ServerButton aria-label={`I’m on it: ${name}`} onClick={() => void mark(true)}>
            I’m on it
          </ServerButton>
        ) : null}
        {!own && item.marked_by === user.id ? (
          <ServerButton onClick={() => void mark(false)}>I’m not on it after all</ServerButton>
        ) : null}
      </span>
    </li>
  );
}

export function Wishlists({ query }: { query: URLSearchParams }) {
  const { user, users } = useSession();
  const toast = useToast();
  const people = [user, ...users.filter((person) => person.id !== user.id)];
  const person = people.find((one) => one.id === query.get("user")) ?? user;
  const own = person.id === user.id;
  const { data, error, reload } = useLoad<{ items: WishItem[] }>(`/wishlist?user=${person.id}`);
  const [open, setOpen] = useState<Open>(null);
  const undo = useUndo(reload);
  const close = () => setOpen(null);
  const done = () => {
    close();
    reload();
  };
  const module = open ? moduleFor(open.item.title.category) : undefined;

  return (
    <div className="page">
      <Heading>Wishlists</Heading>
      <div className="tabs-row" role="tablist" aria-label="Whose list">
        {people.map((one) => (
          <button
            key={one.id}
            type="button"
            role="tab"
            aria-selected={one.id === person.id}
            onClick={() => navigate(`/wishlists?user=${one.id}`, { replace: true })}
          >
            {one.id === user.id ? "Mine" : one.display_name}
          </button>
        ))}
      </div>
      <ErrorNote message={error?.message} />
      {data && data.items.length === 0 ? (
        <Empty title="Nothing wanted">
          <p>
            {own
              ? "Add something and choose “On my wishlist”, or use a title's page."
              : `${person.display_name} has nothing on their list.`}
          </p>
        </Empty>
      ) : null}
      <NeedsConnection />
      <ul className="list">
        {data?.items.map((item) => (
          <Item
            key={item.id}
            item={item}
            own={own}
            ownerName={person.display_name}
            onOpen={setOpen}
            onChanged={reload}
          />
        ))}
      </ul>
      {open?.what === "edit" ? (
        <WishSheet titleId={open.item.title_id} entry={open.item} onDone={done} onClose={close} />
      ) : null}
      {open?.what === "got" && module ? (
        <CopySheet
          heading={`Got it: ${open.item.title.name}`}
          module={module}
          version={open.item.version}
          create={async (values, version) => {
            await api.post(`/wishlist/${open.item.id}/got-it`, { version, copy: values });
            toast({ text: `${open.item.title.name} is yours` });
            navigate(`/title/${open.item.title_id}`);
          }}
          onDone={done}
          onClose={close}
        />
      ) : null}
      {open?.what === "delete" ? (
        <Confirm
          title={`Take ${open.item.title.name} off your list?`}
          message={
            open.item.title.copies.length === 0
              ? "Nobody owns it, so the title goes too unless it is on another list. It can be restored from the bin for 30 days."
              : "It can be restored from the bin for 30 days."
          }
          action="Delete"
          onClose={close}
          onConfirm={() =>
            undo.remove(
              `/wishlist/${open.item.id}?version=${open.item.version}`,
              `Removed ${open.item.title.name}`,
            )
          }
        />
      ) : null}
    </div>
  );
}
