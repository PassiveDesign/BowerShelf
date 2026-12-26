// Another copy of a title that is already there. It can be done without the server.
import { useState } from "react";

import type { Copy } from "../api/types";
import type { CategoryModule } from "../categories/contract";
import { newId } from "../forms/drafts";
import { add, SAVED_HERE } from "../local/add";
import { useSession } from "../session";
import { CopySheet } from "./CopyForm";
import { useToast } from "./Toast";

export function AddCopy({
  title,
  module,
  scan,
  onDone,
  onClose,
}: {
  title: { id: string; name: string; copies: Copy[] };
  module: CategoryModule;
  scan?: string; // the saved barcode this completes
  onDone: () => void;
  onClose: () => void;
}) {
  const { user } = useSession();
  const toast = useToast();
  // Made when the sheet opens, so that saving twice adds one copy.
  const [id] = useState(newId);
  return (
    <CopySheet
      heading="Add a copy"
      module={module}
      stacks={title.copies}
      create={async (values) => {
        const data = {
          title_id: title.id,
          ...values,
          // What the phone knew of, to tell what someone else added meanwhile.
          seen: title.copies.map((copy) => copy.id).slice(0, 1000),
          ...(scan ? { scan_id: scan } : {}),
        };
        const entry = { type: "copy" as const, id, data, label: title.name };
        const how = await add({ ...entry, user_id: user.id });
        if (how === "waiting") toast({ text: SAVED_HERE });
      }}
      onDone={onDone}
      onClose={onClose}
    />
  );
}
