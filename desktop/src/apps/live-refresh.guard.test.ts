/**
 * Guard: every controller-data app must subscribe to live OS events.
 *
 * If an app fetches /api or /v1 controller data, it must call useOsEvents
 * (or be explicitly allowlisted with a reason). This prevents fetch-once
 * regressions.
 */
import { describe, it, expect } from "vitest";
import fs from "node:fs";
import path from "node:path";

const APPS_DIR = path.resolve(__dirname);

const ALLOWLIST: Record<string, string> = {
  "BrowserApp": "Standalone browser app uses its own navigation/fetch lifecycle, not controller state refresh.",
  "CalculatorApp.tsx": "Pure local calculator; no controller data fetch.",
  "ChessApp.tsx": "Local game state only; no controller data fetch.",
  "CrosswordsApp.tsx": "Local game state only; no controller data fetch.",
  "GuidesApp.tsx": "Static/local guide content; no controller data fetch.",
  "ImageViewerApp.tsx": "Displays a passed-in image; no controller data fetch.",
  "images/EditView.tsx": "Edit actions are user-initiated mutations; ImagesApp owns library refresh via useOsEvents.",
  "ActivityApp.systemHealth.tsx": "Activity health subview has its own polling/refresh model; out of scope for this pass.",
  "ProjectsApp/AddAgentDialog.tsx": "Project dialog uses explicit user actions; out of scope for this pass.",
  "ProjectsApp/InviteAgentDialog.tsx": "Project dialog uses explicit user actions; out of scope for this pass.",
  "ProjectsApp/PendingInvites.tsx": "Project invites panel uses explicit refresh; out of scope for this pass.",
  "ProjectsApp/ProjectActivity.tsx": "Project activity view has dedicated project event model; out of scope for this pass.",
  "ProjectsApp/ProjectDecisions.tsx": "Project decisions view has dedicated project event model; out of scope for this pass.",
  "ProjectsApp/ProjectMembers.tsx": "Project members view uses explicit refresh; out of scope for this pass.",
  "ProjectsApp/ProjectTaskList.tsx": "Project task list has dedicated project task event model; out of scope for this pass.",
  "ProjectsApp/ProjectWorkspace.tsx": "Project workspace uses explicit loads/actions; out of scope for this pass.",
  "ProjectsApp/canvas/ExcalidrawBoard.tsx": "Canvas board uses explicit save/load; out of scope for this pass.",
  "SettingsApp/BackupPanel.tsx": "Settings subpanel uses explicit actions; out of scope for this pass.",
  "SettingsApp/BluetoothPanel.tsx": "Settings subpanel uses explicit actions; out of scope for this pass.",
  "SettingsApp/DemoModePanel.tsx": "Settings subpanel uses explicit actions; out of scope for this pass.",
  "SettingsApp/LockScreenPanel.tsx": "Settings subpanel uses explicit actions; out of scope for this pass.",
  "SettingsApp/MemoryStorePanel.tsx": "Settings subpanel uses explicit actions; out of scope for this pass.",
  "SettingsApp/NotificationsPanel.tsx": "Settings subpanel uses explicit actions; out of scope for this pass.",
  "SettingsApp/OfflineModelPanel.tsx": "Settings subpanel uses explicit actions; out of scope for this pass.",
  "SettingsApp/PerformancePanel.tsx": "Settings subpanel uses explicit actions; out of scope for this pass.",
  "SettingsApp/ThemesPanel.tsx": "Settings subpanel uses explicit actions; out of scope for this pass.",
  "SettingsApp/UpdatesPanel.tsx": "Settings subpanel uses explicit actions; out of scope for this pass.",
  "SettingsApp/WifiPanel.tsx": "Settings subpanel uses explicit actions; out of scope for this pass.",
  "SettingsApp/_shared.tsx": "Settings shared helpers, not a standalone controller-data app surface.",
  "BrowserApp/BrowserModeToggle.tsx": "Browser subcomponent uses explicit actions; out of scope for this pass.",
  "BrowserApp/EscalateButton.tsx": "Browser subcomponent uses explicit actions; out of scope for this pass.",
  "MessagesApp/first-chat.tsx": "Messages has dedicated message transport; out of scope for this pass.",
  "MessagesApp/index.tsx": "Messages has dedicated message transport; out of scope for this pass.",
  "StoreApp/StudiosView.tsx": "Store uses catalog-specific flows; out of scope for this pass.",
  "StoreApp/TaosAppsSection.tsx": "Store uses catalog-specific flows; out of scope for this pass.",
  "StoreApp/index.tsx": "Store uses catalog-specific flows; out of scope for this pass.",
  "StoreApp/useGatedInstall.tsx": "Store hook uses explicit actions; out of scope for this pass.",
  "agents/AgentDetailPanel.tsx": "Agents panel uses explicit refresh/actions; out of scope for this pass.",
  "agents/AgentTracesPanel.tsx": "Agents panel uses explicit refresh; out of scope for this pass.",
  "agents/AssignAgentToProjectDialog.tsx": "Dialog uses explicit actions; out of scope for this pass.",
  "agents/BaseImagesPanel.tsx": "Agents panel uses explicit actions; out of scope for this pass.",
  "agents/DeployWizard.tsx": "Wizard uses explicit actions; out of scope for this pass.",
  "agents/ImportWizard.tsx": "Wizard uses explicit actions; out of scope for this pass.",
  "agents/RegistryPanel.tsx": "Agents panel uses explicit refresh/actions; out of scope for this pass.",
  "agents/RequestsPanel.tsx": "Agents panel uses explicit refresh/actions; out of scope for this pass.",
  "agents/TaosAgentActivity.tsx": "Agent activity uses explicit refresh; out of scope for this pass.",
  "appstudio/BuildView.tsx": "Studio view uses explicit project actions; out of scope for this pass.",
  "chat/A2aBusPanel.tsx": "Chat panel uses dedicated transport; out of scope for this pass.",
  "chat/AllThreadsList.tsx": "Chat panel uses dedicated transport; out of scope for this pass.",
  "chat/ConnectWizard.tsx": "Chat wizard uses explicit actions; out of scope for this pass.",
  "chat/HelpPanel.tsx": "Chat panel static/help content; out of scope for this pass.",
  "chat/SearchPanel.tsx": "Chat panel uses explicit search actions; out of scope for this pass.",
  "chat/ThreadPanel.tsx": "Chat panel uses dedicated message transport; out of scope for this pass.",
  "codingstudio/BuildView.tsx": "Studio view uses explicit actions; out of scope for this pass.",
  "codingstudio/CodeView.tsx": "Studio view uses explicit actions; out of scope for this pass.",
  "codingstudio/PreviewView.tsx": "Studio view uses explicit actions; out of scope for this pass.",
  "decisions/requestCards.tsx": "Decision cards use explicit actions; out of scope for this pass.",
  "gamestudio/CreateView.tsx": "Studio view uses explicit actions; out of scope for this pass.",
  "officestudio/CalcView.tsx": "Studio view uses explicit actions; out of scope for this pass.",
  "officestudio/DatabaseView.tsx": "Studio view uses explicit actions; out of scope for this pass.",
  "officestudio/SlidesView.tsx": "Studio view uses explicit actions; out of scope for this pass.",
  "officestudio/WriteView.tsx": "Studio view uses explicit actions; out of scope for this pass.",
  "secrets/GitHubConnect.tsx": "Secrets subcomponent uses explicit actions; out of scope for this pass.",
  "webstudio/ShareView.tsx": "Studio view uses explicit actions; out of scope for this pass.",
  "MediaPlayerApp.tsx": "Plays passed-in media; no controller data fetch.",
  "PlaceholderApp.tsx": "Placeholder only; no controller data fetch.",
  "SandboxedAppWindow.tsx": "Sandbox host wrapper; no controller data fetch.",
  "ServiceAppWindow.tsx": "Service iframe wrapper; no controller data fetch.",
  "TaosAssistantWindow.tsx": "Chat window shell; message stream handled by chat stack.",
  "TerminalApp.tsx": "Terminal PTY stream, not REST controller state.",
  "TextEditorApp.tsx": "Local/editor buffer; file loads are explicit user actions.",
  "TodoApp.tsx": "Local todo state; no controller data fetch.",
  "WeatherApp.tsx": "Weather fetch is user/location driven with explicit refresh; no controller-owned live domain event.",
  "WordleApp.tsx": "Local game state only; no controller data fetch.",
  "HubApp": "Hub content uses its own content source/refresh model.",
  "MailApp": "Mail app uses dedicated mail sync model.",
  "MessagesApp": "Messages/chat has its own real-time message transport.",
  "StoreApp": "Store uses catalog-specific flows; not part of this controller-state refresh pass.",
  "ActivityApp.tsx": "Activity has its own streaming/log refresh model; not in this task's named controller-state surfaces.",
  "ActivityApp.aiStack.tsx": "Activity subview uses its own refresh model; not in this task's named controller-state surfaces.",
  "AgentMessagesPanel.tsx": "Agent messages use dedicated message transport/polling; out of scope for this pass.",
  "AssistantStudioApp.tsx": "Assistant Studio uses its own save flows; live refresh not part of this task's named surfaces.",
  "ClusterApp.tsx": "Cluster has dedicated cluster status flows; out of scope for this pass.",
  "ClusterApp.benchmarks.tsx": "Benchmark subview uses explicit runs; out of scope for this pass.",
  "DesignStudioApp.tsx": "Design studio uses explicit project loads; out of scope for this pass.",
  "FeedbackApp.tsx": "Feedback submission/read flow is explicit; out of scope for this pass.",
  "FilesApp.tsx": "File browser uses explicit navigation/refresh; out of scope for this pass.",
  "MCPApp.tsx": "MCP config surface not in this task's named surfaces.",
  "ModelsApp.tsx": "Models surface not in this task's named surfaces.",
  "MusicStudioApp.tsx": "Studio app uses explicit project loads; out of scope for this pass.",
  "NotesApp.tsx": "Notes uses explicit loads/saves; out of scope for this pass.",
  "ObservatoryApp.tsx": "Observatory has dedicated telemetry polling/streams; out of scope for this pass.",
  "ProvidersApp.tsx": "Providers config surface not in this task's named surfaces.",
  "TasksApp.tsx": "Tasks already has project/task event wiring elsewhere; excluded from this pass's named surfaces.",
  "VideoStudioApp.tsx": "Studio app uses explicit project loads; out of scope for this pass.",
  "WebStudioApp.tsx": "Studio app uses explicit project loads; out of scope for this pass.",
  "XApp.tsx": "X app uses dedicated integration flows; out of scope for this pass.",
};

function isAppSource(file: string): boolean {
  return file.endsWith(".tsx") && !file.includes(".test.") && !file.includes(".stories.");
}

function walk(dir: string): string[] {
  const out: string[] = [];
  for (const ent of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, ent.name);
    if (ent.isDirectory()) {
      out.push(...walk(full));
      continue;
    }
    out.push(full);
  }
  return out;
}

function fetchesControllerData(src: string): boolean {
  // Direct fetch("/api/...") / fetch('/v1/...') / fetch(`/api/...`)
  if (/\bfetch\(\s*["'`]\/(api|v1)\//.test(src)) return true;
  // Helper calls like apiFetch("/api/...") or request("/api/...")
  if (/\b(?:apiFetch|apiGet|apiPost|apiPut|apiDelete|requestJson|fetchJson)\s*(?:<[^>]*>)?\(\s*["'`]\/(api|v1)\//.test(src)) return true;
  // URL constants/args containing controller paths used by fetch helpers.
  if (/\bfetch\(/.test(src) && /["'`]\/(api|v1)\//.test(src)) return true;
  return false;
}

describe("live refresh guard", () => {
  it("apps fetching controller data use useOsEvents or are allowlisted", () => {
    const files = walk(APPS_DIR).filter((f) => isAppSource(path.basename(f)));
    const offenders: string[] = [];

    for (const file of files) {
      const base = path.basename(file);
      const rel = path.relative(APPS_DIR, file);
      const src = fs.readFileSync(file, "utf8");
      if (!fetchesControllerData(src)) continue;

      const hasOsEvents = src.includes("useOsEvents(");
      const topDir = rel.split(path.sep)[0];
      const allowed = Object.prototype.hasOwnProperty.call(ALLOWLIST, base)
        || Object.prototype.hasOwnProperty.call(ALLOWLIST, rel)
        || Object.prototype.hasOwnProperty.call(ALLOWLIST, topDir)
        || Object.prototype.hasOwnProperty.call(ALLOWLIST, base.replace(/\.tsx$/, ""))
        || Object.prototype.hasOwnProperty.call(ALLOWLIST, topDir.charAt(0).toUpperCase() + topDir.slice(1) + "App");
      if (!hasOsEvents && !allowed) {
        offenders.push(rel);
      }
    }

    expect(offenders).toEqual([]);
  });

  it("allowlist entries have reasons", () => {
    for (const [name, reason] of Object.entries(ALLOWLIST)) {
      expect(name.length).toBeGreaterThan(0);
      expect(reason.trim().length).toBeGreaterThan(10);
    }
  });
});
