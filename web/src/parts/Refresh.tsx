// Ask the vendor again about a title, and save only what the person ticks.
import { useState } from "react";

import { api, messageOf } from "../api/client";
import type { FetchReply, Title } from "../api/types";
import type { CategoryModule, LookupModule } from "../categories/contract";
import { changesFrom, differences, type Difference } from "../forms/differences";
import { titleDraft, titleValues } from "../forms/drafts";
import { titleFieldNames } from "../forms/TitleForm";
import { useSave } from "../forms/useSave";
import { useSession } from "../session";
import { Differences } from "./Differences";
import { ErrorNote } from "./ErrorNote";
import { ServerButton } from "./ServerButton";
import { StaleDialog } from "./StaleDialog";
import { useToast } from "./Toast";

export function Refresh({
  title,
  module,
  lookup,
  vendorId,
  onChanged,
}: {
  title: Title;
  module: CategoryModule;
  lookup: LookupModule;
  vendorId: string;
  onChanged: () => void;
}) {
  const { users, locations } = useSession();
  const toast = useToast();
  const form = useSave(titleFieldNames(module));
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  // The version the comparison was made against is the one the save names.
  const [offered, setOffered] = useState<{ version: number; found: Difference[] } | null>(null);
  const close = () => {
    setOffered(null);
    form.dismiss();
  };

  async function refresh() {
    setBusy(true);
    setProblem("");
    try {
      const reply = await api.post<FetchReply>("/lookups/fetch", {
        category: module.key,
        lookup: lookup.key,
        ref: vendorId,
        fresh: true,
      });
      const held = titleValues(module, titleDraft(module, title));
      const found = differences(module, held, reply.draft);
      if (found.length) setOffered({ version: title.version, found });
      else toast({ text: "Nothing has changed" });
    } catch (error) {
      setProblem(messageOf(error));
    } finally {
      setBusy(false);
    }
  }

  const done = () => {
    close();
    onChanged();
  };

  return (
    <>
      <ServerButton disabled={busy || title.waiting} onClick={() => void refresh()}>
        Refresh from {lookup.label}
      </ServerButton>
      <ErrorNote message={problem} />
      {offered ? (
        <Differences
          module={module}
          source={lookup.label}
          found={offered.found}
          busy={form.busy}
          onClose={close}
          onUse={(chosen) => {
            if (chosen.length === 0) return close();
            void form.save(offered.version, async (version) => {
              await api.patch(`/titles/${title.id}`, version, changesFrom(chosen));
              done();
            });
          }}
        >
          <ErrorNote message={form.problem} />
          {form.stale ? (
            <StaleDialog
              stale={form.stale}
              words={{ module, users, locations }}
              onClose={form.dismiss}
              onKeepTheirs={done}
            />
          ) : null}
        </Differences>
      ) : null}
    </>
  );
}
