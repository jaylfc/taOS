import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import React from "react";

// tsk-yfoaf3 (#133): the Agents app shows and edits an agent's DECLARED
// permissions (recorded, not enforced). The Permissions tab reads the grants
// off the agent record and writes them back through
// PUT /api/agents/{name}/declared-permissions.

vi.mock("@/hooks/use-is-mobile", () => ({ useIsMobile: () => false }));
vi.mock("@/lib/framework-api", () => ({ fetchLatestFrameworks: async () => ({}) }));
vi.mock("@/lib/models", () => ({
  fetchClusterWorkers: async () => [],
  workersToAggregated: () => [],
  HOST_BADGE_CLASS: "",
  CLOUD_PROVIDER_TYPES: [],
}));
vi.mock("@/lib/cluster", () => ({
  availableKvQuantOptions: () => ({ k: ["fp16"], v: ["fp16"], boundary: false, flat: ["fp16"] }),
}));
vi.mock("@/lib/agent-emoji", () => ({ resolveAgentEmoji: () => "🤖" }));
vi.mock("@/components/EmojiPicker", () => ({ EmojiPickerField: () => null }));
vi.mock("@/components/ModelPickerFlow", () => ({ ModelPickerFlow: () => null }));
vi.mock("@/components/ModelPickerModal", () => ({ ModelPickerModal: () => null }));
vi.mock("@/components/persona-picker/PersonaPicker", () => ({ PersonaPicker: () => null }));
vi.mock("@/lib/slug", () => ({
  slugifyClient: (s: string) => s,
  isValidSlug: () => true,
  SLUG_REGEX: /^[a-z0-9][a-z0-9-]{0,62}$/,
}));
vi.mock("@/components/MigrationBanner", () => ({ MigrationBanner: () => null }));
vi.mock("@/components/agent-settings/PersonaTab", () => ({ PersonaTab: () => null }));
vi.mock("@/components/agent-settings/MemoryTab", () => ({ MemoryTab: () => null }));
vi.mock("@/components/agent-settings/FrameworkTab", () => ({ FrameworkTab: () => null }));
vi.mock("../AgentSkillsPanel", () => ({ AgentSkillsPanel: () => null }));
vi.mock("../AgentMessagesPanel", () => ({ AgentMessagesPanel: () => null }));
vi.mock("@/components/AgentTracesPanel", () => ({ AgentTracesPanel: () => null }));
vi.mock("@/components/ui", () => ({
  Button: ({ children, onClick, className, ...rest }: React.ButtonHTMLAttributes<HTMLButtonElement> & { children?: React.ReactNode }) => (
    <button onClick={onClick} className={className} {...rest}>{children}</button>
  ),
  Card: ({ children, className }: { children: React.ReactNode; className?: string }) => (
    <div className={className}>{children}</div>
  ),
  Input: (props: React.InputHTMLAttributes<HTMLInputElement>) => <input {...props} />,
  Label: ({ children }: { children: React.ReactNode }) => <label>{children}</label>,
  Tabs: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  TabsContent: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  TabsList: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  TabsTrigger: ({ children }: { children: React.ReactNode }) => <button>{children}</button>,
}));
vi.mock("@/stores/process-store", () => ({
  useProcessStore: (sel: (s: { openWindow: ReturnType<typeof vi.fn> }) => unknown) =>
    sel({ openWindow: vi.fn() }),
}));
vi.mock("@/components/AgentShortcutRow", () => ({
  AgentShortcutRow: ({ agentId }: { agentId: string }) => (
    <div data-testid={`shortcut-row-${agentId}`} />
  ),
}));

import { AgentsApp } from "../AgentsApp";

const AGENT_WITH_PERMS = {
  name: "agent-alpha",
  display_name: "Agent Alpha",
  host: "localhost",
  color: "#3b82f6",
  status: "running",
  vectors: 10,
  framework: "openclaw",
  permissions: {
    filesystem: "read",
    network: "allowlist",
    network_allowlist: ["example.com"],
    clipboard: "no",
    camera: "no",
    audio: "yes",
  },
};

function makeFetch(putBodies: Array<Record<string, unknown>>) {
  return vi.fn().mockImplementation((url: string, init?: RequestInit) => {
    const method = (init?.method ?? "GET").toUpperCase();
    if (method === "GET" && url === "/api/agents") {
      return Promise.resolve({
        ok: true,
        headers: { get: () => "application/json" },
        json: () => Promise.resolve([AGENT_WITH_PERMS]),
      } as unknown as Response);
    }
    if (method === "GET" && url === "/api/agents/archived") {
      return Promise.resolve({
        ok: true,
        headers: { get: () => "application/json" },
        json: () => Promise.resolve([]),
      } as unknown as Response);
    }
    if (method === "PUT" && url === "/api/agents/agent-alpha/declared-permissions") {
      putBodies.push(JSON.parse(String(init?.body ?? "{}")));
      return Promise.resolve({
        ok: true,
        headers: { get: () => "application/json" },
        json: () => Promise.resolve({ status: "updated", name: "agent-alpha" }),
      } as unknown as Response);
    }
    return Promise.resolve({
      ok: false,
      headers: { get: () => "application/json" },
      json: () => Promise.resolve({}),
    } as unknown as Response);
  });
}

describe("AgentsApp: declared permissions tab (tsk-yfoaf3)", () => {
  let putBodies: Array<Record<string, unknown>>;

  beforeEach(() => {
    putBodies = [];
    vi.stubGlobal("fetch", makeFetch(putBodies));
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  async function openPermissionsTab() {
    render(<AgentsApp windowId="test" />);
    const logsBtn = await screen.findByRole("button", { name: /view logs for agent-alpha/i });
    fireEvent.click(logsBtn);
    const permTab = await screen.findByRole("button", { name: /^permissions$/i });
    fireEvent.click(permTab);
  }

  it("shows the agent's declared permissions", async () => {
    await openPermissionsTab();
    expect(await screen.findByText(/filesystem/i)).toBeInTheDocument();
    expect(screen.getByText(/read/i)).toBeInTheDocument();
    expect(screen.getByText(/network/i)).toBeInTheDocument();
    expect(screen.getByText(/allowlist/i)).toBeInTheDocument();
    // The allowlist is an input whose VALUE carries the entries (not text).
    const allowlistInput = screen.getByLabelText(/network allowlist/i);
    expect(allowlistInput).toHaveValue("example.com");
  });

  it("edits a grant and PUTs the full declaration", async () => {
    await openPermissionsTab();
    const fsSelect = await screen.findByLabelText(/filesystem/i);
    fireEvent.change(fsSelect, { target: { value: "write" } });
    const saveBtn = await screen.findByRole("button", { name: /save permissions/i });
    fireEvent.click(saveBtn);
    await waitFor(() => expect(putBodies.length).toBe(1));
    expect(putBodies[0]).toMatchObject({ filesystem: "write", network: "allowlist" });
    expect(putBodies[0].network_allowlist).toEqual(["example.com"]);
  });
});