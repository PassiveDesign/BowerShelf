import type { FieldError } from "../api/client";
import type { WishDraft } from "./drafts";
import { errorFor } from "./errors";
import { Field } from "./Field";
import { PRIORITIES } from "./labels";

export const WISH_FIELDS = ["priority", "target_price_cents", "currency", "link", "notes"];

export function WishFields({
  draft,
  onChange,
  errors,
}: {
  draft: WishDraft;
  onChange: (draft: WishDraft) => void;
  errors: readonly FieldError[];
}) {
  const input = (
    name: "price" | "currency" | "link",
    label: string,
    field: string,
    type = "text",
  ) => (
    <Field label={label} error={errorFor(errors, field)}>
      {(props) => (
        <input
          {...props}
          type={type}
          inputMode={name === "price" ? "decimal" : undefined}
          value={draft[name]}
          onChange={(event) => onChange({ ...draft, [name]: event.target.value })}
        />
      )}
    </Field>
  );

  return (
    <>
      <Field label="Priority" error={errorFor(errors, "priority")}>
        {(props) => (
          <select
            {...props}
            value={draft.priority}
            onChange={(event) => onChange({ ...draft, priority: event.target.value })}
          >
            {["1", "2", "3"].map((value) => (
              <option key={value} value={value}>
                {PRIORITIES[value]}
              </option>
            ))}
          </select>
        )}
      </Field>
      <div className="pair">
        {input("price", "Target price", "target_price_cents")}
        {input("currency", "Currency", "currency")}
      </div>
      {input("link", "Link", "link", "url")}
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
