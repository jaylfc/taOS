export type DeliveryStyle = "banner" | "alert" | "none";

export interface NotifPref {
  event_type: string;
  muted: boolean;
  style: DeliveryStyle;
  show_centre: boolean;
}

export interface DndSettings {
  enabled: boolean;
  start: string;
  end: string;
  timezone?: string;
}

export const NOTIF_TYPES = [
  { type: "worker.join", label: "Worker joined", desc: "A new worker connects to the cluster" },
  { type: "worker.online", label: "Worker online", desc: "A worker comes online" },
  { type: "worker.leave", label: "Worker left", desc: "A worker disconnects from the cluster" },
  { type: "backend.up", label: "Backend up", desc: "A model backend comes online" },
  { type: "backend.down", label: "Backend down", desc: "A model backend goes offline" },
  { type: "training.complete", label: "Training complete", desc: "A training run finishes successfully" },
  { type: "training.failed", label: "Training failed", desc: "A training run fails" },
  { type: "app.installed", label: "App installed", desc: "A new app is installed" },
  { type: "app.failed", label: "App install failed", desc: "An app installation fails" },
  { type: "disk_quota", label: "Disk quota", desc: "Disk usage approaches the limit" },
  { type: "task.claimed", label: "Task claimed", desc: "A task is claimed by a worker" },
  { type: "task.closed", label: "Task closed", desc: "A task is closed" },
];

export const STYLE_OPTIONS: { value: DeliveryStyle; label: string; hint: string }[] = [
  { value: "banner", label: "Banner", hint: "Pops up, then fades" },
  { value: "alert", label: "Alert", hint: "Pops up and stays until dismissed" },
  { value: "none", label: "None", hint: "No pop-up; Notification Centre only" },
];

export function isDndSettings(data: unknown): data is DndSettings {
  if (!data || typeof data !== "object" || Array.isArray(data)) return false;
  const d = data as Record<string, unknown>;
  return (
    typeof d.enabled === "boolean" &&
    typeof d.start === "string" &&
    typeof d.end === "string"
  );
}
