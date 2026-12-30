import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, waitFor, act } from "@testing-library/react";
import React from "react";

// tsk-g4ad2b (#2094): the Agents app must reflect agent status/membership
// changes live via the OS event stream, the way NotificationsApp and
// DecisionsApp already do. The SSE frame carries only {kind, id, ts}, so the
// consumer re-fetches /api/agents when an agent event lands and updates the
// list in place -- no remount.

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
import { resetOsEventsState } from "@/hooks/use-os-events";

// --- Mock EventSource (mirrors use-os-events.test.ts) ---------------------
interface MockEventSource {
  url: string;
  onopen: (() => void) | null;
  onmessage: ((e: MessageEvent) => void) | null;
  onerror: ((e: Event) => void) | null;
  close: ReturnType<typeof vi.fn>;
  readyState: number;
  _fire: (data: unknown) => void;
}

let lastEs: MockEventSource | null = null;
const allEs: MockEventSource[] = [];

const MockEventSourceCtor = vi.fn().mockImplementation(function (this: any, url: string) {
  this.url = url;
  this.onopen = null;
  this.onmessage = null;
  this.onerror = null;
  this.close = vi.fn();
  this.readyState = 0;
  this._fire = (data: unknown) => {
    (this as MockEventSource).onmessage?.({ data: JSON.stringify(data) } as MessageEvent);
  };
  lastEs = this as MockEventSource;
  allEs.push(this as MockEventSource);
});
Object.assign(MockEventSourceCtor, { CONNECTING: 0, OPEN: 1, CLOSED: 2 });

// --- fetch mock whose /api/agents payload can change between calls --------
let agentStatuses: Array<Record<string, unknown>> = [];
let agentsCalls = 0;

function makeFetch() {
  return vi.fn().mockImplementation((url: string, init?: RequestInit) => {
    const method = (init?.method ?? "GET").toUpperCase();
    if (method === "GET" && url === "/api/agents?include_guests=1") {
      agentsCalls += 1;
      return Promise.resolve({
        ok: true,
        headers: { get: () => "application/json" },
        json: () => Promise.resolve(agentStatuses.map((a) => ({ ...a }))),
      } as unknown as Response);
    }
    if (method === "GET" && url === "/api/agents/archived") {
      return Promise.resolve({
        ok: true,
        headers: { get: () => "application/json" },
        json: () => Promise.resolve([]),
      } as unknown as Response);
    }
    return Promise.resolve({
      ok: false,
      headers: { get: () => "application/json" },
      json: () => Promise.resolve({}),
    } as unknown as Response);
  });
}

async function flush() {
  await act(async () => {
    await new Promise((r) => setTimeout(r, 0));
  });
}

beforeEach(() => {
  resetOsEventsState();
  vi.stubGlobal("EventSource", MockEventSourceCtor);
  MockEventSourceCtor.mockClear();
  lastEs = null;
  allEs.length = 0;
  agentsCalls = 0;
  agentStatuses = [
    { name: "agent-alpha", display_name: "Agent Alpha", host: "localhost", color: "#3b82f6", status: "stopped", vectors: 10, framework: "openclaw", paused: false },
    { name: "agent-beta", display_name: "Agent Beta", host: "localhost", color: "#8b5cf6", status: "running", vectors: 5, framework: "smolagents", paused: false },
  ];
  vi.stubGlobal("fetch", makeFetch());
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("AgentsApp - live status via the OS event stream (tsk-g4ad2b)", () => {
  it("subscribes to agent events on mount", async () => {
    render(<AgentsApp windowId="test" />);
    await waitFor(() => expect(screen.getByText("Agent Alpha")).toBeTruthy());
    // An event stream was opened for this app.
    expect(MockEventSourceCtor.mock.calls.length).toBeGreaterThan(0);
    expect(allEs.some((es) => es.url.includes("/api/os/events"))).toBe(true);
  });

  it("updates agent status from the event stream without remount", async () => {
    render(<AgentsApp windowId="test" />);
    // Initial render: alpha is the only stopped agent (the protected TAOS system
    // agent and beta both read Running). Scope to the stopped count so the
    // always-running system stub doesn't make the assertion ambiguous.
    await waitFor(() =>
      expect(screen.queryAllByRole("button", { description: /Stopped/ }).length).toBe(1),
    );
    const initialAgentsCalls = agentsCalls;

    // The server flips alpha to running and pushes an agent event.
    agentStatuses = agentStatuses.map((a) =>
      a["name"] === "agent-alpha" ? { ...a, status: "running" } : a,
    );
    await act(async () => {
      lastEs?._fire({ kind: "agent.status_changed", id: "evt-1", ts: Date.now() / 1000 });
      await new Promise((r) => setTimeout(r, 0));
    });
    await flush();

    // The list re-fetched and alpha now reads Running, WITHOUT a remount: the
    // stopped agent is gone and the fetch count went up on the same instance.
    await waitFor(() =>
      expect(screen.queryAllByRole("button", { description: /Stopped/ }).length).toBe(0),
    );
    expect(agentsCalls).toBeGreaterThan(initialAgentsCalls);
  });

  it("picks up a membership change (new agent appears) from the event stream", async () => {
    render(<AgentsApp windowId="test" />);
    await waitFor(() => expect(screen.getByText("Agent Alpha")).toBeTruthy());

    // A new agent is added server-side and announced via an event.
    agentStatuses = [
      ...agentStatuses,
      { name: "agent-gamma", display_name: "Agent Gamma", host: "localhost", color: "#10b981", status: "running", vectors: 1, framework: "openclaw", paused: false },
    ];
    await act(async () => {
      lastEs?._fire({ kind: "agent.created", id: "evt-2", ts: Date.now() / 1000 });
      await new Promise((r) => setTimeout(r, 0));
    });
    await flush();

    await waitFor(() => expect(screen.getByText("Agent Gamma")).toBeTruthy());
  });
});