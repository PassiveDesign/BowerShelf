// A vendor's logo, linked to the vendor, where its terms ask for one.
import type { Badge } from "../categories/contract";

export function VendorBadge({ badge }: { badge?: Badge }) {
  if (!badge) return null;
  return (
    <a className="badge-link" href={badge.link} target="_blank" rel="noopener">
      <img className="vendor-badge" src={badge.src} alt={badge.alt} />
    </a>
  );
}
