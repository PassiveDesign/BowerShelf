// Edit a title's own fields.
import { useState } from "react";

import { api } from "../api/client";
import type { TitleRecord } from "../api/types";
import type { CategoryModule } from "../categories/contract";
import { titleDraft, titleValues } from "../forms/drafts";
import { changes } from "../forms/model";
import { TitleForm, titleFieldNames } from "../forms/TitleForm";
import { useSave } from "../forms/useSave";
import { useSession } from "../session";
import { ErrorNote } from "./ErrorNote";
import { Lookup } from "./Lookup";
import { Sheet } from "./Sheet";
import { StaleDialog } from "./StaleDialog";

export function TitleSheet({
  title,
  module,
  onDone,
  onClose,
}: {
  title: TitleRecord;
  module: CategoryModule;
  onDone: () => void;
  onClose: () => void;
}) {
  const { users, locations } = useSession();
  // As it was when the form opened: that is the version the save is made against.
  const [opened] = useState(title);
  const [draft, setDraft] = useState(() => titleDraft(module, opened));
  const [before] = useState(() => titleValues(module, draft));
  const form = useSave(titleFieldNames(module));

  async function submit() {
    const changed = changes(before, titleValues(module, draft));
    if (Object.keys(changed).length === 0) return onClose();
    // A cleared barcode box means none, not nothing.
    if ("barcodes" in changed) changed.barcodes ??= [];
    await form.save(opened.version, async (version) => {
      await api.patch(`/titles/${opened.id}`, version, changed);
      onDone();
    });
  }

  return (
    <Sheet
      title="Edit title"
      onClose={onClose}
      onSubmit={() => void submit()}
      busy={form.busy}
      above={
        module.unmatched?.(opened.details)
          ? module.lookups?.map((lookup) => (
              <Lookup
                key={lookup.key}
                module={module}
                lookup={lookup}
                draft={draft}
                onFill={setDraft}
              />
            ))
          : null
      }
    >
      <TitleForm module={module} draft={draft} onChange={setDraft} errors={form.errors} />
      <ErrorNote message={form.problem} />
      {form.stale ? (
        <StaleDialog
          stale={form.stale}
          words={{ module, users, locations }}
          onClose={form.dismiss}
          onKeepTheirs={onDone}
        />
      ) : null}
    </Sheet>
  );
}
