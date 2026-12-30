import { X } from "lucide-react";
import type { Notification } from "@/stores/notification-store";
import { useMenu } from "@/components/look";
import { ConsentActions, consentPayload } from "@/components/ConsentActions";
import { SignInActions, signInPayload } from "@/components/SignInActions";
import { MetaLine } from "./MetaLine";

export function NotificationItem({
  n,
  onDismiss,
  onResolveConsent,
  onItemClick,
  onMarkRead,
}: {
  n: Notification;
  onDismiss: (id: string) => void;
  onResolveConsent: (id: string) => void;
  onItemClick: (n: Notification) => void;
  onMarkRead: (id: string) => void;
}) {
  const consent = (n.source === "auth_requests" || n.source === "agent_scope_requests") ? consentPayload(n.data) : null;
  const signIn = n.source === "auth_broker" ? signInPayload(n.data) : null;
  const menu = useMenu(() => {
    const items: { label: string; action: () => void }[] = [];
    if (n.action) items.push({ label: "Open", action: () => onItemClick(n) });
    if (!n.read) items.push({ label: "Mark read", action: () => onMarkRead(n.id) });
    items.push({ label: "Dismiss", action: () => onDismiss(n.id) });
    return items;
  });

  return (
    <div className="w-full" {...menu.bind}>
      <div className="flex items-start gap-2">
        <button
          type="button"
          onClick={() => onItemClick(n)}
          className="flex min-w-0 flex-1 items-start gap-3 py-3 pl-4 text-left outline-none hover:bg-shell-surface-hover focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent"
        >
          <span className="mt-1.5 flex size-2 shrink-0">
            {!n.read && <span role="img" aria-label="Unread" className="size-2 rounded-full bg-accent" />}
          </span>
          <span className="block min-w-0 flex-1">
            <span className={`line-clamp-2 break-words text-sm text-shell-text ${n.read ? "font-medium" : "font-semibold"}`}>{n.title}</span>
            {n.body && <span className="mt-0.5 line-clamp-2 whitespace-pre-wrap break-words text-[13px] text-shell-text/70">{n.body}</span>}
            <MetaLine n={n} />
          </span>
        </button>
        <button
          type="button"
          onClick={() => onDismiss(n.id)}
          className="mr-2 mt-2 flex size-8 shrink-0 items-center justify-center rounded-full text-shell-text/70 outline-none hover:bg-shell-surface-hover hover:text-shell-text focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent max-md:mr-1 max-md:mt-1 max-md:size-11"
          aria-label={`Dismiss: ${n.title}`}
          title="Dismiss"
        >
          <X aria-hidden="true" size={15} />
        </button>
      </div>
      {consent && (
        <div className="pb-3 pl-9 pr-4">
          <ConsentActions
            requestId={consent.requestId}
            scopes={consent.scopes}
            requestedProjectId={consent.projectId}
            source={n.source}
            canonicalId={consent.canonicalId}
            humanDuration={consent.humanDuration}
            harness={consent.harness}
            onResolved={() => onResolveConsent(n.id)}
          />
        </div>
      )}
      {signIn && (
        <div className="pb-3 pl-9 pr-4">
          <SignInActions
            requestId={signIn.requestId}
            url={signIn.url}
            host={signIn.host}
            agent={signIn.agent}
            onResolved={() => onResolveConsent(n.id)}
          />
        </div>
      )}
      {menu.node}
    </div>
  );
}
