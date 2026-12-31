// Recording a play, on the phone or at once, and taking it back.
import { api, ApiError } from "../api/client";
import type { PlaySpec } from "../categories/contract";
import { newId } from "../forms/drafts";
import { showDay, today } from "../lib/days";
import { add, SAVED_HERE } from "../local/add";
import { database } from "../local/copy";
import { link } from "../local/link";
import { queued, withdraw } from "../local/queue";
import { countQueue, exclusive, run } from "../local/sync";
import { useSession } from "../session";
import { useToast } from "./Toast";

export const MAY_HAVE = "It may have reached BowerShelf already. Connect to undo it";

/** Take back a play just recorded: off the phone if it never left, else off the server. */
export async function takeBack(id: string): Promise<void> {
  const db = await database();
  if (db && (await queued(db)).some((entry) => entry.id === id && entry.state !== "sent")) {
    if ((await exclusive(() => withdraw(db, id))) === "gone") {
      await countQueue();
      link.bump();
      return;
    }
  }
  if (link.get().state !== "online") throw new ApiError(0, "offline", MAY_HAVE);
  // Tried but not confirmed: send it first, so that there is one thing to delete.
  if (db && (await queued(db)).some((entry) => entry.id === id && entry.state === "waiting")) {
    await run();
  }
  await api.remove(`/plays/${id}?version=1`);
}

export interface NewPlay {
  title: { id: string; name: string };
  spec: PlaySpec;
  /** One for each tap, or for each time the sheet was opened: a double tap adds one play. */
  id?: string;
  played_on?: string;
  user_ids?: string[];
}

/** Record a play and say so, with Undo. */
export function usePlay(onChanged: () => void) {
  const { user } = useSession();
  const toast = useToast();
  return async function record({ title, spec, id = newId(), ...fields }: NewPlay): Promise<void> {
    const played_on = fields.played_on ?? today();
    const user_ids = fields.user_ids ?? [user.id];
    const how = await add({
      type: "play",
      id,
      data: { title_id: title.id, played_on, user_ids },
      user_id: user.id,
      label: `${title.name}, ${showDay(played_on)}`,
    });
    const when = played_on === today() ? "today" : `on ${showDay(played_on)}`;
    toast({
      text: `${spec.button} ${when}${how === "waiting" ? `. ${SAVED_HERE}` : ""}`,
      undo: async () => {
        await takeBack(id);
        onChanged();
      },
    });
    onChanged();
  };
}
