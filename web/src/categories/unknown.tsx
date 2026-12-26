// A category this app has no module for. Everything is shown and nothing of it is sent.
import type { CategoryModule, Details } from "./contract";

export function unknownModule(key: string, label: string = key): CategoryModule {
  return {
    key,
    label,
    one: "item",
    nameLabel: "Name",
    stacks: false,
    barcodes: true,
    titleFields: [],
    copyFields: [],
    creators: () => "",
    summary: (title) => [label, title.year].filter(Boolean).join(" · "),
    condition: () => "",
    copyDefaults: {},
    filters: [],
    sorts: [],
  };
}

export function rawText(value: unknown): string {
  if (Array.isArray(value)) return value.map(rawText).join(", ");
  if (typeof value === "object" && value !== null) return JSON.stringify(value);
  return String(value);
}

/** Details under the names they are stored with. */
export function RawDetails({ details }: { details: Details }) {
  const entries = Object.entries(details);
  if (entries.length === 0) return null;
  return (
    <dl className="facts-list">
      {entries.map(([key, value]) => (
        <div key={key} className="fact-pair">
          <dt>{key}</dt>
          <dd>{rawText(value)}</dd>
        </div>
      ))}
    </dl>
  );
}
