"use client";

import { X } from "lucide-react";
import { useEffect, useId, useRef, type ReactNode } from "react";

export function Dialog({ open, title, close, children, drawer = false }: {
  open: boolean; title: string; close: () => void; children: ReactNode; drawer?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const heading = useId();
  useEffect(() => {
    const dialog = ref.current;
    if (open && dialog && !dialog.open) dialog.showModal();
    if (!open && dialog?.open) dialog.close();
  }, [open]);
  return <dialog ref={ref} className={drawer ? "dialog drawer" : "dialog"}
    aria-labelledby={heading} onClose={close}
    onClick={(event) => { if (event.currentTarget === event.target) close(); }}>
    <div className="dialog-inner">
      <div className="dialog-header"><h2 id={heading}>{title}</h2>
        <button className="icon-button" type="button" aria-label="Close dialog" onClick={close}><X size={19} /></button>
      </div>
      {open && children}
    </div>
  </dialog>;
}

export function Heading({ title, description, actions }: {
  title: string; description: string; actions?: ReactNode;
}) {
  return <header className="page-heading">
    <div><h1>{title}</h1><p>{description}</p></div>
    {actions && <div className="actions">{actions}</div>}
  </header>;
}

export function Panel({ title, description, action, children, className = "" }: {
  title: string; description?: string; action?: ReactNode; children: ReactNode; className?: string;
}) {
  return <section className={`panel ${className}`}>
    <div className="panel-heading"><div><h2>{title}</h2>{description && <p>{description}</p>}</div>{action}</div>
    {children}
  </section>;
}

const humanLabels: Record<string, string> = {
  review_required: "Review required", missing_policy_evidence: "Missing policy evidence",
  conflicting_evidence: "Conflicting evidence", potential_gap: "Potential gap",
  more_restrictive: "More restrictive", not_applicable: "Not applicable",
  undefined: "Undefined", incompatible_inputs: "Incompatible inputs",
  not_meaningful: "Not meaningful", unavailable: "Unavailable",
  threshold_triggered: "Threshold triggered", threshold_not_triggered: "Within threshold",
};

export function label(value: string): string {
  return humanLabels[value] ?? (value.charAt(0).toUpperCase() + value.slice(1).replaceAll("_", " "));
}

export function Badge({ status, children }: { status: string; children?: ReactNode }) {
  const tone = ["eligible", "calculated", "aligned", "completed", "approved", "succeeded", "threshold_not_triggered"].includes(status) ? "positive"
    : ["review_required", "potential_gap", "partial", "threshold_triggered", "paused", "pending"].includes(status) ? "attention"
    : ["failed", "withheld", "conflicting_evidence", "rejected"].includes(status) ? "muted-red" : "neutral";
  return <span className={`badge ${tone}`}>{children ?? label(status)}</span>;
}

export function Empty({ title, description, action }: { title: string; description: string; action?: ReactNode }) {
  return <div className="empty"><h3>{title}</h3><p>{description}</p>{action}</div>;
}
