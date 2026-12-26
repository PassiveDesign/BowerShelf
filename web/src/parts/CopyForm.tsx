// Add or edit one copy, in a sheet.
import { useState } from "react";

import { api } from "../api/client";
import type { Copy } from "../api/types";
import type { CategoryModule } from "../categories/contract";
import { CopyFields, copyFieldNames } from "../forms/CopyFields";
import { BAD_MONEY, copyDraft, copyValues, filled } from "../forms/drafts";
import { changes, same } from "../forms/model";
import { useSave } from "../forms/useSave";
import { useSession } from "../session";
import { Dialog } from "./Dialog";
import { ErrorNote } from "./ErrorNote";
import { ServerButton } from "./ServerButton";
import { Sheet } from "./Sheet";
import { StaleDialog } from "./StaleDialog";

export type NewCopyValues = NonNullable<ReturnType<typeof copyValues>>;

const STACK_FIELDS = [
  "owner",
  "location_id",
  "details",
  "price_cents",
  "currency",
  "purchase_date",
  "bought_from",
  "notes",
] as const;

/** A copy that differs from the new one only in how many there are. */
export function identicalStack(copies: readonly Copy[], values: NewCopyValues): Copy | undefined {
  return copies.find((copy) => STACK_FIELDS.every((name) => same(copy[name], values[name])));
}

export function CopySheet({
  heading,
  module,
  copy,
  stacks = [],
  create,
  version: from = 1,
  onDone,
  onClose,
}: {
  heading: string;
  module: CategoryModule;
  copy?: Copy; // being edited
  stacks?: readonly Copy[]; // those a new copy could join
  create?: (values: NewCopyValues, version: number) => Promise<void>;
  version?: number; // of what creating takes away
  onDone: () => void;
  onClose: () => void;
}) {
  const session = useSession();
  const [draft, setDraft] = useState(() =>
    copyDraft(module, session.user.id, session.settings.currency, copy),
  );
  // What was there when the form opened.
  const [before] = useState(() => copy && copyValues(module, draft));
  const [ask, setAsk] = useState<{ stack: Copy; values: NewCopyValues } | null>(null);
  const form = useSave(copyFieldNames(module));

  async function add(values: NewCopyValues) {
    setAsk(null);
    await form.save(from, async (version) => {
      await create!(values, version);
      onDone();
    });
  }

  async function submit() {
    const values = copyValues(module, draft);
    if (!values) {
      form.setErrors([BAD_MONEY]);
      return;
    }
    if (copy) {
      const changed = changes(before!, values);
      if (Object.keys(changed).length === 0) return onClose();
      await form.save(copy.version, async (version) => {
        await api.patch(`/copies/${copy.id}`, version, changed);
        onDone();
      });
      return;
    }
    const fresh = { ...values, details: filled(values.details) };
    const stack = module.stacks ? identicalStack(stacks, fresh) : undefined;
    if (stack) setAsk({ stack, values: fresh });
    else await add(fresh);
  }

  async function join(stack: Copy, more: number | string) {
    setAsk(null);
    await form.save(stack.version, async (version) => {
      const quantity = stack.quantity + Number(more);
      await api.patch(`/copies/${stack.id}`, version, { quantity });
      onDone();
    });
  }

  return (
    <Sheet title={heading} onClose={onClose} onSubmit={() => void submit()} busy={form.busy}>
      <CopyFields
        module={module}
        draft={draft}
        onChange={setDraft}
        errors={form.errors}
        showQuantity={module.stacks || (copy?.quantity ?? 1) > 1}
      />
      <ErrorNote message={form.problem} />
      {ask ? (
        <Dialog title="You already have a stack like this" onClose={() => setAsk(null)}>
          <p>
            There {ask.stack.quantity === 1 ? "is 1" : `are ${ask.stack.quantity}`} with the same
            owner, place, condition, price and notes.
          </p>
          <div className="dialog-actions">
            <button type="button" onClick={() => void add(ask.values)}>
              Keep separate
            </button>
            <ServerButton
              disabled={ask.stack.waiting}
              className="primary"
              onClick={() => void join(ask.stack, ask.values.quantity)}
            >
              Add to that stack
            </ServerButton>
          </div>
        </Dialog>
      ) : null}
      {form.stale ? (
        <StaleDialog
          stale={form.stale}
          words={{ module, users: session.users, locations: session.locations }}
          onClose={form.dismiss}
          onKeepTheirs={onDone}
        />
      ) : null}
    </Sheet>
  );
}
