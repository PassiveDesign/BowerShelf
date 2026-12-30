// A vendor's logo, linked to the vendor, where its terms ask for one. Where its pictures may not
// be loaded, the same words are the link.
import type { CategoryInfo } from "../api/types";
import type { Badge } from "../categories/contract";

/** Whether the server lets this service's pictures be shown. An older kept account does not say. */
export const showsPictures = (categories: readonly CategoryInfo[], lookup: string | undefined) =>
  categories.some((one) =>
    one.lookups?.some((item) => item.key === lookup && item.pictures === true),
  );

export function VendorBadge({ badge, pictures = false }: { badge?: Badge; pictures?: boolean }) {
  if (!badge) return null;
  return (
    <a className="badge-link" href={badge.link} target="_blank" rel="noopener">
      {pictures ? <img className="vendor-badge" src={badge.src} alt={badge.alt} /> : badge.alt}
    </a>
  );
}
