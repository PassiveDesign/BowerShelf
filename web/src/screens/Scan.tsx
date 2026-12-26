// Scan a barcode, or type it. Typing is always there.
import { useEffect, useState, type FormEvent } from "react";

import { ErrorNote } from "../parts/ErrorNote";
import { navigate } from "../router";
import { fromTyped } from "../scan/barcode";
import { Camera } from "../scan/Camera";
import { makeDetector, type Detector } from "../scan/detector";
import { Found } from "../scan/Found";

export function Scan({ query }: { query: URLSearchParams }) {
  const code = query.get("code") ?? "";
  const [detector, setDetector] = useState<Detector | null>();
  const [typed, setTyped] = useState("");
  const [problem, setProblem] = useState("");
  useEffect(() => void makeDetector().then(setDetector), []);
  const show = (found: string) =>
    navigate(found ? `/scan?code=${found}` : "/scan", { replace: true });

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
      <h1>Scan</h1>
      {detector === null ? (
        <p>This browser cannot scan. Type the number under the bars</p>
      ) : detector && !code ? (
        <Camera detector={detector} onCode={show} />
      ) : null}
      {detector && code ? (
        <div>
          <button type="button" onClick={() => show("")}>
            Scan another
          </button>
        </div>
      ) : null}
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
      {code ? <Found code={code} /> : null}
    </div>
  );
}
