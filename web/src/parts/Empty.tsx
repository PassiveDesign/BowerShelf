import type { ReactNode } from "react";

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="empty small">
      <h2>{title}</h2>
      {children}
    </div>
  );
}
