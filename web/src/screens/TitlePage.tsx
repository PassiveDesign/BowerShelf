// One title: what it is, each copy, its photos, and who wants it.
import { useLayoutEffect, useState } from "react";

import { typePath } from "../addresses";
import { api, messageOf } from "../api/client";
import { useLoad } from "../api/load";
import type { Copy, Entry, Title } from "../api/types";
import { moduleFor } from "../categories";
import type { CategoryModule } from "../categories/contract";
import { RawDetails, unknownModule } from "../categories/unknown";
import { PRIORITIES } from "../forms/labels";
import { formatMoney } from "../forms/money";
import { fromSteam } from "../lib/playtime";
import { AddCopy } from "../parts/AddCopy";
import { Confirm } from "../parts/Confirm";
import { CopySheet } from "../parts/CopyForm";
import { Cover } from "../parts/Cover";
import { EmptyPage } from "../parts/EmptyPage";
import { ErrorNote } from "../parts/ErrorNote";
import { Heading } from "../parts/Heading";
import { Photos } from "../parts/Photos";
import { Plays } from "../parts/Plays";
import { Refresh } from "../parts/Refresh";
import { NeedsConnection, ServerButton } from "../parts/ServerButton";
import { Stars } from "../parts/Stars";
import { StatusChoice } from "../parts/StatusChoice";
import { TitleFacts } from "../parts/TitleFacts";
import { TitleSheet } from "../parts/TitleSheet";
import { useToast } from "../parts/Toast";
import { useUndo } from "../parts/useUndo";
import { showsPictures, VendorBadge } from "../parts/VendorBadge";
import { WishSheet } from "../parts/WishSheet";
import { personName } from "../people";
import { usePlace } from "../place";
import { Link, navigate } from "../router";
import { useSession } from "../session";

type Open =
  | { what: "edit" }
  | { what: "add-copy" }
  | { what: "edit-copy"; copy: Copy }
  | { what: "delete-copy"; copy: Copy }
  | { what: "delete" }
  | { what: "wish" }
  | null;

const count = (number: number, one: string, many: string) =>
  number ? `${number} ${number === 1 ? one : many}` : "";

/** "2 copies, 3 photos and 1 wishlist entry" */
export function goingWith(title: Title): string {
  const parts = [
    count(title.copies.length, "copy", "copies"),
    count(title.photos.length, "photo", "photos"),
    count(title.wishlist.length, "wishlist entry", "wishlist entries"),
    count(title.plays.length, "play", "plays"),
  ].filter(Boolean);
  const last = parts.pop();
  return parts.length ? `${parts.join(", ")} and ${last}` : (last ?? "");
}

function CopyBlock({
  title,
  copy,
  module,
  known,
  onOpen,
  onChanged,
}: {
  title: Title;
  copy: Copy;
  module: CategoryModule;
  known: boolean;
  onOpen: (open: Open) => void;
  onChanged: () => void;
}) {
  const { users, locations } = useSession();
  const owner = personName(users, copy.owner);
  const place = locations.find((location) => location.id === copy.location_id)?.name;
  // What the module has no field for is shown under its stored name, and never sent.
  const fields = new Set(module.copyFields.map((spec) => spec.key));
  const others = Object.fromEntries(
    Object.entries(copy.details).filter(([key]) => !fields.has(key)),
  );
  const facts: [string, string | null | undefined][] = [
    ["Condition", module.condition(copy)],
    ...(module.copyFacts?.(copy) ?? []),
    ["Quantity", copy.quantity > 1 ? String(copy.quantity) : ""],
    ["Location", module.where?.(copy) || place],
    [
      "Price paid",
      copy.price_cents === null ? "" : formatMoney(copy.price_cents, copy.currency),
    ],
    ["Purchase date", copy.purchase_date],
    ["Where bought", copy.bought_from],
    ["Notes", copy.notes],
  ];
  return (
    <li className="block copy">
      <div className="page-head">
        <h3>{owner}</h3>
        <div className="actions">
          <ServerButton
            disabled={copy.waiting}
            aria-label={`Edit ${owner}’s copy`}
            onClick={() => onOpen({ what: "edit-copy", copy })}
          >
            Edit
          </ServerButton>
          <ServerButton
            disabled={copy.waiting}
            className="danger-quiet"
            aria-label={`Delete ${owner}’s copy`}
            onClick={() => onOpen({ what: "delete-copy", copy })}
          >
            Delete
          </ServerButton>
        </div>
      </div>
      <NeedsConnection />
      {copy.waiting ? <p className="muted">Waiting to upload</p> : null}
      <dl className="facts-list">
        {facts
          .filter(([, value]) => value)
          .map(([label, value]) => (
            <div key={label} className="fact-pair">
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
      </dl>
      {known && Object.keys(others).length > 0 ? <h4>Other details</h4> : null}
      <RawDetails details={others} />
      <Photos title={title} copyId={copy.id} onChanged={onChanged} />
    </li>
  );
}

function Wanted({ entry }: { entry: Entry }) {
  const { users } = useSession();
  const link = entry.link && /^https?:/i.test(entry.link) ? entry.link : null;
  return (
    <li className="wish">
      <span className="row-text">
        <b>{personName(users, entry.user_id)}</b>
        {entry.waiting ? <small>Waiting to upload</small> : null}
        <small>
          {PRIORITIES[String(entry.priority)]} priority
          {entry.target_price_cents === null
            ? ""
            : ` · up to ${formatMoney(entry.target_price_cents, entry.currency)}`}
        </small>
        {entry.notes ? <small>{entry.notes}</small> : null}
      </span>
      {link ? (
        <a href={link} target="_blank" rel="noopener noreferrer">
          Link
        </a>
      ) : null}
    </li>
  );
}

/** A vendor's picture, shown while online when there is nothing stored. */
function LiveCover({ id, name, creators }: { id: string; name: string; creators: string }) {
  const { data } = useLoad<{ url: string } | null>(`/titles/${id}/live-image`);
  return <Cover cover={null} live={data?.url} name={name} creators={creators} large />;
}

/** Where the title's details came from: the credit, a refresh and the cover. */
function Sources({
  title,
  module,
  onChanged,
}: {
  title: Title;
  module: CategoryModule;
  onChanged: () => void;
}) {
  const toast = useToast();
  const [problem, setProblem] = useState("");
  const [removing, setRemoving] = useState(false);
  const { categories } = useSession();
  const storesCovers =
    categories.find((item) => item.key === title.category)?.stores_covers !== false;
  const found = (module.lookups ?? []).flatMap((lookup) => {
    const id = lookup.ref(title.details);
    return id === null ? [] : [{ lookup, id, page: lookup.page(title.details) }];
  });

  async function lookForCover() {
    setProblem("");
    try {
      await api.post(`/titles/${title.id}/cover`);
      toast({ text: "Looking for a cover. It can take a minute" });
    } catch (error) {
      setProblem(messageOf(error));
    }
  }

  const stored = title.cover?.type === "cover" ? title.cover : null;

  return (
    <>
      {found.map(({ lookup, id, page }) => (
        <div key={lookup.key} className="source">
          <p className="muted">
            {page ? (
              <a href={page} target="_blank" rel="noopener">
                {lookup.credit}
              </a>
            ) : (
              lookup.credit
            )}
          </p>
          {lookup.coverCredit && stored?.source === lookup.key ? (
            <p className="muted">
              {page ? (
                <a href={page} target="_blank" rel="noopener">
                  {lookup.coverCredit}
                </a>
              ) : (
                lookup.coverCredit
              )}
            </p>
          ) : null}
          <VendorBadge badge={lookup.badge} pictures={showsPictures(categories, lookup.key)} />
          <div className="actions">
            <Refresh
              title={title}
              module={module}
              lookup={lookup}
              vendorId={id}
              onChanged={onChanged}
            />
            {!storesCovers ? null : (
              <ServerButton disabled={title.waiting} onClick={() => void lookForCover()}>
                {title.cover?.type === "cover" ? "Look for the cover again" : "Look for a cover"}
              </ServerButton>
            )}
          </div>
        </div>
      ))}
      {stored ? (
        <div className="actions">
          <ServerButton
            className="danger-quiet"
            disabled={title.waiting}
            onClick={() => setRemoving(true)}
          >
            Remove this cover
          </ServerButton>
        </div>
      ) : null}
      <ErrorNote message={problem} />
      {removing && stored ? (
        <Confirm
          title="Remove this cover?"
          message={
            storesCovers
              ? "It is not fetched again unless you choose Look for a cover."
              : "It is not fetched again."
          }
          action="Remove"
          onClose={() => setRemoving(false)}
          onConfirm={async () => {
            await api.remove(`/covers/${stored.id}`);
            onChanged();
          }}
        />
      ) : null}
    </>
  );
}

function Loaded({ title, reload }: { title: Title; reload: () => void }) {
  // The menu and the bar follow the title's own type, however it was reached.
  const { belongs } = usePlace();
  useLayoutEffect(() => belongs(title.category), [title.category, belongs]);
  const { user, users, categories } = useSession();
  const [open, setOpen] = useState<Open>(null);
  const undo = useUndo(reload);
  // Reloading a title that was just deleted would only fail.
  const undoTitle = useUndo(() => {});
  const known = moduleFor(title.category);
  const label = categories.find((item) => item.key === title.category)?.label ?? title.category;
  const module = known ?? unknownModule(title.category, label);
  const mine = title.wishlist.find((entry) => entry.user_id === user.id);
  const sourced = module.lookups?.some((lookup) => lookup.ref(title.details) !== null);
  const close = () => setOpen(null);
  const done = () => {
    setOpen(null);
    reload();
  };

  return (
    <div className="page">
      <div className="title-head">
        {title.cover === null && sourced ? (
          <LiveCover id={title.id} name={title.name} creators={module.creators(title.details)} />
        ) : (
          <Cover
            cover={title.cover}
            name={title.name}
            creators={module.creators(title.details)}
            large
          />
        )}
        <div>
          <Heading>{title.name}</Heading>
          {module.creators(title.details) ? (
            <p className="muted">{module.creators(title.details)}</p>
          ) : null}
          {title.cover?.type === "cover" && title.cover.album ? (
            <p className="muted">Album cover: your pressing may look different</p>
          ) : null}
          {title.waiting ? <p className="muted">Waiting to upload</p> : null}
          <div className="actions">
            <ServerButton disabled={title.waiting} onClick={() => setOpen({ what: "edit" })}>
              Edit title
            </ServerButton>
            {known ? (
              <button type="button" onClick={() => setOpen({ what: "add-copy" })}>
                Add a copy
              </button>
            ) : null}
            {mine ? null : (
              <button type="button" onClick={() => setOpen({ what: "wish" })}>
                Add to my wishlist
              </button>
            )}
            <ServerButton
              disabled={title.waiting}
              className="danger-quiet"
              onClick={() => setOpen({ what: "delete" })}
            >
              Delete title
            </ServerButton>
          </div>
          <NeedsConnection />
          {known ? null : <p className="muted">Update BowerShelf to add more of these.</p>}
          <Sources title={title} module={module} onChanged={reload} />
        </div>
      </div>
      <section className="block">
        <h2>Details</h2>
        <TitleFacts title={title} module={known} label={label} />
      </section>
      {module.plays && title.copies.length > 0 ? (
        <Plays title={title} spec={module.plays} onChanged={reload} />
      ) : null}
      <section className="block">
        <h2>{module.statuses ? "Rating and status" : "Rating"}</h2>
        <Stars key={title.id} title={title} onChanged={reload} />
        {module.statuses ? (
          <StatusChoice title={title} statuses={module.statuses} onChanged={reload} />
        ) : null}
      </section>
      {title.playtimes?.length ? (
        <section className="block" aria-label="Playing time">
          {fromSteam(title.playtimes, users).map((line) => (
            <p key={line}>{line}</p>
          ))}
        </section>
      ) : null}
      <section className="block">
        <h2>Copies</h2>
        {title.copies.length === 0 ? <p className="muted">Nobody owns this yet.</p> : null}
        <ul className="list">
          {title.copies.map((copy) => (
            <CopyBlock
              key={copy.id}
              title={title}
              copy={copy}
              module={module}
              known={known !== undefined}
              onOpen={setOpen}
              onChanged={reload}
            />
          ))}
        </ul>
      </section>
      {title.wishlist.length > 0 ? (
        <section className="block">
          <h2>Wanted by</h2>
          <ul className="list">
            {title.wishlist.map((entry) => (
              <Wanted key={entry.id} entry={entry} />
            ))}
          </ul>
        </section>
      ) : null}

      {open?.what === "edit" ? (
        <TitleSheet title={title} module={module} onDone={done} onClose={close} />
      ) : null}
      {open?.what === "add-copy" ? (
        <AddCopy title={title} module={module} onDone={done} onClose={close} />
      ) : null}
      {open?.what === "edit-copy" ? (
        <CopySheet
          heading="Edit copy"
          module={module}
          copy={open.copy}
          onDone={done}
          onClose={close}
        />
      ) : null}
      {open?.what === "wish" ? (
        <WishSheet titleId={title.id} name={title.name} onDone={done} onClose={close} />
      ) : null}
      {open?.what === "delete-copy" ? (
        <Confirm
          title="Delete this copy?"
          message={[
            "It",
            title.photos.some((photo) => photo.copy_id === open.copy.id) ? " and its photos" : "",
            " can be restored from the bin for 30 days.",
          ].join("")}
          action="Delete"
          onClose={close}
          onConfirm={() =>
            undo.remove(`/copies/${open.copy.id}?version=${open.copy.version}`, "Copy deleted")
          }
        />
      ) : null}
      {open?.what === "delete" ? (
        <Confirm
          title={`Delete ${title.name}?`}
          message={`${goingWith(title) ? `${goingWith(title)} will go with it. ` : ""}It can be restored from the bin for 30 days.`}
          action="Delete"
          onClose={close}
          onConfirm={async () => {
            try {
              await undoTitle.remove(
                `/titles/${title.id}?version=${title.version}`,
                `Deleted ${title.name}`,
                () => navigate(`/title/${title.id}`),
              );
            } catch (failure) {
              reload(); // what is on screen is out of date
              throw failure;
            }
            navigate(typePath(title.category));
          }}
        />
      ) : null}
    </div>
  );
}

export function TitlePage({ id }: { id: string }) {
  const { to } = usePlace();
  const { data, error, reload } = useLoad<Title>(`/titles/${encodeURIComponent(id)}`);
  // A deleted title stays on screen for no longer than it takes to say so.
  if (error) {
    return (
      <EmptyPage title="This title is not here">
        <ErrorNote message={error.message} />
        <p>
          <Link to={to("/bin")}>Look in the bin</Link>
        </p>
      </EmptyPage>
    );
  }
  if (!data) return <EmptyPage title="Loading…" />;
  return <Loaded title={data} reload={reload} />;
}
