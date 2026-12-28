import { useId, type FormEvent, type ReactNode } from "react";

import { useModal } from "./useModal";

/** The panel for editing one thing: a form with Save and Cancel. */
export function Sheet({
  title,
  onClose,
  onSubmit,
  submitLabel = "Save",
  busy = false,
  children,
}: {
  title: string;
  onClose: () => void;
  onSubmit: () => void;
  submitLabel?: string;
  busy?: boolean;
  children: ReactNode;
}) {
  const ref = useModal();
  const heading = useId();
  return (
    <dialog
      ref={ref}
      className="sheet"
      aria-labelledby={heading}
      onCancel={(event) => {
        event.preventDefault();
        if (event.target === ref.current) onClose();
      }}
    >
      <form
        noValidate
        onSubmit={(event: FormEvent) => {
          event.preventDefault();
          // A dialog inside this one may hold its own form.
          event.stopPropagation();
          onSubmit();
        }}
      >
        <div className="sheet-head">
          <h2 id={heading}>{title}</h2>
        </div>
        <div className="form-body">{children}</div>
        <div className="dialog-actions sheet-actions">
          <button type="button" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="primary" disabled={busy}>
            {submitLabel}
          </button>
        </div>
      </form>
    </dialog>
  );
}
