// The one tap that says a title was played today by the person signed in.
import { useRef, useState } from "react";

import { messageOf } from "../api/client";
import type { PlaySpec } from "../categories/contract";
import { ErrorNote } from "./ErrorNote";
import { usePlay } from "./playing";

export function PlayButton({
  title,
  spec,
  onChanged,
}: {
  title: { id: string; name: string };
  spec: PlaySpec;
  onChanged: () => void;
}) {
  const record = usePlay(onChanged);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const going = useRef(false);

  async function press() {
    if (going.current) return;
    going.current = true;
    setBusy(true);
    setProblem("");
    try {
      await record({ title, spec });
    } catch (error) {
      setProblem(messageOf(error));
    }
    going.current = false;
    setBusy(false);
  }

  return (
    <>
      <button type="button" className="primary" aria-disabled={busy} onClick={() => void press()}>
        {spec.button}
      </button>
      <ErrorNote message={problem} />
    </>
  );
}
