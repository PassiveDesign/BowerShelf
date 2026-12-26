import { api } from "../api/client";
import { useToast } from "./Toast";

/** Delete something, then offer to bring back exactly what that delete removed. */
export function useUndo(onChanged: () => void) {
  const toast = useToast();
  return {
    async remove(path: string, done: string, restored: () => void = onChanged): Promise<void> {
      let deletion: string | null;
      try {
        deletion = await api.remove(path);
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
