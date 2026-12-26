import type { CategoryModule } from "../categories/contract";
import type { FieldError } from "../api/client";
import type { TitleDraft } from "./drafts";
import { errorFor } from "./errors";
import { Field } from "./Field";
import { SpecField } from "./Fields";

/** The names of the fields this form shows, for placing errors. */
export const titleFieldNames = (module: CategoryModule): string[] => [
  "name",
  "year",
  "barcodes",
  ...module.titleFields.map((spec) => spec.key),
];

export function TitleForm({
  module,
  draft,
  onChange,
  errors,
}: {
  module: CategoryModule;
  draft: TitleDraft;
  onChange: (draft: TitleDraft) => void;
  errors: readonly FieldError[];
}) {
  return (
    <>
      <Field label={`${module.nameLabel} (required)`} error={errorFor(errors, "name")}>
        {(props) => (
          <input
            {...props}
            value={draft.name}
            onChange={(event) => onChange({ ...draft, name: event.target.value })}
          />
        )}
      </Field>
      <Field label="Year" error={errorFor(errors, "year")}>
        {(props) => (
          <input
            {...props}
            inputMode="numeric"
            value={draft.year}
            onChange={(event) => onChange({ ...draft, year: event.target.value })}
          />
        )}
      </Field>
      {module.barcodes ? (
        <Field
          label="Barcodes"
          hint="Separate several with spaces"
          error={errorFor(errors, "barcodes")}
        >
          {(props) => (
            <input
              {...props}
              inputMode="numeric"
              value={draft.barcodes}
              onChange={(event) => onChange({ ...draft, barcodes: event.target.value })}
            />
          )}
        </Field>
      ) : null}
      {module.titleFields.map((spec) => (
        <SpecField
          key={spec.key}
          spec={spec}
          value={draft.details[spec.key]}
          error={errorFor(errors, spec.key)}
          onChange={(value) =>
            onChange({ ...draft, details: { ...draft.details, [spec.key]: value } })
          }
        />
      ))}
    </>
  );
}
