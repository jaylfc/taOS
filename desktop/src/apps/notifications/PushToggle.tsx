import { useState, useEffect } from "react";
import { Bell, BellOff } from "lucide-react";
import { PillButton } from "@/components/look";
import {
  getPushState,
  enableNotificationsPush,
  disableNotificationsPush,
  type PushState,
} from "@/lib/notifications-push";

export function PushToggle() {
  const [state, setState] = useState<PushState | "loading" | "working">("loading");

  useEffect(() => {
    let alive = true;
    getPushState()
      .then((s) => alive && setState(s))
      .catch(() => alive && setState("disabled"));
    return () => { alive = false; };
  }, []);

  if (state === "loading" || state === "unsupported") return null;

  if (state === "needs-install") {
    return (
      <div className="flex items-start gap-2 border-b border-shell-border px-4 py-2.5 text-[13px] text-shell-text/70">
        <Bell size={15} aria-hidden="true" className="mt-0.5 shrink-0" />
        <span>Add taOS to your Home Screen to get notifications on this device.</span>
      </div>
    );
  }

  if (state === "denied") {
    return (
      <div className="flex items-start gap-2 border-b border-shell-border px-4 py-2.5 text-[13px] text-shell-text/70">
        <BellOff size={15} aria-hidden="true" className="mt-0.5 shrink-0" />
        <span>Notifications are blocked. Enable them for taOS in your browser settings.</span>
      </div>
    );
  }

  const enabled = state === "enabled";
  const busy = state === "working";
  const toggle = async () => {
    setState("working");
    try {
      const next = enabled ? await disableNotificationsPush() : await enableNotificationsPush();
      setState(next);
    } catch {
      setState(await getPushState().catch(() => "disabled"));
    }
  };

  return (
    <div className="flex items-center justify-between gap-2 border-b border-shell-border px-4 py-2.5">
      <div className="flex items-center gap-2 min-w-0">
        {enabled ? (
          <Bell size={15} aria-hidden="true" className="shrink-0 text-accent" />
        ) : (
          <BellOff size={15} aria-hidden="true" className="shrink-0 text-shell-text/70" />
        )}
        <span className="truncate text-[13px] text-shell-text">
          {enabled ? "Notifications on this device" : "Notifications on this device are off"}
        </span>
      </div>
      <PillButton onClick={toggle} disabled={busy} aria-busy={busy}>
        {enabled ? "Turn off" : "Turn on"}
      </PillButton>
    </div>
  );
}
