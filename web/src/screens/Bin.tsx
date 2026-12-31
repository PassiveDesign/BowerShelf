// Deleted things, kept for 30 days.
import { useState } from "react";

import { api, messageOf } from "../api/client";
import { useLoad } from "../api/load";
import type { BinItem, Page } from "../api/types";
import { Empty } from "../parts/Empty";
import { ErrorNote } from "../parts/ErrorNote";
import { Heading } from "../parts/Heading";
import { Pager } from "../parts/Pager";
import { NeedsConnection, ServerButton } from "../parts/ServerButton";
import { useToast } from "../parts/Toast";
import { useSession } from "../session";

const SIZE = 50;
const DAY = 24 * 60 * 60 * 1000;
const KINDS: Record<BinItem["type"], string> = {
  title: "Title",
  copy: "Copy",
  wishlist: "Wishlist entry",
  photo: "Photo",
  location: "Location",
  scan: "Scanned barcode",
  play: "Play",
};
const day = new Intl.DateTimeFormat("en-AU", { day: "numeric", month: "short", year: "numeric" });

export function daysLeft(expires: string, now: number): string {
  const days = Math.max(0, Math.ceil((Date.parse(expires) - now) / DAY));
  return `${days} ${days === 1 ? "day" : "days"} left`;
}

export function Bin() {
  const { refresh, categories } = useSession();
  const label = (key: string | null) =>
    key && (categories.find((one) => one.key === key)?.label ?? key);
  const toast = useToast();
  const [offset, setOffset] = useState(0);
  const { data, error, reload } = useLoad<Page<BinItem>>(`/bin?limit=${SIZE}&offset=${offset}`);
  const [problem, setProblem] = useState("");

  async function restore(item: BinItem) {
    setProblem("");
    try {
      await api.post(`/bin/${item.deletion_id}/restore`);
      toast({ text: `Restored ${item.name}` });
      if (item.type === "location") await refresh();
    } catch (failure) {
      setProblem(`${item.name}: ${messageOf(failure)}`);
    }
    reload();
  }

  return (
    <div className="page">
      <Heading>Bin</Heading>
      <ErrorNote message={problem || error?.message} />
      {data && data.total === 0 ? <Empty title="The bin is empty" /> : null}
      <NeedsConnection />
      <ul className="list">
        {data?.items.map((item) => (
          <li key={item.deletion_id} className="wish">
            <span className="row-text">
              <b>{item.name}</b>
              <small>
                {[label(item.category), KINDS[item.type], item.detail].filter(Boolean).join(" · ")}
              </small>
              <small>
                Deleted {day.format(new Date(item.deleted_at))} ·{" "}
                {daysLeft(item.expires_at, Date.now())}
              </small>
            </span>
            <ServerButton aria-label={`Restore ${item.name}`} onClick={() => void restore(item)}>
              Restore
            </ServerButton>
          </li>
        ))}
      </ul>
      <Pager offset={offset} size={SIZE} total={data?.total ?? 0} onChange={setOffset} />
    </div>
  );
}
