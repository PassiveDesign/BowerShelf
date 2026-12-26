// Draw any field a category describes.
import type { FieldSpec } from "../categories/contract";
import { Field } from "./Field";
import type { Input, Row } from "./model";

export function SpecField({
  spec,
  value,
  onChange,
  error,
}: {
  spec: FieldSpec;
  value: Input | undefined;
  onChange: (value: Input) => void;
  error?: string;
}) {
  const label = spec.required ? `${spec.label} (required)` : spec.label;

  if (spec.kind === "choices") {
    const chosen = (value ?? []) as string[];
    return (
      <fieldset className="field">
        <legend>{label}</legend>
        <div className="ticks">
          {spec.options?.map((option) => (
            <label key={option.value}>
              <input
                type="checkbox"
                checked={chosen.includes(option.value)}
                onChange={(event) =>
                  onChange(
                    event.target.checked
                      ? [...chosen, option.value]
                      : chosen.filter((item) => item !== option.value),
                  )
                }
              />
              {option.label}
            </label>
          ))}
        </div>
        {error ? <small className="field-error">{error}</small> : null}
      </fieldset>
    );
  }

  if (spec.kind === "rows") {
    const list = (value ?? []) as Row[];
    const columns = spec.columns ?? [];
    return (
      <fieldset className="field rows">
        <legend>{label}</legend>
        {list.map((row, index) => (
          <div className="row" key={index}>
            {columns.map((column) => (
              <input
                key={column.key}
                aria-label={`${column.label} ${index + 1}`}
                placeholder={column.label}
                value={row[column.key] ?? ""}
                onChange={(event) =>
                  onChange(
                    list.map((item, at) =>
                      at === index ? { ...item, [column.key]: event.target.value } : item,
                    ),
                  )
                }
              />
            ))}
            <button
              type="button"
              aria-label={`Remove ${spec.label} row ${index + 1}`}
              onClick={() => onChange(list.filter((_, at) => at !== index))}
            >
              ✕
            </button>
          </div>
        ))}
        <div>
          <button
            type="button"
            onClick={() =>
              onChange([...list, Object.fromEntries(columns.map((column) => [column.key, ""]))])
            }
          >
            Add a row
          </button>
        </div>
        {error ? <small className="field-error">{error}</small> : null}
      </fieldset>
    );
  }

  const typed = (value ?? "") as string;
  return (
    <Field label={label} hint={spec.hint} error={error}>
      {(props) => {
        if (spec.kind === "choice") {
          return (
            <select {...props} value={typed} onChange={(event) => onChange(event.target.value)}>
              <option value="">Not set</option>
              {spec.options?.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          );
        }
        if (spec.kind === "list") {
          return (
            <textarea
              {...props}
              rows={2}
              value={typed}
              onChange={(event) => onChange(event.target.value)}
            />
          );
        }
        return (
          <input
            {...props}
            inputMode={spec.kind === "int" ? "numeric" : undefined}
            value={typed}
            onChange={(event) => onChange(event.target.value)}
          />
        );
      }}
    </Field>
  );
}
