// What the person should know about the connection, above every page.
import { useLink } from "../local/link";
import { useSync } from "../local/sync";
import { Link } from "../router";
import { useSession } from "../session";
import { useUpdate } from "../worker";

const number = new Intl.NumberFormat("en-AU");
const clock = new Intl.DateTimeFormat("en-AU", { hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const date = new Intl.DateTimeFormat("en-AU", { day: "numeric", month: "short" });

/** "14:05", with the day when it was not today. */
export function when(moment: string): string {
  const then = new Date(moment);
  const today = then.toDateString() === new Date().toDateString();
  return today ? clock.format(then) : `${date.format(then)}, ${clock.format(then)}`;
}

export function SyncBanner() {
  const { signInAgain } = useSession();
  const { state } = useLink();
  const { progress, refused, syncedAt } = useSync();
  const update = useUpdate();
  return (
    <>
      {progress ? (
        <div className="banner progress" role="status">
          <progress value={progress.done} max={progress.total} />
          <span>
            Copying the collection to this phone: {number.format(progress.done)} of{" "}
            {number.format(progress.total)}
          </span>
        </div>
      ) : null}
      {state === "offline" ? (
        <p className="banner" role="status">
          Offline. Showing the copy{syncedAt ? ` from ${when(syncedAt)}` : ""}
        </p>
      ) : null}
      {state === "expired" ? (
        <p className="banner" role="status">
          Your session has ended{" "}
          <button type="button" onClick={signInAgain}>
            Sign in
          </button>
        </p>
      ) : null}
      {refused ? (
        <p className="banner" role="status">
          <Link to="/waiting">
            {refused} {refused === 1 ? "addition was" : "additions were"} not accepted
          </Link>
        </p>
      ) : null}
      {update ? (
        <p className="banner" role="status">
          A new version is ready{" "}
          <button type="button" onClick={update}>
            Reload
          </button>
        </p>
      ) : null}
    </>
  );
}
