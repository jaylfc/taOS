import { useState, useEffect, type ReactNode } from "react";
import {
  HardDrive,
  Download,
  RefreshCw,
  Code,
  Info,
  ChevronLeft,
  Brain,
  Keyboard,
  Accessibility,
  Monitor,
  Users,
  Palette,
  UserCircle,
  ScrollText,
  Bell,
  Lock,
  Presentation,
  Wifi,
  Bluetooth,
  Cpu,
  Gauge,
} from "lucide-react";
import { Button } from "@/components/ui";
import { useIsMobile } from "@/hooks/use-is-mobile";
import { ThemesPanel } from "@/apps/SettingsApp/ThemesPanel";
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
import { BackupSection } from "@/apps/SettingsApp/BackupPanel";
import { SystemInfoSection } from "@/apps/SettingsApp/SystemInfoSection";
import { StorageSection } from "@/apps/SettingsApp/StorageSection";
import { MemorySection } from "@/apps/SettingsApp/MemorySection";
import { AdvancedSection } from "@/apps/SettingsApp/AdvancedSection";
import { KeyboardShortcutsSection } from "@/apps/SettingsApp/KeyboardShortcutsSection";
import { AccessibilitySection } from "@/apps/SettingsApp/AccessibilitySection";
import { DesktopDockSection } from "@/apps/SettingsApp/DesktopDockSection";

export { DesktopDockSection };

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
  { id: "backup", label: "Back up settings", icon: Download },
  { id: "updates", label: "Updates", icon: RefreshCw },
  { id: "advanced", label: "Advanced", icon: Code },
  { id: "shortcuts", label: "Keyboard Shortcuts", icon: Keyboard },
  { id: "accessibility", label: "Accessibility", icon: Accessibility },
  { id: "desktop", label: "Desktop & Dock", icon: Monitor },
  { id: "users", label: "Users", icon: Users },
  { id: "themes", label: "Appearance", icon: Palette },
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
