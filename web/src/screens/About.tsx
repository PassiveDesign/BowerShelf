// What this is, and whose data it shows.
import { useLoad } from "../api/load";
import type { Service } from "../api/types";
import { modules } from "../categories";
import { ErrorNote } from "../parts/ErrorNote";
import { Heading } from "../parts/Heading";
import { showsPictures, VendorBadge } from "../parts/VendorBadge";
import { useSession } from "../session";

const badgeOf = (service: string) =>
  modules.flatMap((module) => module.lookups ?? []).find((lookup) => lookup.key === service)?.badge;

export function About() {
  const { settings, categories } = useSession();
  const types = (service: string) =>
    modules
      .filter((module) => module.lookups?.some((lookup) => lookup.key === service))
      .map((module) => categories.find((one) => one.key === module.key)?.label ?? module.label)
      .join(", ");
  const { data, error } = useLoad<Service[]>("/lookups");
  return (
    <div className="page">
      <Heading>About</Heading>
      <p>BowerShelf {settings.version}, under the MIT licence.</p>
      <p>
        <a href="/third-party.txt" target="_blank" rel="noopener">
          Licences of what it is built from
        </a>
      </p>
      <h2>Where details come from</h2>
      <ErrorNote message={error?.message} />
      <ul className="list">
        {data?.map((service) => (
          <li key={service.key} className="block">
            <h3>{service.label}</h3>
            {types(service.key) ? <p className="muted">For {types(service.key)}</p> : null}
            {service.notice ? <p>{service.notice}</p> : null}
            {service.page ? (
              <p>
                <a href={service.page} target="_blank" rel="noopener">
                  {service.label} web site
                </a>
              </p>
            ) : null}
            <VendorBadge
              badge={badgeOf(service.key)}
              pictures={showsPictures(categories, service.key)}
            />
          </li>
        ))}
      </ul>
    </div>
  );
}
