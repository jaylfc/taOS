import { useState, useEffect, useCallback, type ReactNode } from "react";
import {
  HardDrive,
  Download,
  Upload,
  RefreshCw,
  Code,
  Info,
  AlertCircle,
  ChevronLeft,
  Brain,
  Keyboard,
  Accessibility,
  Monitor,
  Users,
  Palette,
  UserCircle,
  ScrollText,
  Save,
  Bell,
  Lock,
  Presentation,
  Wifi,
  Bluetooth,
  Cpu,
  Gauge,
} from "lucide-react";
import {
  Button,
  Card,
  Label,
  Switch,
} from "@/components/ui";
import { useShortcuts } from "@/hooks/use-shortcut-registry";
import { useIsMobile } from "@/hooks/use-is-mobile";
import { useThemeStore } from "@/stores/theme-store";
import { WALLPAPER_FIT_OPTIONS } from "@/stores/theme-store";
import { useDockStore } from "@/stores/dock-store";
import { useLayoutStore } from "@/stores/layout-store";
import { ThemesPanel } from "@/apps/SettingsApp/ThemesPanel";
import { safeFetch, ProgressBar, RestartProgressModal } from "@/apps/SettingsApp/_shared";
import { WallpaperPicker } from "@/components/WallpaperPicker";
import { UpdatesSection } from "@/apps/SettingsApp/UpdatesPanel";
import { UsersSection } from "@/apps/SettingsApp/UsersPanel";
import { AccountSection } from "@/apps/SettingsApp/AccountPanel";
import { LogsSection } from "@/apps/SettingsApp/LogsPanel";
import { NotificationsPanel } from "@/apps/SettingsApp/NotificationsPanel";
import { LockScreenPanel } from "@/apps/SettingsApp/LockScreenPanel";
import { DemoModePanel } from "@/apps/SettingsApp/DemoModePanel";
import { PerformancePanel } from "@/apps/SettingsApp/PerformancePanel";
import { detectHwClass, type HwClass } from "@/lib/hw-detect";
import { WifiPanel } from "@/apps/SettingsApp/WifiPanel";
import { BluetoothPanel } from "@/apps/SettingsApp/BluetoothPanel";
import { OfflineModelPanel } from "@/apps/SettingsApp/OfflineModelPanel";
import { MemoryStorePanel } from "@/apps/SettingsApp/MemoryStorePanel";
import { copyText } from "@/lib/clipboard";

/* ------------------------------------------------------------------ */
/*  Types                                                              */
/* ------------------------------------------------------------------ */

type Section =
  | "account"
  | "system"
  | "storage"
  | "memory"
  | "backup"
  | "updates"
  | "advanced"
  | "shortcuts"
  | "accessibility"
  | "desktop"
  | "users"
  | "themes"
  | "logs"
  | "notifications"
  | "lock"
  | "demo"
  | "wifi"
  | "bluetooth"
  | "offline_model"
  | "performance";

interface SectionDef {
  id: Section;
  label: string;
  icon: typeof HardDrive;
}

interface SystemInfo {
  cpu: string;
  ram: string;
  npu: string;
  gpu: string;
  disk: string;
  os: string;
}

interface StorageItem {
  label: string;
  size: string;
  bytes: number;
  maxBytes: number;
}

interface StorageApiItem {
  label: string;
  size: string;
  bytes: number;
  total_bytes?: number;
}

interface StorageHome {
  device_name: string;
  capacity_bytes: number;
  free_bytes: number;
  reachable: boolean;
  as_of: number;
}

interface StorageSummary {
  primary_home: StorageHome | null;
  local: {
    cache_used_bytes: number;
    cache_limit_bytes: number;
    device_free_bytes: number;
  };
}

/* ------------------------------------------------------------------ */
/*  Constants                                                          */
/* ------------------------------------------------------------------ */

const SECTIONS: SectionDef[] = [
  { id: "account", label: "Account", icon: UserCircle },
  { id: "system", label: "System Info", icon: Info },
  { id: "wifi", label: "Wi-Fi", icon: Wifi },
  { id: "bluetooth", label: "Bluetooth", icon: Bluetooth },
  { id: "storage", label: "Storage", icon: HardDrive },
  { id: "memory", label: "Memory", icon: Brain },
  { id: "backup", label: "Backup & Restore", icon: Download },
  { id: "updates", label: "Updates", icon: RefreshCw },
  { id: "advanced", label: "Advanced", icon: Code },
  { id: "shortcuts", label: "Keyboard Shortcuts", icon: Keyboard },
  { id: "accessibility", label: "Accessibility", icon: Accessibility },
  { id: "desktop", label: "Desktop & Dock", icon: Monitor },
  { id: "users", label: "Users", icon: Users },
  { id: "themes", label: "Themes", icon: Palette },
  { id: "logs", label: "Logs", icon: ScrollText },
  { id: "notifications", label: "Notifications", icon: Bell },
  { id: "lock", label: "Lock screen", icon: Lock },
  { id: "demo", label: "Demo mode", icon: Presentation },
  { id: "offline_model", label: "Offline model", icon: Cpu },
  { id: "performance", label: "Performance", icon: Gauge },
];

// Sections that require admin privileges to view (GHSA-47g9: backend already
// 403s these for non-admins, this hides them from the sidebar/content too).
const ADMIN_ONLY = new Set(["system", "storage", "memory", "backup", "updates", "advanced", "logs", "demo", "wifi", "bluetooth", "offline_model", "performance"]);

const PLACEHOLDER_SYSTEM: SystemInfo = {
  cpu: "Detecting...",
  ram: "Detecting...",
  npu: "Detecting...",
  gpu: "Detecting...",
  disk: "Detecting...",
  os: "Detecting...",
};

const PLACEHOLDER_STORAGE: StorageItem[] = [
  { label: "Models", size: "--", bytes: 0, maxBytes: 1 },
  { label: "Data", size: "--", bytes: 0, maxBytes: 1 },
  { label: "App Catalog", size: "--", bytes: 0, maxBytes: 1 },
];

/* ------------------------------------------------------------------ */
/*  System Info                                                        */
/* ------------------------------------------------------------------ */

function SystemInfoSection() {
  const [info, setInfo] = useState<SystemInfo>(PLACEHOLDER_SYSTEM);
  const [loading, setLoading] = useState(false);
  const [showRestartModal, setShowRestartModal] = useState(false);
  const [mdnsHostname, setMdnsHostname] = useState<string | null>(null);

  const detect = useCallback(async () => {
    setLoading(true);
    interface SysResp {
      hardware?: {
        cpu?: { arch?: string; model?: string; cores?: number; soc?: string };
        ram_mb?: number;
        gpu?: { type?: string; model?: string; vram_mb?: number };
        npu?: { type?: string; tops?: number; cores?: number };
        disk?: { total_gb?: number; type?: string };
        os?: { distro?: string; version?: string; kernel?: string };
      };
      resources?: {
        ram_total_mb?: number;
        disk_total_gb?: number;
      };
    }
    const data = await safeFetch<SysResp | null>("/api/system", null);
    if (data?.hardware || data?.resources) {
      const hw = data.hardware ?? {};
      const rs = data.resources ?? {};
      const ramMb = rs.ram_total_mb ?? hw.ram_mb ?? 0;
      const diskGb = rs.disk_total_gb ?? hw.disk?.total_gb ?? 0;
      const cpuModel = hw.cpu?.model ?? hw.cpu?.soc ?? "Unknown";
      const cpuCores = hw.cpu?.cores ? ` × ${hw.cpu.cores}` : "";
      const cpuArch = hw.cpu?.arch ? ` (${hw.cpu.arch})` : "";
      const gpuModel = hw.gpu?.model || hw.gpu?.type || "None";
      const gpuVram =
        hw.gpu?.vram_mb && hw.gpu.vram_mb > 0
          ? ` (${(hw.gpu.vram_mb / 1024).toFixed(1)} GB)`
          : "";
      const npuType =
        hw.npu?.type && hw.npu.type !== "none" ? hw.npu.type : "None";
      const npuTops =
        hw.npu?.tops && hw.npu.tops > 0 ? ` · ${hw.npu.tops} TOPS` : "";
      const diskType = hw.disk?.type ? ` ${hw.disk.type}` : "";
      const osParts = [hw.os?.distro, hw.os?.version].filter(Boolean);
      const osStr = osParts.length > 0 ? osParts.join(" ") : "—";
      setInfo({
        cpu: `${cpuModel}${cpuCores}${cpuArch}`,
        ram:
          ramMb >= 1024
            ? `${(ramMb / 1024).toFixed(1)} GB`
            : ramMb > 0
              ? `${ramMb} MB`
              : "—",
        npu: `${npuType}${npuTops}`,
        gpu: `${gpuModel}${gpuVram}`,
        disk: diskGb > 0 ? `${diskGb} GB${diskType}` : "—",
        os: osStr,
      });
    } else {
      setInfo({
        cpu: "Unavailable",
        ram: "Unavailable",
        npu: "Unavailable",
        gpu: "Unavailable",
        disk: "Unavailable",
        os: "Unavailable",
      });
    }
    setLoading(false);
  }, []);

  useEffect(() => {
    detect();
    safeFetch<{ mdns_hostname?: string | null } | null>("/api/version", null).then((data) => {
      if (data?.mdns_hostname) setMdnsHostname(data.mdns_hostname);
    });
  }, [detect]);

  const rows: [string, string][] = [
    ["CPU", info.cpu],
    ["RAM", info.ram],
    ["NPU", info.npu],
    ["GPU", info.gpu],
    ["Disk", info.disk],
    ["OS", info.os],
  ];

  const port = window.location.port || "6969";
  const localAddressUrl = mdnsHostname ? `http://${mdnsHostname}:${port}` : null;
  const [copyFailed, setCopyFailed] = useState(false);

  const copyLocalAddress = async () => {
    if (!localAddressUrl) return;
    const ok = await copyText(localAddressUrl);
    setCopyFailed(!ok);
  };

  return (
    <section aria-label="System information">
      <h2 className="text-lg font-semibold mb-5">System Information</h2>
      <div className="rounded-2xl bg-white/[0.04] border border-white/[0.06] overflow-x-auto backdrop-blur-sm">
        <table className="w-full text-sm min-w-[360px]">
          <tbody>
            {rows.map(([label, value]) => (
              <tr key={label} className="border-b border-white/5 last:border-0">
                <td className="px-5 py-3 text-shell-text-secondary font-medium w-32">{label}</td>
                <td className="px-5 py-3">{value}</td>
              </tr>
            ))}
            {mdnsHostname && localAddressUrl && (
              <tr className="border-b border-white/5 last:border-0">
                <td className="px-5 py-3 text-shell-text-secondary font-medium w-32">Local address</td>
                <td className="px-5 py-3 flex items-center gap-2">
                  <a href={localAddressUrl} target="_blank" rel="noopener noreferrer" className="text-sky-400 hover:underline">
                    {localAddressUrl}
                  </a>
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={copyLocalAddress}
                    aria-label="Copy local address"
                    className="h-6 px-2 py-0"
                  >
                    <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                      <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                      <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                    </svg>
                  </Button>
                  {copyFailed && (
                    <span role="status" className="text-xs text-red-400 ml-2">
                      Copy failed, select the address to copy it
                    </span>
                  )}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <div className="mt-3 flex items-center gap-2 flex-wrap">
        <Button
          variant="outline"
          size="sm"
          onClick={detect}
          disabled={loading}
        >
          <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
          Re-detect Hardware
        </Button>
        <Button
          variant="outline"
          size="sm"
          onClick={async () => {
            setShowRestartModal(true);
            try {
              await fetch("/api/system/restart/prepare", { method: "POST" });
            } catch { /* modal polls status */ }
          }}
          aria-label="Restart taOS server"
        >
          <RefreshCw size={14} />
          Restart Server
        </Button>
      </div>
      <p className="mt-2 text-xs text-shell-text-tertiary">
        Restart the server to apply settings changes that require a reload.
      </p>
      {showRestartModal && (
        <RestartProgressModal onClose={() => setShowRestartModal(false)} />
      )}
    </section>
  );
}

/* ------------------------------------------------------------------ */
/*  Storage                                                            */
/* ------------------------------------------------------------------ */

function formatSize(bytes: number): string {
  if (bytes === 0) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  const i = Math.floor(Math.log(bytes) / Math.log(1024));
  const val = bytes / Math.pow(1024, i);
  return `${val < 10 ? val.toFixed(1) : Math.round(val)} ${units[i]}`;
}

export function StorageSection() {
  const [items, setItems] = useState<StorageItem[]>(PLACEHOLDER_STORAGE);
  const [summary, setSummary] = useState<StorageSummary | null>(null);
  const [unavailable, setUnavailable] = useState(false);

  useEffect(() => {
    let active = true;
    safeFetch<StorageSummary | null>("/api/storage/summary", null).then((data) => {
      if (!active) return;
      setSummary(data);
    });
    safeFetch<{ storage?: StorageApiItem[] } | null>("/api/settings/storage", null).then((data) => {
      if (!active) return;
      const storage = data?.storage;
      if (Array.isArray(storage)) {
        setItems(
          storage.map((s) => ({
            label: s.label,
            size: s.size,
            bytes: s.bytes,
            // The bar shows the share of the disk holding that folder.
            maxBytes: s.total_bytes ?? 0,
          })),
        );
        setUnavailable(false);
      } else {
        setUnavailable(true);
      }
    });
    return () => {
      active = false;
    };
  }, []);

  return (
    <section aria-label="Storage usage">
      <h2 className="text-lg font-semibold mb-5">Storage Usage</h2>
      {summary?.primary_home ? (
        <>
          <Card className="p-4 mb-5">
            <div className="flex items-center justify-between mb-2">
              <span className="text-lg font-semibold">
                {formatSize(summary.primary_home.free_bytes)} free on {summary.primary_home.device_name}
              </span>
              {!summary.primary_home.reachable && (
                <span className="text-xs text-shell-text-tertiary">unreachable</span>
              )}
            </div>
            <p className="text-xs text-shell-text-tertiary">
              {formatSize(summary.local.cache_used_bytes)} of {formatSize(summary.local.cache_limit_bytes)} cached on this device
            </p>
          </Card>
          <div className="space-y-3">
            {items.map((item) => (
              <Card key={item.label} className="p-4">
                <div className="flex items-center justify-between mb-2">
                  <span className="text-sm font-medium">{item.label}</span>
                  <span className="text-sm text-shell-text-secondary tabular-nums">{item.size}</span>
                </div>
                {item.maxBytes > 0 ? (
                  <ProgressBar
                    value={item.bytes}
                    max={item.maxBytes}
                    label={`${item.label} disk usage`}
                    valueText={item.size}
                  />
                ) : (
                  <p className="text-xs text-shell-text-tertiary">Disk capacity unavailable</p>
                )}
              </Card>
            ))}
          </div>
        </>
      ) : (
        <div className="space-y-3">
          {items.map((item) => (
            <Card key={item.label} className="p-4">
              <div className="flex items-center justify-between mb-2">
                <span className="text-sm font-medium">{item.label}</span>
                <span className="text-sm text-shell-text-secondary tabular-nums">{item.size}</span>
              </div>
              {item.maxBytes > 0 ? (
                <ProgressBar
                  value={item.bytes}
                  max={item.maxBytes}
                  label={`${item.label} disk usage`}
                  valueText={item.size}
                />
              ) : (
                <p className="text-xs text-shell-text-tertiary">Disk capacity unavailable</p>
              )}
            </Card>
          ))}
          {unavailable && (
            <p role="status" className="text-sm text-shell-text-tertiary">
              Storage usage is unavailable right now.
            </p>
          )}
        </div>
      )}
    </section>
  );
}

/* ------------------------------------------------------------------ */
/*  Memory Capture                                                     */
/* ------------------------------------------------------------------ */

interface MemorySettings {
  capture_conversations?: boolean;
  capture_notes?: boolean;
  capture_files?: boolean;
  capture_searches?: boolean;
  [key: string]: boolean | undefined;
}

const MEMORY_TOGGLES: { key: keyof MemorySettings; label: string; desc: string }[] = [
  { key: "capture_conversations", label: "Conversations", desc: "Messages you send to agents in the Message Hub" },
  { key: "capture_notes", label: "Notes", desc: "Notes from the Text Editor app" },
  { key: "capture_files", label: "File activity", desc: "Files you upload or open" },
  { key: "capture_searches", label: "Search queries", desc: "What you search for in global search" },
];

function MemorySection() {
  const [settings, setSettings] = useState<MemorySettings | null>(null);
  const [stats, setStats] = useState<{ total: number; collections: Record<string, number> } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [memoryUrl, setMemoryUrl] = useState("http://localhost:7900");
  const [memoryUrlDirty, setMemoryUrlDirty] = useState(false);
  const [memoryUrlSaving, setMemoryUrlSaving] = useState(false);
  const [memoryUrlError, setMemoryUrlError] = useState<string | null>(null);

  useEffect(() => {
    fetch("/api/user-memory/settings")
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (data) setSettings(data);
        else setSettings({});
      })
      .catch(() => {
        setSettings({});
        setError("Could not load memory settings.");
      });

    fetch("/api/user-memory/stats")
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (data) setStats(data);
      })
      .catch(() => {});

    fetch("/api/settings/memory-url")
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (data?.url) setMemoryUrl(data.url);
      })
      .catch(() => {});
  }, []);

  const update = (key: keyof MemorySettings, value: boolean) => {
    const next: MemorySettings = { ...(settings || {}), [key]: value };
    setSettings(next);
    fetch("/api/user-memory/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ [key]: value }),
    })
      .then((r) => {
        if (!r.ok) setError(`Failed to save setting (${r.status})`);
        else setError(null);
      })
      .catch(() => setError("Could not reach backend."));
  };

  const saveMemoryUrl = async () => {
    setMemoryUrlSaving(true);
    setMemoryUrlError(null);
    try {
      const res = await fetch("/api/settings/memory-url", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: memoryUrl }),
      });
      if (res.ok) {
        setMemoryUrlDirty(false);
      } else {
        const data = await res.json();
        setMemoryUrlError(data.error || `Failed to save (${res.status})`);
      }
    } catch {
      setMemoryUrlError("Could not reach backend.");
    }
    setMemoryUrlSaving(false);
  };

  if (!settings) {
    return (
      <section aria-label="Memory capture settings">
        <h2 className="text-lg font-semibold mb-5">Memory Capture</h2>
        <p className="text-sm text-shell-text-tertiary">Loading...</p>
      </section>
    );
  }

  return (
    <section aria-label="Memory capture settings">
      <h2 className="text-lg font-semibold mb-2">Memory Capture</h2>
      <p className="text-sm text-shell-text-tertiary mb-5">
        Choose what activity gets saved to your personal memory index. All data stays on this device.
      </p>

      {error && (
        <p className="mb-3 text-xs text-amber-400 flex items-center gap-1.5">
          <AlertCircle size={12} /> {error}
        </p>
      )}

      <div className="space-y-2">
        {MEMORY_TOGGLES.map((item) => {
          const checked = !!settings[item.key];
          const id = `capture-${String(item.key)}`;
          return (
            <Card key={String(item.key)} className="p-4 flex items-center justify-between gap-3">
              <div className="flex-1 min-w-0">
                <Label htmlFor={id} className="text-sm font-medium text-shell-text">
                  {item.label}
                </Label>
                <p className="text-xs text-shell-text-tertiary mt-0.5">{item.desc}</p>
              </div>
              <Switch
                id={id}
                checked={checked}
                onCheckedChange={(v) => update(item.key, v)}
                aria-label={`Capture ${item.label}`}
              />
            </Card>
          );
        })}
      </div>

      {/* --- Memory URL (taOSmd) --- */}
      <h3 className="text-sm font-medium mt-6 mb-2">taOSmd Server URL</h3>
      <p className="text-xs text-shell-text-tertiary mb-3">
        URL of the taOSmd memory server. Change this to point to a remote instance.
      </p>
      <div className="flex items-start gap-2">
        <input
          type="text"
          value={memoryUrl}
          onChange={(e) => { setMemoryUrl(e.target.value); setMemoryUrlDirty(true); }}
          className="flex-1 px-3 py-2 text-sm rounded bg-white/5 border border-white/10 text-shell-text focus:outline-none focus:border-sky-500/50"
          placeholder="http://localhost:7900"
          aria-label="taOSmd memory server URL"
        />
        <Button
          size="sm"
          onClick={saveMemoryUrl}
          disabled={!memoryUrlDirty || memoryUrlSaving}
          aria-label="Save memory URL"
        >
          <Save size={14} />
          {memoryUrlSaving ? "Saving..." : "Save"}
        </Button>
      </div>
      {memoryUrlError && (
        <p className="mt-2 text-xs text-amber-400 flex items-center gap-1.5">
          <AlertCircle size={12} /> {memoryUrlError}
        </p>
      )}

      {stats && (
        <Card className="mt-6 p-4">
          <h3 className="text-sm font-medium mb-3">Stored chunks</h3>
          <div className="text-xs text-shell-text-secondary mb-2 tabular-nums">
            Total: {stats.total}
          </div>
          {Object.keys(stats.collections || {}).length > 0 ? (
            <ul className="space-y-1 text-xs text-shell-text-tertiary">
              {Object.entries(stats.collections).map(([name, count]) => (
                <li key={name} className="flex justify-between tabular-nums">
                  <span>{name}</span>
                  <span>{count}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-shell-text-tertiary">No memories captured yet.</p>
          )}
        </Card>
      )}

      <MemoryStorePanel />
    </section>
  );
}

/* ------------------------------------------------------------------ */
/*  Backup & Restore                                                   */
/* ------------------------------------------------------------------ */

function BackupSection() {
  const [backupStatus, setBackupStatus] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [restoreStatus, setRestoreStatus] = useState<string | null>(null);
  const [exportStatus, setExportStatus] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);

  const createBackup = async () => {
    setCreating(true);
    setBackupStatus(null);
    try {
      const res = await fetch("/api/backup", { method: "POST" });
      if (res.ok) {
        setBackupStatus("Backup created successfully.");
      } else {
        setBackupStatus(`Backup failed (${res.status}). API may not be available yet.`);
      }
    } catch {
      setBackupStatus("Could not reach backup endpoint. API not available yet.");
    }
    setCreating(false);
  };

  const exportBundle = async () => {
    setExporting(true);
    setExportStatus(null);
    try {
      const res = await fetch("/api/settings/export");
      if (res.ok) {
        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `taos-export-${Math.floor(Date.now() / 1000)}.json`;
        a.click();
        URL.revokeObjectURL(url);
        setExportStatus("Export downloaded successfully.");
      } else {
        setExportStatus(`Export failed (${res.status}).`);
      }
    } catch {
      setExportStatus("Could not reach export endpoint.");
    }
    setExporting(false);
  };

  const handleRestore = async (file: File) => {
    const confirmed = window.confirm(
      "Restore will overwrite config.yaml and installed data. Continue?",
    );
    if (!confirmed) {
      return;
    }
    setRestoreStatus(null);
    const formData = new FormData();
    formData.append("file", file);
    try {
      const res = await fetch("/api/restore", { method: "POST", body: formData });
      const data = await res.json();
      if (res.ok) {
        setRestoreStatus(data.status ?? "Restore completed.");
      } else {
        setRestoreStatus(data.error ?? `Restore failed (${res.status}).`);
      }
    } catch {
      setRestoreStatus("Could not reach restore endpoint.");
    }
  };

  return (
    <section aria-label="Backup and restore">
      <h2 className="text-lg font-semibold mb-5">Backup & Restore</h2>

      <Card className="p-4 space-y-4">
        <div>
          <h3 className="text-sm font-medium mb-2">Create Backup</h3>
          <p className="text-xs text-shell-text-tertiary mb-3">
            Export all agents, memory, and configuration as a backup archive.
          </p>
          <Button size="sm" onClick={createBackup} disabled={creating}>
            <Download size={14} className={creating ? "animate-bounce" : ""} />
            {creating ? "Creating..." : "Create Backup"}
          </Button>
          {backupStatus && (
            <p className={`mt-2 text-xs ${backupStatus.includes("success") ? "text-emerald-400" : "text-amber-400"}`}>
              {backupStatus}
            </p>
          )}
        </div>

        <hr className="border-white/5" />

        <div>
          <h3 className="text-sm font-medium mb-2">Export Configuration Bundle</h3>
          <p className="text-xs text-shell-text-tertiary mb-3">
            Download a JSON bundle of configuration, agents, projects and
            preferences. Secret values are never included — secret-bearing
            fields are marked as redacted in the bundle and listed in its
            manifest.
          </p>
          <p className="text-xs text-amber-400 mb-3">
            Warning: this bundle contains every user&rsquo;s data on this
            install — all accounts&rsquo; preferences and settings, not just
            yours. Treat the downloaded file like a full backup of the
            install and store it somewhere private.
          </p>
          <Button size="sm" onClick={exportBundle} disabled={exporting}>
            <Download size={14} className={exporting ? "animate-bounce" : ""} />
            {exporting ? "Exporting..." : "Export Bundle (JSON)"}
          </Button>
          {exportStatus && (
            <p className={`mt-2 text-xs ${exportStatus.includes("success") ? "text-emerald-400" : "text-amber-400"}`}>
              {exportStatus}
            </p>
          )}
        </div>

        <hr className="border-white/5" />

        <div>
          <h3 className="text-sm font-medium mb-2">Restore from Backup</h3>
          <p className="text-xs text-shell-text-tertiary mb-3">
            Upload a previously created backup archive to restore.
          </p>
          <label className="flex flex-col items-center gap-2 p-6 rounded-lg border-2 border-dashed border-white/10 hover:border-white/20 transition-colors cursor-pointer">
            <Upload size={24} className="text-shell-text-tertiary" />
            <span className="text-xs text-shell-text-tertiary">Click to select a backup file</span>
            <input
              type="file"
              accept=".tar.gz,.tgz"
              className="hidden"
              aria-label="Upload backup file"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) {
                  handleRestore(file);
                  e.target.value = "";
                }
              }}
            />
          </label>
          {restoreStatus && (
            <p className={`mt-2 text-xs ${restoreStatus.toLowerCase().includes("error") || restoreStatus.toLowerCase().includes("failed") ? "text-amber-400" : "text-emerald-400"}`}>
              {restoreStatus}
            </p>
          )}
        </div>
      </Card>
    </section>
  );
}

/* ------------------------------------------------------------------ */
/*  Advanced                                                           */
/* ------------------------------------------------------------------ */

function AdvancedSection() {
  return (
    <section aria-label="Advanced configuration">
      <h2 className="text-lg font-semibold mb-5">Advanced Configuration</h2>
      <Card className="p-4 space-y-4 text-sm">
        <div>
          <h3 className="font-medium mb-1">Providers (LLMs, embeddings, NPU backends)</h3>
          <p className="text-muted-foreground">
            Configure model providers in the <span className="font-medium">Providers</span> app
            (Launchpad → Providers). That's where API keys, base URLs, and per-provider
            settings live.
          </p>
        </div>
        <div>
          <h3 className="font-medium mb-1">Raw server config</h3>
          <p className="text-muted-foreground">
            Advanced settings are stored in <code className="font-mono text-xs px-1 py-0.5 rounded bg-muted">data/config.yaml</code> on
            the server. Edit the file directly and restart taOS to apply changes — there is
            no in-app YAML editor.
          </p>
        </div>
      </Card>
    </section>
  );
}

/* ------------------------------------------------------------------ */
/*  Keyboard Shortcuts                                                 */
/* ------------------------------------------------------------------ */

function KeyboardShortcutsSection() {
  const { getAll, keyboardLockActive } = useShortcuts();
  const shortcuts = getAll();

  return (
    <section aria-label="Keyboard shortcuts">
      <h2 className="text-lg font-semibold mb-1">Keyboard Shortcuts</h2>
      <p className="text-sm text-shell-text-tertiary mb-5">View and manage keyboard shortcuts</p>

      <div className="rounded-2xl bg-white/[0.04] border border-white/[0.06] overflow-x-auto backdrop-blur-sm">
        <table className="w-full text-sm min-w-[360px]">
          <thead>
            <tr className="border-b border-white/[0.08]">
              <th className="px-5 py-3 text-left text-xs font-semibold text-shell-text-secondary uppercase tracking-wider">Shortcut</th>
              <th className="px-5 py-3 text-left text-xs font-semibold text-shell-text-secondary uppercase tracking-wider">Action</th>
              <th className="px-5 py-3 text-left text-xs font-semibold text-shell-text-secondary uppercase tracking-wider">Scope</th>
            </tr>
          </thead>
          <tbody>
            {shortcuts.length === 0 ? (
              <tr>
                <td colSpan={3} className="px-5 py-4 text-sm text-shell-text-tertiary">No shortcuts registered.</td>
              </tr>
            ) : (
              shortcuts.map((s, i) => (
                <tr key={i} className="border-b border-white/5 last:border-0">
                  <td className="px-5 py-3 font-mono text-xs text-sky-300">{s.combo}</td>
                  <td className="px-5 py-3">{s.label}</td>
                  <td className="px-5 py-3 text-shell-text-tertiary capitalize">{s.scope}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      <p className={`mt-4 text-sm font-medium ${keyboardLockActive ? "text-emerald-400" : "text-shell-text-tertiary"}`}>
        Keyboard lock: {keyboardLockActive ? "Active" : "Inactive"}
      </p>
      <p className="mt-1 text-xs text-shell-text-tertiary">
        Full keyboard capture requires fullscreen mode in Chrome or Edge
      </p>
    </section>
  );
}

/* ------------------------------------------------------------------ */
/*  Accessibility                                                      */
/* ------------------------------------------------------------------ */

function AccessibilitySection() {
  const [reduceMotion, setReduceMotion] = useState(
    () => localStorage.getItem("taos-reduce-motion") === "true"
  );
  const [highContrast, setHighContrast] = useState(
    () => localStorage.getItem("taos-high-contrast") === "true"
  );
  const [fontSize, setFontSize] = useState(
    () => localStorage.getItem("taos-font-size") ?? "medium"
  );
  const [focusMode, setFocusMode] = useState(
    () => localStorage.getItem("taos-focus-mode") ?? "keyboard"
  );
  // Reduce-effects / performance mode lives in the theme store (#58) so App.tsx
  // applies the data-perf root attribute reactively. The toggle just flips it.
  const reduceEffects = useThemeStore((s) => s.reduceEffects);
  const setReduceEffects = useThemeStore((s) => s.setReduceEffects);

  const toggleReduceMotion = () => {
    const next = !reduceMotion;
    setReduceMotion(next);
    localStorage.setItem("taos-reduce-motion", String(next));
    document.documentElement.classList.toggle("reduce-motion", next);
  };

  const toggleHighContrast = () => {
    const next = !highContrast;
    setHighContrast(next);
    localStorage.setItem("taos-high-contrast", String(next));
    document.documentElement.classList.toggle("high-contrast", next);
  };

  const applyFontSize = (size: string) => {
    setFontSize(size);
    localStorage.setItem("taos-font-size", size);
    const sizeMap: Record<string, string> = { small: "14px", medium: "16px", large: "18px" };
    document.documentElement.style.fontSize = sizeMap[size] ?? "16px";
  };

  const applyFocusMode = (mode: string) => {
    setFocusMode(mode);
    localStorage.setItem("taos-focus-mode", mode);
    document.documentElement.classList.toggle("focus-always", mode === "always");
  };

  return (
    <section aria-label="Accessibility settings">
      <h2 className="text-lg font-semibold mb-5">Accessibility</h2>

      <div className="space-y-3">
        <Card className="p-4 flex items-center justify-between gap-3">
          <div className="flex-1 min-w-0">
            <Label htmlFor="reduce-motion" className="text-sm font-medium text-shell-text">
              Reduce motion
            </Label>
            <p className="text-xs text-shell-text-tertiary mt-0.5">Minimize animations and transitions</p>
          </div>
          <Switch
            id="reduce-motion"
            checked={reduceMotion}
            onCheckedChange={toggleReduceMotion}
            aria-label="Reduce motion"
          />
        </Card>

        <Card className="p-4 flex items-center justify-between gap-3">
          <div className="flex-1 min-w-0">
            <Label htmlFor="reduce-effects" className="text-sm font-medium text-shell-text">
              Reduce effects
            </Label>
            <p className="text-xs text-shell-text-tertiary mt-0.5">Turn off background blur and heavy shadows for smoother performance on older or low-powered devices</p>
          </div>
          <Switch
            id="reduce-effects"
            checked={reduceEffects}
            onCheckedChange={setReduceEffects}
            aria-label="Reduce effects"
          />
        </Card>

        <Card className="p-4 flex items-center justify-between gap-3">
          <div className="flex-1 min-w-0">
            <Label htmlFor="high-contrast" className="text-sm font-medium text-shell-text">
              High contrast
            </Label>
            <p className="text-xs text-shell-text-tertiary mt-0.5">Increase contrast for better visibility</p>
          </div>
          <Switch
            id="high-contrast"
            checked={highContrast}
            onCheckedChange={toggleHighContrast}
            aria-label="High contrast"
          />
        </Card>

        <Card className="p-4">
          <p className="text-sm font-medium mb-3">Font size</p>
          <div className="flex gap-2" role="group" aria-label="Font size">
            {(["small", "medium", "large"] as const).map((size) => (
              <Button
                key={size}
                variant={fontSize === size ? "secondary" : "outline"}
                size="sm"
                onClick={() => applyFontSize(size)}
                aria-pressed={fontSize === size}
              >
                {size.charAt(0).toUpperCase() + size.slice(1)}
              </Button>
            ))}
          </div>
        </Card>

        <Card className="p-4">
          <p className="text-sm font-medium mb-3">Focus indicators</p>
          <div className="flex gap-2" role="group" aria-label="Focus indicators">
            {[
              { value: "always", label: "Always visible" },
              { value: "keyboard", label: "Keyboard only" },
            ].map((opt) => (
              <Button
                key={opt.value}
                variant={focusMode === opt.value ? "secondary" : "outline"}
                size="sm"
                onClick={() => applyFocusMode(opt.value)}
                aria-pressed={focusMode === opt.value}
              >
                {opt.label}
              </Button>
            ))}
          </div>
        </Card>
      </div>
    </section>
  );
}

/* ------------------------------------------------------------------ */
/*  Desktop & Dock                                                     */
/* ------------------------------------------------------------------ */

export function DesktopDockSection() {
  const dockSize = useDockStore((s) => s.iconSize);
  const dockPosition = useDockStore((s) => s.position);
  const applyDockSize = useDockStore((s) => s.setIconSize);
  const applyDockPosition = useDockStore((s) => s.setPosition);
  const fullscreenOnLaunch = useLayoutStore((s) => s.fullscreenOnLaunch);
  const setFullscreenOnLaunch = useLayoutStore((s) => s.setFullscreenOnLaunch);

  const wallpaperId = useThemeStore((s) => s.wallpaperId);
  const wallpaperImage = useThemeStore((s) => s.wallpaperImage);
  const wallpaperFallback = useThemeStore((s) => s.wallpaperFallback);
  const wallpaperLightImage = useThemeStore((s) => s.wallpaperLightImage);
  const wallpaperLightFallback = useThemeStore((s) => s.wallpaperLightFallback);
  const scheme = useThemeStore((s) => s.scheme);
  const wallpaperFit = useThemeStore((s) => s.wallpaperFit);
  const setWallpaperFit = useThemeStore((s) => s.setWallpaperFit);
  const getWallpapers = useThemeStore((s) => s.getWallpapers);
  const [showPicker, setShowPicker] = useState(false);

  const wallpapers = getWallpapers();
  const currentWallpaper = wallpapers.find((w) => w.id === wallpaperId);
  const wallpaperLabel = currentWallpaper?.label ?? "Unknown";

  const isLight = scheme === "light";
  const thumbImage = isLight && wallpaperLightImage ? wallpaperLightImage : wallpaperImage;
  const thumbFallback = isLight && wallpaperLightFallback ? wallpaperLightFallback : wallpaperFallback;

  const thumbnailStyle: React.CSSProperties =
    currentWallpaper && currentWallpaper.kind === "animated"
      ? { background: "radial-gradient(120% 120% at 50% 46%, #2a2a2e 0%, #1d1d1f 45%, #101011 100%)" }
      : {
          backgroundImage: thumbImage,
          backgroundSize: "cover",
          backgroundPosition: "center",
          backgroundColor: thumbFallback,
        };

  return (
    <section aria-label="Desktop and dock settings">
      <h2 className="text-lg font-semibold mb-5">Desktop & Dock</h2>

      <div className="space-y-3">
        <Card className="p-4">
          <p className="text-sm font-medium mb-3">Wallpaper</p>
          <div className="flex items-center gap-3">
            <div
              className="w-12 h-8 rounded-md shrink-0 border border-white/10"
              style={thumbnailStyle}
              aria-hidden="true"
            />
            <span className="text-sm text-shell-text-secondary flex-1 min-w-0 truncate">
              {wallpaperLabel}
            </span>
            <Button
              variant="outline"
              size="sm"
              onClick={() => setShowPicker(true)}
            >
              Change…
            </Button>
          </div>
        </Card>

        <Card className="p-4">
          <p className="text-sm font-medium mb-3">Wallpaper fit</p>
          <p className="text-xs text-shell-text-tertiary mb-3">
            How the wallpaper fills the screen. Fit and center use the wallpaper fallback colour for the letterbox bars.
          </p>
          <div className="flex flex-wrap gap-2" role="group" aria-label="Wallpaper fit">
            {WALLPAPER_FIT_OPTIONS.map((fit) => (
              <Button
                key={fit}
                variant={wallpaperFit === fit ? "secondary" : "outline"}
                size="sm"
                onClick={() => setWallpaperFit(fit)}
                aria-pressed={wallpaperFit === fit}
              >
                {fit.charAt(0).toUpperCase() + fit.slice(1)}
              </Button>
            ))}
          </div>
        </Card>

        <Card className="p-4 flex items-center justify-between gap-3">
          <div className="flex-1 min-w-0">
            <Label htmlFor="fullscreen-on-launch" className="text-sm font-medium text-shell-text">
              Browser fullscreen at launch
            </Label>
            <p className="text-xs text-shell-text-tertiary mt-0.5">
              Ask the browser to go fullscreen when you click Launch taOS, and show the "Return to fullscreen" pill. When off, future launches do not request fullscreen; to leave fullscreen now, exit it in your browser (Esc or F11).
            </p>
          </div>
          <Switch
            id="fullscreen-on-launch"
            checked={fullscreenOnLaunch}
            onCheckedChange={setFullscreenOnLaunch}
            aria-label="Browser fullscreen at launch"
          />
        </Card>

        <Card className="p-4">
          <p className="text-sm font-medium mb-3">Dock icon size</p>
          <div className="flex gap-2" role="group" aria-label="Dock icon size">
            {(["small", "medium", "large"] as const).map((size) => (
              <Button
                key={size}
                variant={dockSize === size ? "secondary" : "outline"}
                size="sm"
                onClick={() => applyDockSize(size)}
                aria-pressed={dockSize === size}
              >
                {size.charAt(0).toUpperCase() + size.slice(1)}
              </Button>
            ))}
          </div>
        </Card>

        <Card className="p-4">
          <p className="text-sm font-medium mb-3">Dock position</p>
          <div className="flex gap-2" role="group" aria-label="Dock position">
            {(
              [
                { value: "bottom", label: "Bottom" },
                { value: "left", label: "Left" },
              ] as const
            ).map((opt) => (
              <Button
                key={opt.value}
                variant={dockPosition === opt.value ? "secondary" : "outline"}
                size="sm"
                onClick={() => applyDockPosition(opt.value)}
                aria-pressed={dockPosition === opt.value}
              >
                {opt.label}
              </Button>
            ))}
          </div>
        </Card>
      </div>

      {showPicker && (
        <WallpaperPicker
          open={showPicker}
          onClose={() => setShowPicker(false)}
        />
      )}
    </section>
  );
}

/* ------------------------------------------------------------------ */
/*  Main SettingsApp                                                   */
/* ------------------------------------------------------------------ */

function isSection(value: string | undefined): value is Section {
  return value != null && SECTIONS.some((s) => s.id === value);
}

export function SettingsApp({ windowId: _windowId, section: initialSection }: { windowId: string; section?: string }) {
  const [section, setSection] = useState<Section>(() =>
    isSection(initialSection) ? initialSection : "system"
  );
  const [mobileShowSection, setMobileShowSection] = useState(false);
  // Fail-closed: default to false so admin-only sections never flash for a
  // non-admin while the check is still in flight.
  const [isAdmin, setIsAdmin] = useState(false);

  useEffect(() => {
    let cancelled = false;
    fetch("/auth/status", { credentials: "include" })
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (cancelled) return;
        setIsAdmin(!!data?.user?.is_admin);
      })
      .catch(() => {
        if (cancelled) return;
        setIsAdmin(false);
      });
    return () => { cancelled = true; };
  }, []);

  // Reactive + app-standard 768px breakpoint (was a one-shot innerWidth < 640
  // read that never updated on resize/rotate).
  const isMobile = useIsMobile();

  // Performance mode is RK3588-only (#361): the section exists only when
  // hardware detection reports an RK3588 deployment. Fail-closed like
  // isAdmin — hidden until detection resolves, and hidden on other SoCs.
  const [hwClass, setHwClass] = useState<HwClass | null>(null);

  useEffect(() => {
    let cancelled = false;
    detectHwClass()
      .then((cls) => { if (!cancelled) setHwClass(cls); })
      .catch(() => { if (!cancelled) setHwClass("cpu"); });
    return () => { cancelled = true; };
  }, []);

  const visibleSections = SECTIONS.filter(
    (s) =>
      (isAdmin || !ADMIN_ONLY.has(s.id)) &&
      (s.id !== "performance" || hwClass === "rk3588"),
  );
  const sectionHidden =
    (ADMIN_ONLY.has(section) && !isAdmin) ||
    (section === "performance" && hwClass !== "rk3588");
  const effectiveSection: Section = sectionHidden ? (visibleSections[0]?.id ?? section) : section;

  const content: Record<Section, ReactNode> = {
    account: <AccountSection />,
    system: <SystemInfoSection />,
    storage: <StorageSection />,
    memory: <MemorySection />,
    backup: <BackupSection />,
    updates: <UpdatesSection />,
    advanced: <AdvancedSection />,
    shortcuts: <KeyboardShortcutsSection />,
    accessibility: <AccessibilitySection />,
    desktop: <DesktopDockSection />,
    users: <UsersSection />,
    themes: <ThemesPanel />,
    logs: <LogsSection />,
    notifications: <NotificationsPanel />,
    lock: <LockScreenPanel />,
    demo: <DemoModePanel />,
    wifi: <WifiPanel />,
    bluetooth: <BluetoothPanel />,
    offline_model: <OfflineModelPanel />,
    performance: <PerformancePanel />,
  };

  const handleSelectSection = (id: Section) => {
    setSection(id);
    setMobileShowSection(true);
  };

  const sidebarUI = (
    <nav
      className={isMobile ? "w-full overflow-y-auto" : "w-52 shrink-0 border-r border-white/5 bg-shell-surface/30 overflow-y-auto"}
      aria-label="Settings sections"
    >
      <div className="p-3 space-y-1">
        {visibleSections.map((s) => {
          const active = effectiveSection === s.id;
          const Icon = s.icon;
          return (
            <Button
              key={s.id}
              variant={active ? "secondary" : "ghost"}
              onClick={() => handleSelectSection(s.id)}
              className="w-full justify-start gap-3 h-auto py-2.5"
              aria-current={active ? "page" : undefined}
            >
              <div className={`p-1.5 rounded-lg transition-colors ${active ? "bg-sky-500/20 text-sky-400" : "bg-white/5"}`}>
                <Icon size={16} />
              </div>
              {s.label}
            </Button>
          );
        })}
      </div>
    </nav>
  );

  const contentUI = (
    <main className="flex-1 overflow-y-auto p-6">
      {isMobile && (
        <Button variant="ghost" size="sm" onClick={() => setMobileShowSection(false)} className="mb-3">
          <ChevronLeft size={14} /> Back
        </Button>
      )}
      {content[effectiveSection]}
    </main>
  );

  return (
    <div className="flex h-full bg-shell-bg-deep text-shell-text select-none">
      {isMobile ? (
        mobileShowSection ? contentUI : sidebarUI
      ) : (
        <>
          {sidebarUI}
          {contentUI}
        </>
      )}
    </div>
  );
}
