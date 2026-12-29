// Scan a barcode, or type it. Typing is always there.
import { useEffect, useState, type FormEvent } from "react";

import { ErrorNote } from "../parts/ErrorNote";
import { Heading } from "../parts/Heading";
import { usePlace } from "../place";
import { navigate } from "../router";
import { fromTyped } from "../scan/barcode";
import { Camera, cameraMissing } from "../scan/Camera";
import { makeDetector, type Detector } from "../scan/detector";
import { Found } from "../scan/Found";

type Reader =
  | { at: "loading" }
  | { at: "ready"; detector: Detector }
  | { at: "failed"; words: string; again: boolean };

export function Scan({ query }: { query: URLSearchParams }) {
  const code = query.get("code") ?? "";
  const { type, to } = usePlace();
  const [typed, setTyped] = useState("");
  const [problem, setProblem] = useState("");
  const [reader, setReader] = useState<Reader>({ at: "loading" });
  const [turn, setTurn] = useState(0);
  useEffect(() => {
    // Without a camera there is nothing to load a reader for.
    const missing = cameraMissing();
    if (missing) return setReader({ at: "failed", words: missing, again: false });
    let left = false;
    let made: Detector | undefined;
    setReader({ at: "loading" });
    makeDetector().then(
      (detector) => {
        if (left) return detector.close?.();
        made = detector;
        setReader({ at: "ready", detector });
      },
      () => {
        const words = "The barcode reader could not be loaded. Type the number under the bars";
        if (!left) setReader({ at: "failed", words, again: true });
      },
    );
    return () => {
      left = true;
      made?.close?.();
    };
  }, [turn]);
  const show = (found: string) =>
    navigate(to(found ? `/scan?code=${found}` : "/scan"), { replace: true });

  function submit(event: FormEvent) {
    event.preventDefault();
    setProblem("");
    try {
      show(fromTyped(typed));
      setTyped("");
    } catch (error) {
      setProblem((error as Error).message);
    }
  }

  return (
    <div className="page">
      <Heading>Scan</Heading>
      {reader.at === "failed" ? (
        <>
          <p role="status">{reader.words}</p>
          {reader.again ? (
            <div>
              <button type="button" onClick={() => setTurn((value) => value + 1)}>
                Try again
              </button>
            </div>
          ) : null}
        </>
      ) : code ? (
        reader.at === "ready" ? (
          <div>
            <button type="button" onClick={() => show("")}>
              Scan another
            </button>
          </div>
        ) : null
      ) : reader.at === "ready" ? (
        <Camera detector={reader.detector} onCode={show} />
      ) : (
        <p role="status">Getting ready to scan…</p>
      )}
      <form className="search-row" onSubmit={submit} noValidate>
        <input
          aria-label="Barcode"
          inputMode="numeric"
          placeholder="Number under the bars"
          value={typed}
          onChange={(event) => setTyped(event.target.value)}
        />
        <button type="submit">Look up</button>
      </form>
      <ErrorNote message={problem} />
      {code ? <Found code={code} type={type ?? undefined} /> : null}
    </div>
  );
}
