import type { FieldError } from "../api/client";

/** Whether a problem the server reported is about this field. */
export function about(error: FieldError, field: string): boolean {
  return error.field.split(".").includes(field);
}

export function errorFor(errors: readonly FieldError[], field: string): string | undefined {
  return errors.find((error) => about(error, field))?.message;
}

/** Problems that no field on the form will show. */
export function unplaced(errors: readonly FieldError[], fields: readonly string[]): string {
  return errors
    .filter((error) => !fields.some((field) => about(error, field)))
    .map((error) => (error.field ? `${error.field}: ${error.message}` : error.message))
    .join(". ");
}
