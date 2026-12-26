// Put a title on your list, or change your entry.
import { useState } from "react";

import { api } from "../api/client";
import type { Entry } from "../api/types";
import { unknownModule } from "../categories/unknown";
import { BAD_TARGET, wishDraft, wishValues } from "../forms/drafts";
import { changes } from "../forms/model";
import { useSave } from "../forms/useSave";
import { WishFields, WISH_FIELDS } from "../forms/WishFields";
import { useSession } from "../session";
import { ErrorNote } from "./ErrorNote";
import { Sheet } from "./Sheet";
import { StaleDialog } from "./StaleDialog";

export function WishSheet({
  titleId,
  entry,
  onDone,
  onClose,
}: {
  titleId: string;
  entry?: Entry;
  onDone: () => void;
  onClose: () => void;
}) {
  const { users, locations, settings } = useSession();
  const [opened] = useState(entry);
  const [draft, setDraft] = useState(() => wishDraft(settings.currency, opened));
  const [before] = useState(() => wishValues(draft));
  const form = useSave(WISH_FIELDS);

  async function submit() {
    const values = wishValues(draft);
    if (!values) {
      form.setErrors([BAD_TARGET]);
      return;
    }
    const changed = opened ? changes(before!, values) : {};
    if (opened && Object.keys(changed).length === 0) return onClose();
    await form.save(opened?.version ?? 1, async (version) => {
      if (opened) await api.patch(`/wishlist/${opened.id}`, version, changed);
      else await api.post("/wishlist", { title_id: titleId, ...values });
      onDone();
    });
  }

  return (
    <Sheet
      title={opened ? "Edit wishlist entry" : "Add to my wishlist"}
      onClose={onClose}
      onSubmit={() => void submit()}
      busy={form.busy}
    >
      <WishFields draft={draft} onChange={setDraft} errors={form.errors} />
      <ErrorNote message={form.problem} />
      {form.stale ? (
        <StaleDialog
          stale={form.stale}
          words={{ module: unknownModule(""), users, locations }}
          onClose={form.dismiss}
          onKeepTheirs={onDone}
        />
      ) : null}
    </Sheet>
  );
}
