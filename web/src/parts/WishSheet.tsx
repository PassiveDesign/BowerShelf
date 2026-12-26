// Put a title on your list, or change your entry.
import { useState } from "react";

import { api } from "../api/client";
import type { Entry } from "../api/types";
import { unknownModule } from "../categories/unknown";
import { BAD_TARGET, newId, wishDraft, wishValues } from "../forms/drafts";
import { changes } from "../forms/model";
import { useSave } from "../forms/useSave";
import { WishFields, WISH_FIELDS } from "../forms/WishFields";
import { add, SAVED_HERE } from "../local/add";
import { useSession } from "../session";
import { ErrorNote } from "./ErrorNote";
import { Sheet } from "./Sheet";
import { StaleDialog } from "./StaleDialog";
import { useToast } from "./Toast";

export function WishSheet({
  titleId,
  name = "",
  entry,
  onDone,
  onClose,
}: {
  titleId: string;
  name?: string; // of the title, for the list of what is waiting
  entry?: Entry;
  onDone: () => void;
  onClose: () => void;
}) {
  const { user, users, locations, settings } = useSession();
  const toast = useToast();
  // One id for this sheet, so a double tap adds one thing.
  const [id] = useState(newId);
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
      else {
        const data = { title_id: titleId, ...values };
        const how = await add({ type: "wishlist", id, data, user_id: user.id, label: name });
        if (how === "waiting") toast({ text: SAVED_HERE });
      }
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
