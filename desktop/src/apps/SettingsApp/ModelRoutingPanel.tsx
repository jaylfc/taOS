import { useEffect, useRef, useState } from "react";
import { AlertCircle, CheckCircle2 } from "lucide-react";
import { Button, Card, Label } from "@/components/ui";
import { withCsrf } from "@/lib/csrf";
import { ConfirmDialog } from "@/components/ConfirmDialog";

interface Option {
  value: string;
  label: string;
  hint: string;
}

const OPTIONS: Option[] = [
  {
    value: "split",
    label: "Split: phone for quick tasks, home GPU for the rest",
    hint: "Default. The phone answers commands, reads files and checks state; edits, state changes, multi-step tasks and long conversations go to your home GPU, queued when it is offline.",
  },
  {
    value: "home",
    label: "Home GPU for everything",
    hint: "All agent work goes to your home computer when it is reachable, otherwise it is queued; the phone answers only if you ask it to.",
  },
  {
    value: "phone",
    label: "Phone only",
    hint: "All agent work runs on this phone.",
  },
];

// Plain-word evidence for the default (split), measured on the phone (round T-C).
const SPLIT_EVIDENCE =
  "Measured on the phone: run or check commands 9 of 9, read files 9 of 9, look at a list or state " +
  "3 of 3 correct; edit files 0 of 6, update lists or state 1 of 6, multi-step tasks 2 of 6. " +
  "A cold long prompt takes 2 to 3 minutes on the phone, so the heavy work goes to your home GPU.";

export function ModelRoutingPanel() {
  const [routing, setRouting] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [pending, setPending] = useState<string | null>(null);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const res = await fetch("/api/settings/model-routing", { credentials: "include" });
        if (cancelled || !mounted.current) return;
        if (!res.ok) {
          setError(`Could not load model routing (${res.status}).`);
          return;
        }
        const body = await res.json().catch(() => null);
        if (cancelled || !mounted.current) return;
        if (body && typeof body.routing === "string") setRouting(body.routing);
        else setError("Could not read model routing.");
      } catch {
        if (!cancelled && mounted.current) setError("Could not reach taOS.");
      }
    })();
    return () => { cancelled = true; };
  }, []);

  const save = async (next: string) => {
    setBusy(true);
    setError(null);
    try {
      const res = await fetch("/api/settings/model-routing", withCsrf({
        method: "PUT",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ routing: next }),
      }));
      const body = await res.json().catch(() => null);
      if (!mounted.current) return;
      if (!res.ok) {
        setError(body?.error || body?.detail || `Failed to save (${res.status}).`);
        return;
      }
      setRouting(next);
      setPending(null);
      setConfirmOpen(false);
    } catch {
      if (mounted.current) setError("Could not reach taOS.");
    } finally {
      if (mounted.current) setBusy(false);
    }
  };

  const select = (value: string) => {
    if (value === routing) return;
    setPending(value);
    setConfirmOpen(true);
  };

  return (
    <section aria-label="Model routing settings">
      <h2 className="text-lg font-semibold mb-2">Model routing</h2>
      <p className="text-sm text-shell-text-tertiary mb-5">
        Choose where the agent's work runs: on this phone, on your home GPU,
        or the measured split. This is your choice; an agent can ask to change
        it, and you will be asked to confirm first.
      </p>
      {error && (
        <p role="alert" className="mb-3 text-xs text-amber-400 flex items-center gap-1.5">
          <AlertCircle size={12} /> {error}
        </p>
      )}
      <div className="space-y-3">
        {OPTIONS.map((opt) => {
          const selected = routing === opt.value;
          const isDefault = opt.value === "split";
          return (
            <Card
              key={opt.value}
              className={`p-4 flex flex-col gap-3 border ${selected ? "border-sky-500/60 bg-sky-500/10" : "border-white/10"}`}
            >
              <div className="flex items-center justify-between gap-3">
                <div className="flex-1 min-w-0">
                  <Label htmlFor={`routing-${opt.value}`} className="text-sm font-medium text-shell-text">
                    {opt.label}
                  </Label>
                  <p className="text-xs text-shell-text-secondary mt-0.5">{opt.hint}</p>
                  {isDefault && selected && (
                    <p className="text-xs text-shell-text-tertiary mt-2">
                      {SPLIT_EVIDENCE}
                    </p>
                  )}
                </div>
                <Button
                  id={`routing-${opt.value}`}
                  variant={selected ? "secondary" : "outline"}
                  size="sm"
                  onClick={() => select(opt.value)}
                  disabled={busy}
                  aria-pressed={selected}
                  aria-label={`Use ${opt.label}`}
                >
                  {selected ? <CheckCircle2 size={14} /> : null}
                  {selected ? "Selected" : "Choose"}
                </Button>
              </div>
            </Card>
          );
        })}
      </div>
      {routing !== null && (
        <p className={`mt-4 text-xs ${routing === "split" ? "text-shell-text-secondary" : "text-shell-text-tertiary"}`}>
          Agent work currently routes {routing === "split" ? "by the measured split" : routing === "home" ? "to your home GPU" : "on this phone"}.
        </p>
      )}
      <ConfirmDialog
        open={confirmOpen}
        title="Change where agent work runs?"
        message={
          pending != null
            ? `Switch to "${pending
                .split("-")
                .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
                .join(" ")}". An agent can request this, but it only takes effect with your confirmation.`
            : "Confirm the change."
        }
        confirmLabel={pending != null ? "Yes, switch" : "Confirm"}
        cancelLabel="Cancel"
        onConfirm={() => {
          if (pending) void save(pending);
        }}
        onCancel={() => {
          setConfirmOpen(false);
          setPending(null);
        }}
      />
    </section>
  );
}
