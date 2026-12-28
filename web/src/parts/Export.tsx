// Downloads of the collection: everything, or one category as a spreadsheet file.
import { useState } from "react";

import { api, ApiError, messageOf } from "../api/client";
import { useLoad } from "../api/load";
import type { ExportInfo } from "../api/types";
import { size } from "./Backups";
import { ErrorNote } from "./ErrorNote";
import { NeedsConnection, ServerButton } from "./ServerButton";

const number = new Intl.NumberFormat("en-AU");
export const BUSY = "Two downloads are being made. Try again when one is done";

function follow(path: string): void {
  const link = document.createElement("a");
  link.href = path;
  link.download = "";
  link.click();
}

export function ExportView({ info, onPick }: { info: ExportInfo; onPick: (path: string) => void }) {
  return (
    <div className="actions wraps">
      <ServerButton onClick={() => onPick("/api/v1/export/everything.zip")}>
        Everything (JSON and photos): {number.format(info.titles)} titles,{" "}
        {number.format(info.photos)} photos, {size(info.bytes)}
      </ServerButton>
      {info.categories
        .filter((category) => category.titles > 0)
        .map((category) => (
          <ServerButton key={category.key} onClick={() => onPick(`/api/v1/export/${category.key}.csv`)}>
            {category.label} (CSV): {number.format(category.titles)}
          </ServerButton>
        ))}
    </div>
  );
}

export function Export() {
  const { data, error } = useLoad<ExportInfo>("/export");
  const [problem, setProblem] = useState("");

  async function pick(path: string) {
    setProblem("");
    try {
      // Asked first, so that an ended session, a busy server or no connection is said here.
      if ((await api.get<ExportInfo>("/export")).busy) setProblem(BUSY);
      else follow(path);
    } catch (failure) {
      if (!(failure instanceof ApiError && failure.status === 0)) setProblem(messageOf(failure));
    }
  }

  return (
    <section className="block" aria-label="Export">
      <h2>Export</h2>
      <p>A copy of the collection to read or to use elsewhere. It holds no passwords.</p>
      <ErrorNote message={error && error.status !== 0 ? error.message : problem} />
      {data ? <ExportView info={data} onPick={(path) => void pick(path)} /> : null}
      <NeedsConnection />
    </section>
  );
}
