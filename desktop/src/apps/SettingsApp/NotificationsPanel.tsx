import { useState } from "react";
import { Segmented, Toggle, useMenu } from "@/components/look";
import { usePending } from "@/hooks/use-overlap";
import { Group, Input, Loading, Problem, Row, Spot } from "./parts";
import { NOTIF_TYPES, STYLE_OPTIONS, isDndSettings, type DeliveryStyle, type DndSettings, type NotifPref } from "./notification-types";
import { isObject, useRead } from "./use-read";

const STYLES = STYLE_OPTIONS.map((o) => ({ id: o.value, label: o.label, hint: o.hint }));

/** Older controllers leave style and show_centre out: the defaults they apply. */
const parsePrefs = (body: unknown): NotifPref[] | null =>
  Array.isArray(body)
    ? body.filter(isObject).map((p) => ({
        event_type: String(p.event_type),
        muted: Boolean(p.muted),
        style: (p.style ?? "banner") as DeliveryStyle,
        show_centre: (p.show_centre as boolean | undefined) ?? true,
      }))
    : null;

/** Save a change. Null when it was saved, else the words to show. */
async function put(url: string, body: unknown): Promise<string | null> {
  try {
    const res = await fetch(url, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (res.ok) return null;
    if (res.status === 403) return "Only an admin can change this";
    const data = await res.json().catch(() => ({}));
    return data.error || `Failed to save (${res.status})`;
  } catch {
    return "Could not reach backend.";
  }
}

function Quiet() {
  const { data: dnd, failed, reload, set } = useRead<DndSettings>("/api/notifications/dnd", (b) => (isDndSettings(b) ? b : null));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const save = async (change: Partial<DndSettings>) => {
    if (!dnd) return;
    const before = dnd;
    // It is kept in the person's own time zone, so every save carries it.
    const next = { ...dnd, ...change, timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || dnd.timezone || "UTC" };
    set(next);
    setError(null);
    setSaving(true);
    const problem = await put("/api/notifications/dnd", next);
    if (problem) {
      set(before);
      setError(problem);
    }
    setSaving(false);
  };

  return (
    <>
      {failed && <Problem role="status" onRetry={reload}>Could not read Do Not Disturb.</Problem>}
      {error && <Problem>{error}</Problem>}
      {dnd && (
        <Group label="Quiet hours">
          <Row title="Do Not Disturb" setting="notifications.dnd" htmlFor="notif-dnd" hint="Nothing pops up. Notifications are still kept.">
            <Toggle id="notif-dnd" label="Do Not Disturb" checked={dnd.enabled} disabled={saving} onChange={(enabled) => void save({ enabled })} />
          </Row>
          {dnd.enabled && (
            <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
              {([["start", "From"], ["end", "To"]] as const).map(([key, label]) => (
                <label key={key} className="flex items-center gap-2 text-[13px] font-medium">
                  {label}
                  <Input type="time" value={dnd[key]} disabled={saving} className="w-auto" onChange={(e) => void save({ [key]: e.target.value })} />
                </label>
              ))}
            </div>
          )}
        </Group>
      )}
    </>
  );
}

function Kind({ item, pref, saving, onSave }: {
  item: (typeof NOTIF_TYPES)[number];
  pref: NotifPref;
  saving: boolean;
  onSave: (change: Partial<NotifPref>) => void;
}) {
  const id = `notif-${item.type}`;
  const { bind, node } = useMenu(() => [
    { label: pref.muted ? "Turn on" : "Turn off", disabled: saving, action: () => onSave({ muted: !pref.muted }) },
    ...(pref.muted ? [] : [
      ...STYLES.map((s) => ({ label: `Show as ${s.label.toLowerCase()}`, disabled: saving || s.id === pref.style, action: () => onSave({ style: s.id }) })),
      { label: pref.show_centre ? "Keep out of the Notification Centre" : "Show in the Notification Centre", disabled: saving, action: () => onSave({ show_centre: !pref.show_centre }) },
    ]),
  ]);
  return (
    <div {...bind} className="flex min-w-0 flex-1 flex-col gap-2 py-0.5">
      <Row title={item.label} hint={item.desc} htmlFor={id}>
        <Toggle id={id} label={`${item.label} notifications`} checked={!pref.muted} disabled={saving} onChange={(on) => onSave({ muted: !on })} />
      </Row>
      {!pref.muted && (
        <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
          <Segmented label={`${item.label} delivery style`} options={STYLES} value={pref.style} disabled={saving} onPick={(style) => onSave({ style })} />
          <span className="flex items-center gap-2.5">
            <Toggle id={`${id}-centre`} label={`${item.label} in Notification Centre`} checked={pref.show_centre} disabled={saving} onChange={(show_centre) => onSave({ show_centre })} />
            <label htmlFor={`${id}-centre`} className="cursor-pointer text-[13px] text-shell-text/70">Show in Notification Centre</label>
          </span>
        </div>
      )}
      {node}
    </div>
  );
}

export function NotificationsPanel() {
  const { data: prefs, failed, busy, reload, set } = useRead("/api/notifications/prefs", parsePrefs);
  const saving = usePending();
  const [error, setError] = useState<string | null>(null);

  const prefOf = (type: string): NotifPref =>
    prefs?.find((p) => p.event_type === type) ?? { event_type: type, muted: false, style: "banner", show_centre: true };

  const save = (type: string, change: Partial<NotifPref>) => saving.run(type, async () => {
    const before = prefOf(type);
    const write = (value: NotifPref) => set((now) => [...(now ?? []).filter((p) => p.event_type !== type), value]);
    setError(null);
    write({ ...before, ...change });
    const problem = await put(`/api/notifications/prefs/${encodeURIComponent(type)}`, change);
    if (problem) {
      write(before);
      setError(problem);
    }
  });

  return (
    <section aria-label="Notification settings">
      {/* when nothing can be read, one message is enough */}
      {prefs && <Quiet />}
      {failed && <Problem onRetry={reload}>{failed === "offline" ? "Could not reach backend." : "Could not load notification preferences."}</Problem>}
      {!prefs && busy && <Loading />}
      {prefs && (
        <Spot id="notifications.kinds">
          {error && <Problem>{error}</Problem>}
          <Group title="What may notify you" lead="Something that is off is not kept or sent anywhere, also not as web push.">
            {NOTIF_TYPES.map((item) => (
              <Kind key={item.type} item={item} pref={prefOf(item.type)} saving={saving.has(item.type)} onSave={(change) => void save(item.type, change)} />
            ))}
          </Group>
        </Spot>
      )}
    </section>
  );
}
