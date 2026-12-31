import { useId, type FormEvent, type ReactNode } from "react";

import { useModal } from "./useModal";

/** The panel for editing one thing: a form with Save and Cancel. */
export function Sheet({
  title,
  onClose,
  onSubmit,
  submitLabel = "Save",
  busy = false,
  above,
  children,
}: {
  title: string;
  onClose: () => void;
  onSubmit: () => void;
  submitLabel?: string;
  busy?: boolean;
  /** Shown over the form, for what has a form of its own. */
  above?: ReactNode;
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
      {above ? <div className="form-body">{above}</div> : null}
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
