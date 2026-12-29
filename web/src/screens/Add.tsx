// Add something by hand: the title, then either a copy or a wishlist entry.
import { useEffect, useState, type FormEvent } from "react";

import type { Copy, Entry, TitleRecord } from "../api/types";
import { modules, moduleFor } from "../categories";
import type { CategoryModule } from "../categories/contract";
import { CopyFields, copyFieldNames } from "../forms/CopyFields";
import {
  BAD_MONEY,
  BAD_TARGET,
  copyDraft,
  copyValues,
  filled,
  newId,
  titleDraft,
  titleValues,
  wishDraft,
  wishValues,
} from "../forms/drafts";
import { TitleForm, titleFieldNames } from "../forms/TitleForm";
import { useSave } from "../forms/useSave";
import { WishFields, WISH_FIELDS } from "../forms/WishFields";
import { add, offlineErrors, SAVED_HERE } from "../local/add";
import { database } from "../local/copy";
import type { Queued } from "../local/db";
import { useLink } from "../local/link";
import { queued } from "../local/queue";
import { ErrorNote } from "../parts/ErrorNote";
import { Heading } from "../parts/Heading";
import { Lookup } from "../parts/Lookup";
import { useToast } from "../parts/Toast";
import { Link, navigate } from "../router";
import { useSession } from "../session";

/** What the form starts with: from a scan, a chosen candidate or a refused addition. */
export interface Start {
  barcode?: string;
  owner?: string;
  note?: string;
  scan?: string; // the saved barcode this completes
  lookup?: string;
  ref?: string;
  etched?: string; // typed from the record while choosing
  entry?: Queued; // being corrected
}

type Data = Record<string, unknown>;

function NewTitle({ module, start }: { module: CategoryModule; start: Start }) {
  const { user, settings } = useSession();
  const toast = useToast();
  const online = useLink().state === "online";
  const before = start.entry?.data;
  const beforeCopy = (before?.copies as Data[] | undefined)?.[0];
  const beforeWish = before?.wishlist as Data | undefined;
  // One id for each thing this form makes, so a double tap adds one of each.
  const [ids] = useState(() => ({
    title: start.entry?.id ?? newId(),
    copy: (beforeCopy?.id as string | undefined) ?? newId(),
    wish: (beforeWish?.id as string | undefined) ?? newId(),
  }));
  const [title, setTitle] = useState(() =>
    before
      ? titleDraft(module, before as unknown as TitleRecord)
      : { ...titleDraft(module), barcodes: start.barcode ?? "" },
  );
  const [own, setOwn] = useState(!beforeWish);
  const [copy, setCopy] = useState(() => {
    const held = beforeCopy as unknown as Copy | undefined;
    const draft = copyDraft(module, start.owner ?? user.id, settings.currency, held);
    return start.note && !held ? { ...draft, notes: start.note } : draft;
  });
  const [wish, setWish] = useState(() =>
    wishDraft(settings.currency, beforeWish as unknown as Entry | undefined),
  );
  const [etched, setEtched] = useState(start.etched ?? "");
  const etchedField = module.copyFields.find((spec) => spec.key === module.etched);
  const form = useSave([
    ...titleFieldNames(module),
    ...(own ? copyFieldNames(module) : WISH_FIELDS),
  ]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const copyNow = own ? copyValues(module, copy) : null;
    const wishNow = own ? null : wishValues(wish);
    if (own && !copyNow) return form.setErrors([BAD_MONEY]);
    if (!own && !wishNow) return form.setErrors([BAD_TARGET]);
    const values = titleValues(module, title);
    const sent = {
      ...values,
      details: filled(values.details),
    };
    const newCopy = copyNow && { ...copyNow, details: filled(copyNow.details) };
    if (!online) {
      const errors = offlineErrors(module, sent, newCopy, wishNow);
      if (errors.length) return form.setErrors(errors);
    }
    const scan = start.scan ?? before?.scan_id;
    const data = {
      category: module.key,
      ...sent,
      copies: newCopy ? [{ id: ids.copy, ...newCopy }] : [],
      ...(wishNow ? { wishlist: { id: ids.wish, ...wishNow } } : {}),
      ...(scan ? { scan_id: scan } : {}),
    };
    await form.save(1, async () => {
      const entry = { type: "title" as const, id: ids.title, data, label: values.name };
      const how = await add({ ...entry, user_id: user.id });
      toast({ text: how === "added" ? `Added ${values.name}` : SAVED_HERE });
      navigate(`/title/${ids.title}`);
    });
  }

  return (
    <>
      {module.lookups?.map((lookup) => (
        <Lookup
          key={lookup.key}
          module={module}
          lookup={lookup}
          draft={title}
          onFill={setTitle}
          chosen={start.lookup === lookup.key ? start.ref : undefined}
          onEtched={setEtched}
        />
      ))}
      <form className="block" onSubmit={submit} noValidate>
        <TitleForm module={module} draft={title} onChange={setTitle} errors={form.errors} />
        <fieldset className="field choices">
          <legend>What is this?</legend>
          <label>
            <input type="radio" name="kind" checked={own} onChange={() => setOwn(true)} />I own it
          </label>
          <label>
            <input type="radio" name="kind" checked={!own} onChange={() => setOwn(false)} />
            On my wishlist
          </label>
        </fieldset>
        {own && etchedField && etched && copy.details[etchedField.key] !== etched ? (
          <p className="offer">
            You typed <b>{etched}</b>{" "}
            <button
              type="button"
              onClick={() =>
                setCopy({ ...copy, details: { ...copy.details, [etchedField.key]: etched } })
              }
            >
              Use it as {etchedField.label}
            </button>
          </p>
        ) : null}
        {own ? (
          <CopyFields module={module} draft={copy} onChange={setCopy} errors={form.errors} />
        ) : (
          <WishFields draft={wish} onChange={setWish} errors={form.errors} />
        )}
        <ErrorNote message={form.problem} />
        <button type="submit" className="primary" disabled={form.busy}>
          Add
        </button>
      </form>
    </>
  );
}

function startFrom(query: URLSearchParams, entry: Queued | undefined): Start {
  const given = (name: string) => query.get(name) ?? undefined;
  return {
    barcode: given("barcode"),
    owner: given("owner"),
    note: given("note"),
    scan: given("scan"),
    lookup: given("lookup"),
    ref: given("ref"),
    etched: given("etched"),
    entry,
  };
}

export function Add({ query = new URLSearchParams() }: { query?: URLSearchParams }) {
  const { categories } = useSession();
  const offered = categories.filter((category) => moduleFor(category.key));
  const [chosen, setChosen] = useState(
    query.get("category") ?? offered[0]?.key ?? modules[0]!.key,
  );
  const module = moduleFor(chosen);
  // A refused addition being corrected is read before the form is made.
  const waiting = query.get("waiting");
  const [entry, setEntry] = useState<Queued | null | undefined>(waiting ? null : undefined);
  useEffect(() => {
    if (!waiting) return;
    void (async () => {
      const db = await database();
      setEntry(db ? (await queued(db)).find((held) => held.id === waiting) : undefined);
    })();
  }, [waiting]);

  return (
    <div className="page">
      <Heading>Add</Heading>
      {/* On one line, so that the form stays where it was. */}
      <p className="actions">
        <Link to="/scan">Scan a barcode instead</Link>
        {offered
          .find((category) => category.key === chosen)
          ?.accounts?.map((account) => (
            <Link key={account.key} to={`/import?category=${chosen}`}>
              Import from {account.label} instead
            </Link>
          ))}
      </p>
      <div className="field">
        <label htmlFor="category">Category</label>
        <select id="category" value={chosen} onChange={(event) => setChosen(event.target.value)}>
          {offered.map((category) => (
            <option key={category.key} value={category.key}>
              {category.label}
            </option>
          ))}
        </select>
      </div>
      {offered.find((category) => category.key === chosen)?.imports.length ? (
        <p>
          <Link to={`/import?category=${chosen}`}>Import a file instead</Link>
        </p>
      ) : null}
      {module && entry !== null ? (
        <NewTitle key={chosen} module={module} start={startFrom(query, entry)} />
      ) : null}
    </div>
  );
}
