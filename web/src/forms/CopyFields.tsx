import type { FieldError } from "../api/client";
import type { CategoryModule } from "../categories/contract";
import { useSession } from "../session";
import type { CopyDraft } from "./drafts";
import { errorFor } from "./errors";
import { Field } from "./Field";
import { SpecField } from "./Fields";

export const copyFieldNames = (module: CategoryModule): string[] => [
  "owner",
  "quantity",
  "location_id",
  "price_cents",
  "currency",
  "purchase_date",
  "bought_from",
  "notes",
  ...module.copyFields.map((spec) => spec.key),
];

export function CopyFields({
  module,
  draft,
  onChange,
  errors,
  showQuantity = module.stacks,
}: {
  module: CategoryModule;
  draft: CopyDraft;
  onChange: (draft: CopyDraft) => void;
  errors: readonly FieldError[];
  showQuantity?: boolean;
}) {
  const { users, locations } = useSession();
  const hidden = new Set(module.hides?.(draft.details) ?? []);

  const input = (
    name: "quantity" | "price" | "currency" | "purchase_date" | "bought_from",
    label: string,
    field: string,
    type = "text",
    inputMode?: "numeric" | "decimal",
  ) => (
    <Field label={label} error={errorFor(errors, field)}>
      {(props) => (
        <input
          {...props}
          type={type}
          inputMode={inputMode}
          value={draft[name]}
          onChange={(event) => onChange({ ...draft, [name]: event.target.value })}
        />
      )}
    </Field>
  );

  return (
    <>
      <Field label="Owner" error={errorFor(errors, "owner")}>
        {(props) => (
          <select
            {...props}
            value={draft.owner}
            onChange={(event) => onChange({ ...draft, owner: event.target.value })}
          >
            <option value="shared">Shared</option>
            {users.map((user) => (
              <option key={user.id} value={user.id}>
                {user.display_name}
              </option>
            ))}
          </select>
        )}
      </Field>
      {showQuantity ? input("quantity", "Quantity", "quantity", "text", "numeric") : null}
      {module.copyFields.filter((spec) => !hidden.has(spec.key)).map((spec) => (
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
      {hidden.has("location_id") ? null : (
      <Field label="Location" error={errorFor(errors, "location_id")}>
        {(props) => (
          <select
            {...props}
            value={draft.location_id}
            onChange={(event) => onChange({ ...draft, location_id: event.target.value })}
          >
            <option value="">No location</option>
            {locations.map((location) => (
              <option key={location.id} value={location.id}>
                {location.name}
              </option>
            ))}
          </select>
        )}
      </Field>
      )}
      <div className="pair">
        {input("price", "Price paid", "price_cents", "text", "decimal")}
        {input("currency", "Currency", "currency")}
      </div>
      {input("purchase_date", "Purchase date", "purchase_date", "date")}
      {input("bought_from", "Where bought", "bought_from")}
      <Field label="Notes" error={errorFor(errors, "notes")}>
        {(props) => (
          <textarea
            {...props}
            rows={3}
            value={draft.notes}
            onChange={(event) => onChange({ ...draft, notes: event.target.value })}
          />
        )}
      </Field>
    </>
  );
}
