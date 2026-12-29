// The newest of one type, in a short row above its list.
import { useLoad } from "../api/load";
import type { Recent as Newest } from "../api/types";
import { moduleFor } from "../categories";
import { Link } from "../router";
import { Cover } from "./Cover";

export function Recent({ type }: { type: string }) {
  const { data } = useLoad<Newest>(`/recent?${new URLSearchParams({ category: type })}`);
  return (
    <section className="recent">
      <h2>Recently added</h2>
      <ul className="recent-row">
        {data?.items.map((item) => (
          <li key={item.id}>
            <Link to={`/title/${item.id}`}>
              <Cover
                cover={item.summary.cover}
                name={item.name}
                creators={moduleFor(item.category)?.creators(item.details)}
              />
              <span className="name">{item.name}</span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
