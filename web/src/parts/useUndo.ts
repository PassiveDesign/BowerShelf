import { api } from "../api/client";
import { useToast } from "./Toast";
import { giveBackTo } from "./useModal";

/** Delete something, then offer to bring back exactly what that delete removed. */
export function useUndo(onChanged: () => void) {
  const toast = useToast();
  return {
    async remove(path: string, done: string, restored: () => void = onChanged): Promise<void> {
      let deletion: string | null;
      try {
        deletion = await api.remove(path);
        // What opened the question goes with what was deleted. Before the dialog closes.
        giveBackTo(document.querySelector<HTMLElement>("main h1"));
      } finally {
        // On a refusal too: what is on screen may be out of date.
        onChanged();
      }
      toast({
        text: done,
        undo: async () => {
          await api.post(`/bin/${deletion}/restore`);
          restored();
        },
      });
    },
  };
}
