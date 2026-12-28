import { useEffect, useRef } from "react";
import { CheckCircle2, CircleSlash, MonitorSmartphone, ScanLine, TriangleAlert, X } from "lucide-react";
import { PairingRights } from "@/components/DeviceRights";
import { Button } from "@/components/ui/button";
import { useFocusTrap } from "@/hooks/use-focus-trap";
import type { PairRequest } from "@/lib/device-pairing";
import { PairingQr } from "./PairingQr";

export type PairOutcome = "added" | "refused" | "closed" | "ended";

const OUTCOMES = {
  added: { Icon: CheckCircle2, title: "Device added", text: "It can now connect to this computer." },
  refused: {
    Icon: CircleSlash,
    title: "Request refused",
    text: "Nothing was added. taOS shows no new request from this device for 10 minutes.",
  },
  closed: {
    Icon: CircleSlash,
    title: "Pairing closed",
    text: "Nothing was added. The device can try again in a minute, three times in ten minutes at most.",
  },
  ended: {
    Icon: TriangleAlert,
    title: "This request has ended",
    text: "Start pairing again on the device.",
  },
  locked: {
    Icon: TriangleAlert,
    title: "Pairing stopped",
    text: "Too many wrong tries. Start again on the device.",
  },
} as const;

const PLATFORMS: Record<string, string> = { embedded: "Small device" };

interface Props {
  request: PairRequest;
  outcome: PairOutcome | null;
  busy: boolean;
  error: string | null;
  rights: string[];
  onRights: (rights: string[]) => void;
  onApprove: () => void;
  onDeny: () => void;
  onClose: () => void;
  onDone: () => void;
}

export function DevicePairingDialog({
  request, outcome, busy, error, rights, onRights, onApprove, onDeny, onClose, onDone,
}: Props) {
  const panel = useRef<HTMLDivElement>(null);
  const scanned = request.state === "scanned";
  const byPin = request.pair_method === "pin";
  const locked = request.state === "locked";
  useFocusTrap(panel, true);

  // The dialog appears by itself, maybe while the person is typing: focus the
  // panel, not a button, so a stray Enter or Space answers nothing.
  useEffect(() => {
    panel.current?.focus();
  }, [request.id, outcome, locked]);

  // Closing is refusing, but a slip: the silence after it is short.
  const close = outcome || locked ? onDone : onClose;

  const shown = outcome ?? (locked ? "locked" : null);
  const status = shown
    ? OUTCOMES[shown].title
    : scanned
      ? `${byPin ? "PIN entered" : "Code scanned"}. You can approve now.`
      : byPin
        ? "Waiting for the PIN to be typed on the device."
        : "Waiting for the device to scan the code.";

  return (
    <div className="fixed inset-0 z-[10003] flex items-end justify-center bg-black/55 sm:items-center sm:p-4">
      <div
        ref={panel}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-labelledby="pairing-title"
        aria-describedby="pairing-description"
        data-testid="pairing-dialog"
        data-state={outcome ?? request.state}
        onKeyDown={(e) => {
          if (e.key === "Escape" && !busy) close();
        }}
        className="relative flex max-h-[100dvh] w-full flex-col overflow-y-auto rounded-t-2xl border border-shell-border-strong bg-shell-bg-deep p-6 text-shell-text shadow-2xl outline-none sm:max-w-sm sm:rounded-2xl"
      >
        <span role="status" className="sr-only">{status}</span>
        {shown ? (
          <Outcome outcome={shown} onDone={onDone} />
        ) : (
          <>
            <button
              type="button"
              aria-label="Close"
              disabled={busy}
              onClick={onClose}
              className="absolute right-4 top-4 flex h-11 w-11 items-center justify-center rounded-full text-shell-text-secondary hover:bg-shell-surface-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40 disabled:opacity-50"
            >
              <X size={18} aria-hidden />
            </button>
            <h2 id="pairing-title" className="text-center text-[22px] font-semibold leading-tight">
              Add this device?
            </h2>
            <p id="pairing-description" className="mt-1.5 text-center text-sm text-shell-text-secondary">
              It calls itself{" "}
              <strong className="break-words font-semibold text-shell-text">
                “{request.display_name}”
              </strong>
            </p>

            <div className="mt-5 flex min-h-60 flex-col items-center justify-center gap-3 text-center">
              {scanned ? (
                <>
                  <CheckCircle2 size={56} strokeWidth={1.5} className="text-emerald-500" aria-hidden />
                  <p className="break-words text-[15px] font-semibold">
                    {byPin ? `PIN entered. Allow ${request.display_name}?` : "Code scanned"}
                  </p>
                  <p className="text-[13px] text-shell-text-secondary">
                    Approve only if this is your device.
                  </p>
                  {!!request.ask_rights?.length && (
                    <div className="w-full text-left">
                      <PairingRights chosen={rights} onChange={onRights} disabled={busy} />
                    </div>
                  )}
                </>
              ) : request.qr_text ? (
                <>
                  <PairingQr text={request.qr_text} />
                  <p className="flex items-center gap-1.5 text-[13px] text-shell-text-secondary">
                    <ScanLine size={15} aria-hidden /> Scan this code with the device
                  </p>
                </>
              ) : request.pin ? (
                <>
                  <p
                    data-testid="pairing-pin"
                    className="flex gap-4 font-mono text-5xl font-semibold tracking-[0.12em] tabular-nums"
                  >
                    <span>{request.pin.slice(0, 3)}</span>
                    <span>{request.pin.slice(3)}</span>
                  </p>
                  <p className="mt-2 max-w-[28ch] break-words text-[13px] text-shell-text-secondary">
                    Type this PIN on {request.display_name}
                  </p>
                </>
              ) : (
                <>
                  <MonitorSmartphone size={44} strokeWidth={1.5} className="text-shell-text-secondary" aria-hidden />
                  {request.secure_port ? (
                    <>
                      <p className="max-w-[30ch] text-sm" data-testid="pairing-unavailable">
                        This page is not secure, so the {byPin ? "PIN" : "code"} is hidden.
                      </p>
                      <Button
                        size="lg"
                        className="text-[color:var(--color-on-accent)]"
                        onClick={() => openSecurePage(request.secure_port!)}>
                        Open the secure page
                      </Button>
                      <p className="max-w-[34ch] text-xs text-shell-text-secondary">
                        Your browser will ask about the certificate the first time.
                      </p>
                    </>
                  ) : (
                    <p className="max-w-[28ch] text-sm" data-testid="pairing-unavailable">
                      {request.qr_unavailable_reason}
                    </p>
                  )}
                </>
              )}
            </div>

            <dl className="mt-5 divide-y divide-shell-border rounded-xl border border-shell-border bg-shell-surface px-4 text-[13px]">
              <Row label="Kind" value={PLATFORMS[request.platform] ?? request.platform} />
              <Row label="Address" value={request.address || "Unknown"} />
            </dl>

            {error && (
              <p role="alert" className="mt-3 text-center text-[13px] text-red-500">{error}</p>
            )}

            <div className="mt-5 flex gap-3">
              <Button variant="outline" size="lg" className="flex-1" disabled={busy} onClick={onDeny}>
                Deny
              </Button>
              <Button
                size="lg"
                className="flex-1 text-[color:var(--color-on-accent)]"
                disabled={busy || !scanned}
                aria-describedby={scanned ? undefined : "pairing-locked"}
                onClick={onApprove}
              >
                Approve
              </Button>
            </div>
            {!scanned && (
              <p id="pairing-locked" className="mt-2 text-balance text-center text-xs text-shell-text-secondary">
                {byPin
                  ? "Approve unlocks once the PIN has been typed on the device."
                  : "Approve unlocks once the device has scanned the code."}
              </p>
            )}
          </>
        )}
      </div>
    </div>
  );
}

/** The same page on the controller's https port. */
function openSecurePage(port: number) {
  const { hostname, pathname, search } = window.location;
  window.location.assign(`https://${hostname}:${port}${pathname}${search}`);
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between gap-4 py-2.5">
      <dt className="text-shell-text-secondary">{label}</dt>
      <dd className="min-w-0 break-all text-right">
        {value}
      </dd>
    </div>
  );
}

function Outcome({ outcome, onDone }: { outcome: keyof typeof OUTCOMES; onDone: () => void }) {
  const { Icon, title, text } = OUTCOMES[outcome];
  return (
    <div className="flex flex-col items-center gap-2 py-4 text-center">
      <Icon
        size={56}
        strokeWidth={1.5}
        className={outcome === "added" ? "text-emerald-500" : "text-shell-text-secondary"}
        aria-hidden
      />
      <h2 id="pairing-title" className="mt-2 text-[22px] font-semibold leading-tight">{title}</h2>
      <p id="pairing-description" className="max-w-[30ch] text-sm text-shell-text-secondary">{text}</p>
      <Button size="lg" className="mt-4 w-full text-[color:var(--color-on-accent)]" onClick={onDone}>
        Done
      </Button>
    </div>
  );
}
