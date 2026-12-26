import { useState, type FormEvent } from "react";

import { useLoad } from "../api/load";
import type { Home as HomeData } from "../api/types";
import { moduleFor } from "../categories";
import { Empty } from "../parts/Empty";
import { ErrorNote } from "../parts/ErrorNote";
import { ListRow } from "../parts/ListRow";
import { Link, navigate } from "../router";
import { useSession } from "../session";

const number = new Intl.NumberFormat("en-AU");

export function Home() {
  const { users, categories } = useSession();
  const { data, error } = useLoad<HomeData>("/home");
  const [query, setQuery] = useState("");
  const label = (key: string) => categories.find((item) => item.key === key)?.label ?? key;

  function search(event: FormEvent) {
    event.preventDefault();
    navigate(`/collection?${new URLSearchParams({ q: query })}`);
  }

  return (
    <div className="page">
      <h1>Home</h1>
      <form className="search-row" role="search" onSubmit={search}>
        <input
          type="search"
          aria-label="Search your collection"
          placeholder="Do we own this?"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
        <button type="submit">Search</button>
      </form>
      <ErrorNote message={error?.message} />
      {data && data.recent.length === 0 && data.wanted === 0 ? (
        <Empty title="Nothing on the shelves yet">
          <p>Add the first thing by hand. It can be something you own or something you want.</p>
          <Link className="button-link primary" to="/add">
            Add something
          </Link>
        </Empty>
      ) : null}
      {data && data.counts.length > 0 ? (
        <section className="block">
          <h2>By category</h2>
          <div className="actions">
            {data.counts.map((count) => (
              <Link
                key={count.category}
                className="button-link"
                to={`/collection?${new URLSearchParams({ category: count.category })}`}
              >
                {label(count.category)}: {number.format(count.titles)}
              </Link>
            ))}
          </div>
        </section>
      ) : null}
      {data && data.wanted > 0 ? (
        <p>
          <Link to="/wishlists">{number.format(data.wanted)} wanted</Link>
        </p>
      ) : null}
      {data && data.recent.length > 0 ? (
        <section className="block">
          <h2>Recently added</h2>
          <ul className="list">
            {data.recent.map((item) => (
              <li key={item.id}>
                <ListRow
                  item={item}
                  module={moduleFor(item.category)}
                  label={label(item.category)}
                  users={users}
                />
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  );
}
