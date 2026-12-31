/** Every page and every setting of Settings, in the order and words of the
 *  native app. The side list, the search and links from elsewhere all read this;
 *  it never mounts a page. */
import {
  Accessibility, AppWindow, Bell, Brain, Code, Cpu, Download, Gauge, HardDrive, Info, Keyboard, Lock, Palette,
  PanelBottom, Presentation, RefreshCw, ScrollText, Server, UserCircle, Users, Wifi, type LucideIcon,
} from "lucide-react";

export type PageId =
  | "appearance" | "dock" | "desktop" | "lock" | "shortcuts" | "accessibility"
  | "notifications"
  | "network" | "controller"
  | "storage" | "performance" | "offline_model" | "updates" | "about"
  | "account" | "users"
  | "memory" | "backup"
  | "logs" | "demo" | "advanced";

export interface PageEntry {
  id: PageId;
  title: string;
  group: string;
  icon: LucideIcon;
  /** Only an administrator can open it (GHSA-47g9: the server refuses others too). */
  admin?: boolean;
  /** Its groups stand in two columns when the window is very wide. */
  wide?: boolean;
  words: string;
}

export interface SettingEntry {
  id: string;
  page: PageId;
  title: string;
  /** What somebody may type instead of the title. */
  words: string;
  /** On a page for everybody, but only shown to an administrator. */
  admin?: boolean;
}

export const PAGES: PageEntry[] = [
  { id: "appearance", title: "Appearance", group: "This desktop", icon: Palette, words: "theme look colour color dark light background" },
  { id: "dock", title: "Dock", group: "This desktop", icon: PanelBottom, words: "launcher taskbar icons" },
  { id: "desktop", title: "Desktop and windows", group: "This desktop", icon: AppWindow, words: "window glass classic style" },
  { id: "lock", title: "Lock and screen", group: "This desktop", icon: Lock, words: "lock screen unlock password secure" },
  { id: "shortcuts", title: "Keyboard shortcuts", group: "This desktop", icon: Keyboard, words: "hotkeys keys bindings" },
  { id: "accessibility", title: "Accessibility", group: "This desktop", icon: Accessibility, words: "a11y easier to see zoom" },
  { id: "notifications", title: "Notifications", group: "Alerts", icon: Bell, wide: true, words: "alerts banners pop-ups popup toasts" },
  { id: "network", title: "Network and Bluetooth", group: "Connections", icon: Wifi, admin: true, wide: true, words: "wifi internet wireless" },
  { id: "controller", title: "Controller", group: "Connections", icon: Server, admin: true, words: "main controller server address" },
  { id: "storage", title: "Storage", group: "This computer", icon: HardDrive, admin: true, words: "disk drive space full" },
  { id: "performance", title: "Performance", group: "This computer", icon: Gauge, admin: true, words: "speed clocks power rk3588 governor" },
  { id: "offline_model", title: "Offline model", group: "This computer", icon: Cpu, admin: true, words: "local ai no internet on-device" },
  { id: "updates", title: "Software update", group: "This computer", icon: RefreshCw, admin: true, wide: true, words: "updates upgrade new version release" },
  { id: "about", title: "About", group: "This computer", icon: Info, admin: true, words: "system info device hardware" },
  { id: "account", title: "Account", group: "People", icon: UserCircle, wide: true, words: "accounts sign in login profile" },
  { id: "users", title: "Users", group: "People", icon: Users, wide: true, words: "people family team members" },
  { id: "memory", title: "Memory", group: "Your data", icon: Brain, admin: true, wide: true, words: "remember history privacy taosmd" },
  { id: "backup", title: "Back up settings", group: "Your data", icon: Download, admin: true, words: "backup restore export copy" },
  { id: "logs", title: "Logs", group: "More", icon: ScrollText, admin: true, words: "errors crashes debug problems" },
  { id: "demo", title: "Demo mode", group: "More", icon: Presentation, admin: true, words: "presentation showcase" },
  { id: "advanced", title: "Advanced", group: "More", icon: Code, admin: true, words: "expert developer" },
];

export const SETTINGS: SettingEntry[] = [
  { id: "appearance.mode", page: "appearance", title: "Light or dark", words: "mode theme night day follow the day auto automatic" },
  { id: "appearance.wallpaper", page: "appearance", title: "Wallpaper", words: "background picture image photo" },
  { id: "appearance.lockPicture", page: "appearance", title: "Lock screen picture", words: "lock wallpaper background taos name same desktop" },
  { id: "appearance.fit", page: "appearance", title: "Wallpaper fit", words: "background stretch tile center centre fill" },
  { id: "appearance.theme", page: "appearance", title: "Palette", words: "colours colors theme palette accent graphite ice warm mono" },
  { id: "appearance.reduceMotion", page: "appearance", title: "Reduce motion", words: "animations animation transitions" },
  { id: "appearance.indicators", page: "appearance", title: "App type indicators", words: "badges outlines icons" },
  { id: "appearance.more", page: "appearance", title: "Theme", words: "skins design preview indigo" },
  { id: "dock.size", page: "dock", title: "Icon size", words: "big small large icons" },
  { id: "dock.position", page: "dock", title: "Position on screen", words: "edge side left bottom" },
  { id: "desktop.look", page: "desktop", title: "Look", words: "glass classic style" },
  { id: "desktop.frame", page: "desktop", title: "Window frame", words: "islands glass title bar border" },
  { id: "desktop.hide", page: "desktop", title: "Hide inactive window buttons", words: "islands close minimise" },
  { id: "desktop.fullscreen", page: "desktop", title: "Browser fullscreen at launch", words: "full screen start" },
  { id: "lock.method", page: "lock", title: "Unlock method", words: "swipe pin password pattern lock screen" },
  { id: "shortcuts.list", page: "shortcuts", title: "All shortcuts", words: "hotkeys keys bindings keyboard" },
  { id: "shortcuts.lock", page: "shortcuts", title: "Keyboard lock", words: "capture fullscreen keys" },
  { id: "accessibility.reduceMotion", page: "accessibility", title: "Reduce motion", words: "animations animation transitions" },
  { id: "accessibility.effects", page: "accessibility", title: "Reduce effects", words: "blur shadows slow faster performance" },
  { id: "accessibility.contrast", page: "accessibility", title: "High contrast", words: "see better visibility" },
  { id: "accessibility.font", page: "accessibility", title: "Font size", words: "text bigger smaller zoom scale" },
  { id: "accessibility.focus", page: "accessibility", title: "Focus indicators", words: "keyboard outline ring" },
  { id: "notifications.dnd", page: "notifications", title: "Do Not Disturb", words: "dnd quiet silence mute focus hours night" },
  { id: "notifications.kinds", page: "notifications", title: "What may notify you", words: "banner alert workers apps tasks mute centre center push" },
  { id: "network.wifi", page: "network", title: "Wi-Fi", words: "wifi internet wireless network join password" },
  { id: "network.bluetooth", page: "network", title: "Bluetooth", words: "headphones mouse keyboard devices pair" },
  { id: "controller.address", page: "controller", title: "Local address", words: "url link hostname connect ip" },
  { id: "controller.restart", page: "controller", title: "Restart taOS", words: "reboot server reload" },
  { id: "storage.used", page: "storage", title: "Storage used", words: "disk drive space models data full" },
  { id: "performance.mode", page: "performance", title: "Performance mode", words: "speed fast clocks npu power rk3588" },
  { id: "offline.model", page: "offline_model", title: "Offline model", words: "local ai licence license download" },
  { id: "updates.version", page: "updates", title: "Installed version", words: "current release software check install" },
  { id: "updates.auto", page: "updates", title: "Check for updates automatically", words: "auto update hourly" },
  { id: "updates.ping", page: "updates", title: "Anonymous install ping", words: "telemetry privacy statistics count" },
  { id: "updates.channel", page: "updates", title: "Release channel", words: "beta stable branch dev preview" },
  { id: "updates.rebuild", page: "updates", title: "Rebuild the desktop", words: "frontend stale repair" },
  { id: "updates.apps", page: "updates", title: "Optional apps", words: "app versions installed" },
  { id: "about.version", page: "about", title: "taOS version", words: "release number" },
  { id: "about.cpu", page: "about", title: "Processor", words: "cpu cores chip" },
  { id: "about.gpu", page: "about", title: "Graphics card", words: "gpu video vram" },
  { id: "about.npu", page: "about", title: "AI processor", words: "npu accelerator tops" },
  { id: "about.ram", page: "about", title: "Memory (RAM)", words: "ram" },
  { id: "about.disk", page: "about", title: "Disk", words: "drive ssd size" },
  { id: "about.os", page: "about", title: "Operating system", words: "os linux debian" },
  { id: "account.pin", page: "account", title: "PIN sign-in", words: "code digits touchscreen login" },
  { id: "account.country", page: "account", title: "Country", words: "region location licences licenses" },
  { id: "account.taos", page: "account", title: "taOS account", words: "cloud taosgo username sign in register subscription connect" },
  { id: "account.devices", page: "account", title: "Signed-in devices", words: "phone sign out remove paired sessions" },
  { id: "users.profile", page: "users", title: "Your name and email", words: "profile full name username" },
  { id: "users.password", page: "users", title: "Change password", words: "security login" },
  { id: "users.stay", page: "users", title: "Stay signed in", words: "auto login remember me automatic" },
  { id: "users.people", page: "users", title: "People", words: "add user invite remove reset password team family", admin: true },
  { id: "memory.capture", page: "memory", title: "What is remembered", words: "capture conversations notes files searches privacy" },
  { id: "memory.server", page: "memory", title: "Memory server", words: "taosmd url address remote" },
  { id: "memory.stored", page: "memory", title: "Stored memories", words: "chunks count total" },
  { id: "memory.store", page: "memory", title: "Memory store", words: "convert vectors conversion" },
  { id: "backup.create", page: "backup", title: "Back up settings", words: "backup archive download save" },
  { id: "backup.export", page: "backup", title: "Export configuration bundle", words: "json download" },
  { id: "backup.restore", page: "backup", title: "Restore from backup", words: "upload recover" },
  { id: "logs.view", page: "logs", title: "Captured errors", words: "crash debug live tail controller system" },
  { id: "demo.mode", page: "demo", title: "Demo mode", words: "scripted agents presentation" },
  { id: "advanced.providers", page: "advanced", title: "Model providers", words: "llm api keys embeddings openai" },
  { id: "advanced.config", page: "advanced", title: "Server configuration file", words: "config yaml" },
];

/** Section names used by links from before the pages were put in order. */
const OLD_NAMES: Record<string, PageId> = { system: "about", wifi: "network", bluetooth: "network", themes: "appearance" };

export function pageFor(section: string | undefined): PageId | undefined {
  if (!section) return undefined;
  // own names only: a link may say "toString"
  if (Object.prototype.hasOwnProperty.call(OLD_NAMES, section)) return OLD_NAMES[section];
  return PAGES.find((p) => p.id === section)?.id;
}

export interface Hit {
  key: string;
  page: PageEntry;
  title: string;
  /** The setting to go to; without one the hit is the page itself. */
  setting?: string;
}

const flat = (text: string) => text.toLowerCase().replace(/wi-fi/g, "wifi wi-fi");

/** As the native app: every word must be found, best in the title, then in the
 *  other words; a setting comes before its page when both fit equally well. */
export function search(query: string, pages: PageEntry[], admin: boolean): Hit[] {
  const asked = query.toLowerCase().trim().split(/\s+/).filter(Boolean);
  if (asked.length === 0) return [];
  const score = (title: string, rest: string) => {
    const t = flat(title);
    const others = flat(rest).split(/[\s-]+/);
    let total = 0;
    for (const word of asked) {
      if (t.split(/[\s(]+/).some((w) => w.startsWith(word))) total += 100;
      else if (t.includes(word)) total += 60;
      else if (others.some((w) => w.startsWith(word)) || (word.includes("-") && flat(rest).includes(word))) total += 20;
      else return -1;
    }
    return total;
  };
  const hits: (Hit & { score: number })[] = [];
  for (const page of pages) {
    const s = score(page.title, page.words);
    if (s >= 0) hits.push({ key: page.id, page, title: page.title, score: s - 1 });
  }
  for (const setting of SETTINGS) {
    const page = pages.find((p) => p.id === setting.page);
    if (!page || (setting.admin && !admin)) continue;
    const s = score(setting.title, `${setting.words} ${page.title}`);
    if (s >= 0) hits.push({ key: setting.id, page, title: setting.title, setting: setting.id, score: s });
  }
  return hits.sort((a, b) => b.score - a.score);
}
