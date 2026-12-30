import { useId, type ReactNode } from "react";
import { QUIET_TEXT } from "../agents/look";

export function FormRow({ label, help, children }: { label: string; help?: string; children: (id: string) => ReactNode }) {
  const id = useId();
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <label htmlFor={id} className="text-[13px] font-semibold text-shell-text/70">{label}</label>
      {children(id)}
      {help && <p className={`m-0 text-[13px] ${QUIET_TEXT}`}>{help}</p>}
    </div>
  );
}
