// What is known about a title, by its category's fields or by the raw names.
import { optionLabel, type CategoryModule, type FieldSpec } from "../categories/contract";
import { joined, rows, texts } from "../categories/contract";
import { RawDetails } from "../categories/unknown";
import type { TitleRecord } from "../api/types";

export function valueText(spec: FieldSpec, value: unknown): string {
  if (spec.kind === "choice") return optionLabel(spec.options, value);
  if (spec.kind === "choices") {
    return texts(value)
      .map((item) => optionLabel(spec.options, item))
      .join(", ");
  }
  if (spec.kind === "list") return texts(value).join(", ");
  if (spec.kind === "rows") {
    return rows(value)
      .map((row) => joined(...(spec.columns ?? []).map((column) => row[column.key])))
      .join("\n");
  }
  return String(value ?? "");
}

export function TitleFacts({
  title,
  module,
  label,
}: {
  title: TitleRecord;
  module: CategoryModule | undefined;
  label: string;
}) {
  const Detail = module?.Detail;
  const shown = (module?.titleFields ?? []).filter(
    (spec) => title.details[spec.key] !== undefined && !(Detail && spec.kind === "rows"),
  );
  const known = new Set(module?.titleFields.map((spec) => spec.key));
  const others = Object.fromEntries(
    Object.entries(title.details).filter(([key]) => !known.has(key)),
  );
  return (
    <>
      <dl className="facts-list">
        <dt>Category</dt>
        <dd>{label}</dd>
        {title.year === null ? null : (
          <>
            <dt>Year</dt>
            <dd>{title.year}</dd>
          </>
        )}
        {title.barcodes.length === 0 ? null : (
          <>
            <dt>Barcodes</dt>
            <dd>{title.barcodes.join(", ")}</dd>
          </>
        )}
        {shown.map((spec) => (
          <div key={spec.key} className="fact-pair">
            <dt>{spec.label}</dt>
            <dd>{valueText(spec, title.details[spec.key])}</dd>
          </div>
        ))}
      </dl>
      {Detail ? <Detail title={title} /> : null}
      {module && Object.keys(others).length > 0 ? <h3>Other details</h3> : null}
      <RawDetails details={others} />
    </>
  );
}
