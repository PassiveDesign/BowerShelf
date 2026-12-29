import { moduleFor } from "../categories";
import { Heading } from "../parts/Heading";
import { usePlace } from "../place";
import { Link } from "../router";

/** What the phone's bottom tabs have no room for. */
export function More() {
  const { type, to } = usePlace();
  // Outside a type, Scan is in the menu already.
  const scans = type !== null && !!moduleFor(type)?.barcodes;
  return (
    <div className="page">
      <Heading>More</Heading>
      <ul className="list">
        {[
          ...(scans ? [["/scan", "Scan", "Do we own this?"]] : []),
          ["/needs", "Needs details", "Saved barcodes and possible duplicates"],
          ["/locations", "Locations", "Where things are kept"],
          ["/bin", "Bin", "Deleted in the last 30 days"],
          ["/settings", "Settings", "Theme, people and sign out"],
          ["/about", "About", "The version, and where details come from"],
        ].map(([path, title, note]) => (
          <li key={path}>
            <Link to={to(path!)} className="row-link">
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
