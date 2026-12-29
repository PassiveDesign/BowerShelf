// "Which type is it?" Nothing says what the thing is, so the person does.
import { useEffect } from "react";

import { typePath } from "../addresses";
import { database } from "../local/copy";
import { queued } from "../local/queue";
import { Heading } from "../parts/Heading";
import { moduleFor } from "../categories";
import { typesInOrder, usePlace } from "../place";
import { Link, navigate } from "../router";
import { useSession } from "../session";

export function Choose({ query }: { query: URLSearchParams }) {
  const { categories } = useSession();
  const { type } = usePlace();
  const barcode = query.get("barcode");
  // A refused addition knows its own type.
  const waiting = type === null ? query.get("waiting") : null;
  useEffect(() => {
    if (!waiting) return;
    let left = false;
    void (async () => {
      const db = await database();
      const entry = db ? (await queued(db)).find((held) => held.id === waiting) : undefined;
      const own = entry?.data.category;
      if (!left && typeof own === "string") {
        navigate(typePath(own, "add", query), { replace: true });
      }
    })();
    return () => {
      left = true;
    };
  }, [waiting]);

  // Where it was opened from comes first; the rest keep the order of the tiles.
  const offered = typesInOrder(categories, [])
    .filter((one) => {
      const module = moduleFor(one.key);
      return module && (!barcode || module.barcodes);
    })
    .sort((a, b) => Number(b.key === type) - Number(a.key === type));

  return (
    <div className="page">
      <Heading>Which type is it?</Heading>
      {barcode ? <p className="muted">Barcode {barcode}</p> : null}
      <ul className="types">
        {offered.map((one) => (
          <li key={one.key}>
            <Link className="type-tile" to={typePath(one.key, "add", query)}>
              <b>{one.label}</b>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
