/**
 * Tests for the taOS system agent rendered as a standard AgentRow
 * with destructive actions hidden and settings wired to /api/taos-agent/*.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import React from "react";

// Stub heavy deps (same pattern as other AgentsApp tests)
vi.mock("@/hooks/use-is-mobile", () => ({ useIsMobile: () => false }));
vi.mock("@/lib/framework-api", () => ({ fetchLatestFrameworks: async () => ({}) }));
vi.mock("@/lib/models", () => ({
  fetchClusterWorkers: async () => [],
  fetchClusterWorkersDetailed: async () => ({ workers: [], failed: false }),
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
vi.mock("@/components/AgentShortcutRow", () => ({
  AgentShortcutRow: () => null,
}));
vi.mock("@/stores/process-store", () => ({
  useProcessStore: (sel: (s: { openWindow: ReturnType<typeof vi.fn> }) => unknown) =>
    sel({ openWindow: vi.fn() }),
}));
vi.mock("@/components/ui", () => ({
  Button: ({ children, onClick, className, disabled, "aria-label": ariaLabel, title, ...rest }:
    React.ButtonHTMLAttributes<HTMLButtonElement> & { children?: React.ReactNode }) => (
    <button onClick={onClick} className={className} disabled={disabled}
      aria-label={ariaLabel} title={title} {...rest}>
      {children}
    </button>
  ),
  Card: ({ children, className }: { children: React.ReactNode; className?: string }) => (
    <div className={className}>{children}</div>
  ),
  Input: (props: React.InputHTMLAttributes<HTMLInputElement>) => <input {...props} />,
  Label: ({ children }: { children: React.ReactNode }) => <label>{children}</label>,
  Tabs: ({ children, value, onValueChange }: { children: React.ReactNode; value?: string; onValueChange?: (v: string) => void }) => (
    <div data-value={value} onClick={() => {}}>{children}</div>
  ),
  TabsContent: ({ children, value }: { children: React.ReactNode; value?: string }) => (
    <div data-tab-content={value}>{children}</div>
  ),
  TabsList: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  TabsTrigger: ({ children, value, onClick }: { children: React.ReactNode; value?: string; onClick?: () => void }) => (
    <button data-tab-trigger={value} onClick={onClick}>{children}</button>
  ),
}));

import { AgentsApp } from "../AgentsApp";

// Helper: build a minimal fetch mock that includes taos-agent/config
function makeFetch(agents: unknown[], taosConfig?: object) {
  return vi.fn().mockImplementation((url: string) => {
    if (url === "/api/agents?include_guests=1") {
      return Promise.resolve({
        ok: true,
        headers: { get: () => "application/json" },
        json: () => Promise.resolve(agents),
      } as unknown as Response);
    }
    if (url === "/api/agents/archived") {
      return Promise.resolve({
        ok: true,
        headers: { get: () => "application/json" },
        json: () => Promise.resolve([]),
      } as unknown as Response);
    }
    if (url === "/api/taos-agent/config") {
      return Promise.resolve({
        ok: true,
        headers: { get: () => "application/json" },
        json: () => Promise.resolve(taosConfig ?? {
          model: "ollama/llama3",
          permitted_models: ["ollama/llama3"],
          persona: "",
          key_masked: "sk-test…key",
          framework: "opencode",
          system: true,
        }),
      } as unknown as Response);
    }
    return Promise.resolve({
      ok: false,
      headers: { get: () => "application/json" },
      json: () => Promise.resolve({}),
    } as unknown as Response);
  });
}

const MOCK_AGENT = {
  name: "agent-alpha",
  display_name: "Agent Alpha",
  host: "localhost",
  color: "#3b82f6",
  status: "running",
  vectors: 10,
  framework: "openclaw",
  paused: false,
};

const taos = () => screen.findByRole("button", { name: "taOS Agent" });

describe("AgentsApp, the taOS system agent in the list", () => {
  beforeEach(() => {
    vi.stubGlobal("fetch", makeFetch([MOCK_AGENT]));
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("is named as the system agent", async () => {
    render(<AgentsApp windowId="test" />);
    expect(await taos()).toHaveAccessibleDescription(/system agent/i);
  });

  it("is a row like the other agents", async () => {
    render(<AgentsApp windowId="test" />);
    expect((await taos()).className).toBe((await screen.findByRole("button", { name: "Agent Alpha" })).className);
  });

  it("offers only Open in its menu: no delete, no lifecycle", async () => {
    render(<AgentsApp windowId="test" />);
    fireEvent.contextMenu(await taos());
    expect(screen.getAllByRole("menuitem").map((i) => i.textContent)).toEqual(["Open"]);
  });

  it("opens the taOS agent's own page", async () => {
    render(<AgentsApp windowId="test" />);
    fireEvent.click(await taos());
    expect(await screen.findByRole("tab", { name: /shell/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /close detail panel/i })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /pause|stop|resume/i })).toBeNull();
  });
});

describe("AgentsApp — taOS agent when no deployed agents exist", () => {
  beforeEach(() => {
    vi.stubGlobal("fetch", makeFetch([]));
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("still lists the taOS agent beside the empty state", async () => {
    render(<AgentsApp windowId="test" />);
    expect(await taos()).toBeInTheDocument();
    expect(await screen.findByText("No agents of your own yet")).toBeInTheDocument();
  });
});
