// Add something by hand: the title, then either a copy or a wishlist entry.
import { useState, type FormEvent } from "react";

import { api, ApiError } from "../api/client";
import type { Title } from "../api/types";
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
import { ErrorNote } from "../parts/ErrorNote";
import { Lookup } from "../parts/Lookup";
import { useToast } from "../parts/Toast";
import { Link, navigate } from "../router";
import { useSession } from "../session";

function NewTitle({ module }: { module: CategoryModule }) {
  const { user, settings } = useSession();
  const toast = useToast();
  // One id for this form, so a double tap adds one thing.
  const [id] = useState(newId);
  const [title, setTitle] = useState(() => titleDraft(module));
  const [own, setOwn] = useState(true);
  const [copy, setCopy] = useState(() => copyDraft(module, user.id, settings.currency));
  const [wish, setWish] = useState(() => wishDraft(settings.currency));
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
    const body = {
      id,
      category: module.key,
      ...values,
      details: filled(values.details),
      copies: copyNow ? [{ ...copyNow, details: filled(copyNow.details) }] : [],
      ...(wishNow ? { wishlist: wishNow } : {}),
    };
    await form.save(1, async () => {
      try {
        await api.post<Title>("/titles", body);
      } catch (error) {
        // The first try arrived after all.
        if (!(error instanceof ApiError && error.code === "id_exists")) throw error;
      }
      toast({ text: `Added ${values.name}` });
      navigate(`/title/${id}`);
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

export function Add() {
  const { categories } = useSession();
  const offered = categories.filter((category) => moduleFor(category.key));
  const [chosen, setChosen] = useState(offered[0]?.key ?? modules[0]!.key);
  const module = moduleFor(chosen);
  return (
    <div className="page">
      <h1>Add</h1>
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
      {module ? <NewTitle key={chosen} module={module} /> : null}
    </div>
  );
}
