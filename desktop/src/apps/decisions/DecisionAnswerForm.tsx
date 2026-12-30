import { useState } from "react";
import { Check, X } from "lucide-react";
import { Textarea } from "@/components/ui";
import { PillButton } from "@/components/look";
import { PairingRights } from "@/components/DeviceRights";
import type { Decision, DecisionOption } from "./types";

function OptionRow({
  option,
  selected,
  onClick,
  disabled,
}: {
  option: DecisionOption;
  selected: boolean;
  onClick: () => void;
  disabled: boolean;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      aria-pressed={selected}
      className={[
        "flex min-h-11 w-full flex-col gap-1 rounded-xl border px-3.5 py-3 text-left transition-colors",
        "disabled:cursor-not-allowed disabled:opacity-60",
        selected ? "border-accent bg-accent/10 ring-1 ring-accent" : "border-shell-border bg-shell-surface hover:border-shell-border-strong",
      ].join(" ")}
    >
      <span className="flex items-center gap-2 text-sm font-medium text-shell-text">
        {selected && <Check size={14} className="shrink-0 text-accent" aria-hidden="true" />}
        <span className="min-w-0 flex-1">{option.label}</span>
        {option.recommended && <span className="shrink-0 rounded-full bg-accent/15 px-2 py-0.5 text-[11px] font-semibold text-accent">Recommended</span>}
      </span>
      {option.rationale && <span className="text-xs text-shell-text/70">{option.rationale}</span>}
    </button>
  );
}

export function DecisionAnswerForm({
  decision,
  submitting,
  onSubmit,
}: {
  decision: Decision;
  submitting: boolean;
  onSubmit: (value: string | string[], otherValue?: string, note?: string, deviceRights?: string[]) => void;
}) {
  const [multi, setMulti] = useState<string[]>([]);
  const [singleSelected, setSingleSelected] = useState<string | null>(null);
  const [otherSelected, setOtherSelected] = useState(false);
  const [text, setText] = useState("");
  const [otherText, setOtherText] = useState("");
  const [note, setNote] = useState("");
  const [deviceRights, setDeviceRights] = useState<string[]>([]);
  const isPairing = decision.metadata?.kind === "device_pairing";

  function toggleMulti(value: string) {
    if (value === "__other__") { setOtherSelected((p) => !p); return; }
    setMulti((p) => (p.includes(value) ? p.filter((v) => v !== value) : [...p, value]));
  }

  if (decision.type === "single_select") {
    const otherTextTrimmed = otherText.trim();
    const canSubmit =
      singleSelected !== null && !(singleSelected === "__other__" && otherTextTrimmed.length === 0);
    return (
      <div className="flex flex-col gap-2">
        {isPairing && <PairingRights chosen={deviceRights} onChange={setDeviceRights} disabled={submitting} />}
        {decision.options.map((opt) => (
          <OptionRow key={opt.value} option={opt} selected={singleSelected === opt.value} disabled={submitting} onClick={() => setSingleSelected(opt.value)} />
        ))}
        <OptionRow option={{ label: "Other", value: "__other__" }} selected={singleSelected === "__other__"} disabled={submitting} onClick={() => setSingleSelected("__other__")} />
        {singleSelected === "__other__" && <Textarea value={otherText} onChange={(e) => setOtherText(e.target.value)} placeholder="Type your answer..." rows={2} maxLength={20000} aria-label="Other answer" className="resize-none bg-shell-surface border-shell-border text-shell-text placeholder:text-shell-text-tertiary" />}
        <input type="text" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Note with your answer (optional)" maxLength={500} aria-label="Answer note (optional)" className="min-h-11 rounded-md border border-shell-border bg-shell-surface px-3 py-2 text-sm text-shell-text placeholder:text-shell-text-tertiary" />
        {singleSelected && (
          <div className="flex justify-end">
            <PillButton
              variant="primary"
              disabled={submitting || !canSubmit}
              onClick={() =>
                onSubmit(
                  singleSelected === "__other__" ? "" : singleSelected,
                  singleSelected === "__other__" ? otherTextTrimmed : undefined,
                  note.trim() || undefined,
                  isPairing && singleSelected === "approve" ? deviceRights : undefined,
                )
              }
            >
              {submitting ? "Saving..." : "Submit"}
            </PillButton>
          </div>
        )}
      </div>
    );
  }

  if (decision.type === "multi_select") {
    const otherTextTrimmed = otherText.trim();
    const otherMissing = otherSelected && otherTextTrimmed.length === 0;
    const canSubmit = (multi.length > 0 || otherSelected) && !otherMissing;
    return (
      <div className="flex flex-col gap-2">
        {decision.options.map((opt) => (
          <OptionRow key={opt.value} option={opt} selected={multi.includes(opt.value)} disabled={submitting} onClick={() => toggleMulti(opt.value)} />
        ))}
        <OptionRow option={{ label: "Other", value: "__other__" }} selected={otherSelected} disabled={submitting} onClick={() => toggleMulti("__other__")} />
        {otherSelected && <Textarea value={otherText} onChange={(e) => setOtherText(e.target.value)} placeholder="Type your other answer..." rows={2} maxLength={20000} aria-label="Other answer" className="resize-none bg-shell-surface border-shell-border text-shell-text placeholder:text-shell-text-tertiary" />}
        <input type="text" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Note with your answer (optional)" maxLength={500} aria-label="Answer note (optional)" className="min-h-11 rounded-md border border-shell-border bg-shell-surface px-3 py-2 text-sm text-shell-text placeholder:text-shell-text-tertiary" />
        <div className="flex justify-end">
          <PillButton
            variant="primary"
            disabled={submitting || !canSubmit}
            onClick={() => onSubmit(multi, otherSelected ? otherTextTrimmed : undefined, note.trim() || undefined)}
          >
            {submitting ? "Saving..." : "Submit"}
          </PillButton>
        </div>
      </div>
    );
  }

  if (decision.type === "approve_deny") {
    return (
      <div className="flex flex-col gap-2">
        {isPairing && <PairingRights chosen={deviceRights} onChange={setDeviceRights} disabled={submitting} />}
        <div className="flex flex-col gap-2 sm:flex-row">
          <PillButton variant="primary" disabled={submitting} onClick={() => onSubmit("approve", undefined, undefined, isPairing ? deviceRights : undefined)} icon={Check} className="min-h-11 justify-center sm:flex-1">Approve</PillButton>
          <PillButton disabled={submitting} onClick={() => onSubmit("deny")} icon={X} className="min-h-11 justify-center sm:flex-1">Deny</PillButton>
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-2">
      <Textarea value={text} onChange={(e) => setText(e.target.value)} placeholder="Type your answer..." rows={4} maxLength={20000} aria-label="Answer" className="resize-none bg-shell-surface border-shell-border text-shell-text placeholder:text-shell-text-tertiary" />
      <div className="flex justify-end">
        <PillButton variant="primary" disabled={submitting || text.trim().length === 0} onClick={() => onSubmit(text.trim())}>
          {submitting ? "Saving..." : "Submit"}
        </PillButton>
      </div>
    </div>
  );
}
