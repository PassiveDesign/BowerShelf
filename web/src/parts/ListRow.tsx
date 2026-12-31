// One title in a list: cover, name, what it is, whose it is.
import type { CategoryModule } from "../categories/contract";
import type { ListItem, User } from "../api/types";
import { formatMoney } from "../forms/money";
import { starShort, starWords } from "../lib/stars";
import { Link } from "../router";
import { personName } from "../people";
import { Cover } from "./Cover";
import { StarShape } from "./StarShape";
import { statusLabel } from "./StatusChoice";

export function ListRow({
  item,
  module,
  label,
  users,
  me,
  showPrice = false,
}: {
  item: ListItem;
  module: CategoryModule | undefined;
  label: string;
  users: User[];
  me?: string; // whose rating and status are shown
  showPrice?: boolean;
}) {
  const { summary } = item;
  // Mine only: the hidden words say so, where a list has no room to.
  const rating = summary.ratings.find((one) => one.user_id === me)?.half_stars;
  const status = summary.statuses.find((one) => one.user_id === me)?.status;
  const word = status ? statusLabel(module?.statuses ?? [], status) : "";
  const second = module ? module.summary(item) : [label, item.year].filter(Boolean).join(" · ");
  const third = [
    item.waiting ? "Waiting to upload" : "",
    summary.owners.map((id) => personName(users, id)).join(", "),
    summary.quantity > 1 ? `×${summary.quantity}` : "",
    summary.wanted_by.length
      ? `Wanted by ${summary.wanted_by.map((id) => personName(users, id)).join(", ")}`
      : "",
  ]
    .filter(Boolean)
    .join(" · ");
  return (
    <Link to={`/title/${item.id}`} className="row-link">
      <Cover cover={summary.cover} name={item.name} creators={module?.creators(item.details)} />
      <span className="row-text">
        <b>{item.name}</b>
        <small>{second}</small>
        <small>
          {rating ? (
            <>
              <span aria-hidden="true">
                <StarShape filled /> {starShort(rating)}
              </span>
              <span className="visually-hidden">My rating {starWords(rating)}</span>
              {word || third ? " · " : ""}
            </>
          ) : null}
          {word ? (
            <>
              <span className="visually-hidden">My status </span>
              {word}
              {third ? " · " : ""}
            </>
          ) : null}
          {third}
        </small>
      </span>
      {showPrice && summary.lowest_price ? (
        <span className="row-end">
          {formatMoney(summary.lowest_price.cents, summary.lowest_price.currency)}
        </span>
      ) : null}
    </Link>
  );
}
