import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { ChevronLeft } from "lucide-react";
import { PillButton, useCompact } from "@/components/look";
import { detectHwClass, type HwClass } from "@/lib/hw-detect";
import { useThemeStore } from "@/stores/theme-store";
import { cn } from "@/lib/utils";
import { PAGES, pageFor, type PageId } from "@/apps/SettingsApp/catalogue";
import { Loading, Problem, TargetContext, type Target } from "@/apps/SettingsApp/parts";
import { SettingsNav } from "@/apps/SettingsApp/SettingsNav";
import { AboutSection } from "@/apps/SettingsApp/AboutSection";
import { AccessibilitySection } from "@/apps/SettingsApp/AccessibilitySection";
import { AccountSection } from "@/apps/SettingsApp/AccountPanel";
import { AdvancedSection } from "@/apps/SettingsApp/AdvancedSection";
import { BackupSection } from "@/apps/SettingsApp/BackupPanel";
import { BluetoothPanel } from "@/apps/SettingsApp/BluetoothPanel";
import { ControllerSection } from "@/apps/SettingsApp/ControllerSection";
import { DemoModePanel } from "@/apps/SettingsApp/DemoModePanel";
import { DesktopSection } from "@/apps/SettingsApp/DesktopSection";
import { DockSection } from "@/apps/SettingsApp/DockSection";
import { KeyboardShortcutsSection } from "@/apps/SettingsApp/KeyboardShortcutsSection";
import { LockScreenPanel } from "@/apps/SettingsApp/LockScreenPanel";
import { LogsSection } from "@/apps/SettingsApp/LogsPanel";
import { MemorySection } from "@/apps/SettingsApp/MemorySection";
import { NotificationsPanel } from "@/apps/SettingsApp/NotificationsPanel";
import { OfflineModelLink } from "@/apps/SettingsApp/OfflineModelLink";
import { PerformancePanel } from "@/apps/SettingsApp/PerformancePanel";
import { StorageSection } from "@/apps/SettingsApp/StorageSection";
import { ThemesPanel } from "@/apps/SettingsApp/ThemesPanel";
import { UpdatesSection } from "@/apps/SettingsApp/UpdatesPanel";
import { UsersSection } from "@/apps/SettingsApp/UsersPanel";
import { WifiPanel } from "@/apps/SettingsApp/WifiPanel";

const CONTENT: Record<PageId, (windowId: string) => ReactNode> = {
  appearance: () => <ThemesPanel />,
  dock: () => <DockSection />,
  desktop: () => <DesktopSection />,
  lock: () => <LockScreenPanel />,
  shortcuts: () => <KeyboardShortcutsSection />,
  accessibility: () => <AccessibilitySection />,
  notifications: () => <NotificationsPanel />,
  network: () => <><WifiPanel /><BluetoothPanel /></>,
  controller: () => <ControllerSection />,
  storage: () => <StorageSection />,
  performance: () => <PerformancePanel />,
  offline_model: (windowId) => <OfflineModelLink windowId={windowId} />,
  updates: () => <UpdatesSection />,
  about: () => <AboutSection />,
  account: () => <AccountSection />,
  users: () => <UsersSection />,
  memory: () => <MemorySection />,
  backup: () => <BackupSection />,
  logs: () => <LogsSection />,
  demo: () => <DemoModePanel />,
  advanced: () => <AdvancedSection />,
};

export function SettingsApp({ windowId, section }: { windowId: string; section?: string }) {
  const root = useRef<HTMLDivElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const scroller = useRef<HTMLElement>(null);
  const compact = useCompact(root);
  const colorScheme = useThemeStore((s) => s.scheme);
  const [page, setPage] = useState<PageId>(() => pageFor(section) ?? "appearance");
  // On a phone the list comes first, unless a link asked for a page.
  const [showPage, setShowPage] = useState(() => pageFor(section) !== undefined);
  const [cameBack, setCameBack] = useState<PageId | null>(null);
  const [target, setTarget] = useState<Target | null>(null);
  const [query, setQuery] = useState("");

  // Fail closed: until the answer is "administrator", their pages stay hidden.
  const [rights, setRights] = useState<"loading" | "failed" | "admin" | "member">("loading");
  const asked = useRef(0);
  const readRights = useCallback(async () => {
    const mine = ++asked.current;
    setRights("loading");
    let next: typeof rights = "failed";
    try {
      const res = await fetch("/auth/status", { credentials: "include" });
      if (res.ok) next = (await res.json())?.user?.is_admin ? "admin" : "member";
    } catch { /* told in the list and on the page */ }
    if (mine === asked.current) setRights(next);
  }, []);
  useEffect(() => {
    void readRights();
    return () => { asked.current += 1; };
  }, [readRights]);
  const admin = rights === "admin";

  // Performance mode exists on RK3588 only; hidden until that is known.
  const [hwClass, setHwClass] = useState<HwClass | null>(null);
  useEffect(() => {
    let gone = false;
    detectHwClass()
      .then((cls) => { if (!gone) setHwClass(cls); })
      .catch(() => { if (!gone) setHwClass("cpu"); });
    return () => { gone = true; };
  }, []);

  const pages = PAGES.filter((p) => (admin || !p.admin) && (p.id !== "performance" || hwClass === "rk3588"));
  const entry = PAGES.find((p) => p.id === page)!;

  const open = (id: PageId, setting?: string) => {
    setPage(id);
    setShowPage(true);
    setTarget(setting ? { id: setting, taken: false } : null);
    if (scroller.current) scroller.current.scrollTop = 0;
  };
  const back = () => {
    setCameBack(page);
    setShowPage(false);
    setTarget(null);
  };

  const onPhonePage = compact && showPage;
  // the row that was pressed is gone: the page's title takes over the focus,
  // unless a searched setting has already taken it (its effect runs first)
  useEffect(() => {
    if (onPhonePage && !target?.taken) heading.current?.focus({ preventScroll: true });
  }, [onPhonePage]);

  const body = () => {
    if (entry.admin && rights === "loading") return <Loading />;
    if (entry.admin && rights === "failed") {
      return <Problem onRetry={() => void readRights()}>Could not check who is signed in, so this page stays closed.</Problem>;
    }
    if (entry.admin && !admin) {
      return <p className="m-0 text-sm text-shell-text/70">Only an administrator can open this page.</p>;
    }
    if (page === "performance" && hwClass === null) return <Loading />;
    if (page === "performance" && hwClass !== "rk3588") {
      return <p className="m-0 text-sm text-shell-text/70">Performance mode is only there on devices with an RK3588 chip.</p>;
    }
    return CONTENT[page](windowId);
  };

  return (
    <div
      ref={root}
      className="flex h-full min-h-0 bg-shell-bg text-shell-text"
      // the browser's own parts too: clock icon, list of a select, scrollbars
      style={{ colorScheme }}
      onKeyDown={(e) => {
        if (e.key === "Escape" && onPhonePage && !e.defaultPrevented) back();
      }}
    >
      {(!compact || !showPage) && (
        <SettingsNav pages={pages} admin={admin} current={compact ? null : page} phone={compact} query={query} onQuery={setQuery}
          onOpen={open} rightsFailed={rights === "failed"} onRetryRights={() => void readRights()} focusPage={compact ? cameBack : null} />
      )}
      {(!compact || showPage) && (
        <main ref={scroller} className="@container min-w-0 flex-1 overflow-y-auto">
          <div className={cn("mx-auto w-full max-w-[748px]", entry.wide && "@[1500px]:max-w-[1500px]", compact ? "px-4 pb-10 pt-2" : "px-6 pb-12 pt-10")}>
            {compact && (
              <PillButton icon={ChevronLeft} accessibleName="Back to Settings" onClick={back} className="mb-3 h-11">Settings</PillButton>
            )}
            <h2 ref={heading} tabIndex={-1} className="m-0 mb-5 text-2xl font-bold tracking-tight outline-none">{entry.title}</h2>
            <TargetContext.Provider value={target}>
              <div key={page} className={cn(entry.wide && "@[1500px]:columns-2 @[1500px]:gap-12")}>{body()}</div>
            </TargetContext.Provider>
          </div>
        </main>
      )}
    </div>
  );
}
