import { Heading } from "../parts/Heading";
import { Link } from "../router";

/** What the phone's bottom tabs have no room for. */
export function More() {
  return (
    <div className="page">
      <Heading>More</Heading>
      <ul className="list">
        {[
          ["/scan", "Scan", "Do we own this?"],
          ["/needs", "Needs details", "Saved barcodes and possible duplicates"],
          ["/import", "Import", "Bring in a collection from a file or a web site"],
          ["/locations", "Locations", "Where things are kept"],
          ["/bin", "Bin", "Deleted in the last 30 days"],
          ["/settings", "Settings", "Theme, people and sign out"],
          ["/about", "About", "The version, and where details come from"],
        ].map(([to, title, note]) => (
          <li key={to}>
            <Link to={to!} className="row-link">
              <span className="row-text">
                <b>{title}</b>
                <small>{note}</small>
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
