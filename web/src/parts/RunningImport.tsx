// An import that is at work, or waits to be confirmed, is linked so that it is not lost.
import { useEffect, useState } from "react";

import { typePath } from "../addresses";
import type { ImportJob } from "../api/types";
import { useLink } from "../local/link";
import { Link } from "../router";
import { currentJob } from "../screens/AccountImport";
import { useSession } from "../session";

const WORDS: Partial<Record<ImportJob["state"], string>> = {
  asking: "An import is still running",
  details: "An import is still running",
  ready: "An import is waiting for you to confirm",
};

export function RunningImport({ type }: { type: string }) {
  const { categories } = useSession();
  const { version } = useLink();
  const accounts = !!categories.find((one) => one.key === type)?.accounts?.length;
  const [job, setJob] = useState<ImportJob | null>(null);
  useEffect(() => {
    if (!accounts) return;
    let left = false;
    currentJob().then(
      (found) => !left && setJob(found),
      () => {}, // no answer shows nothing
    );
    return () => {
      left = true;
    };
  }, [accounts, version]);
  const words = job?.category === type ? WORDS[job.state] : undefined;
  return words ? (
    <p>
      <Link to={typePath(type, "import")}>{words}</Link>
    </p>
  ) : null;
}
