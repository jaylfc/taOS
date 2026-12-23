/**
 * DeployWizard "Runs on": an agent with its own model sign-in can be put on
 * another machine; the wizard shows each machine's free memory, sends
 * target_worker and asks for no taOS model.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import React from "react";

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
vi.mock("@/components/ModelPickerModal", () => ({ ModelPickerModal: () => null }));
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
vi.mock("@/stores/notification-store", () => ({
  useNotificationStore: { getState: () => ({ addNotification: vi.fn() }) },
}));

// PersonaPicker that immediately auto-selects, advancing to step 1.
vi.mock("@/components/persona-picker/PersonaPicker", () => ({
  PersonaPicker: ({ onSelect }: { onSelect: (s: unknown) => void }) => {
    React.useEffect(() => {
      onSelect({ soul_md: "", agent_md: "", source_persona_id: null, save_to_library: null });
    }, [onSelect]);
    return null;
  },
}));

// ModelPickerFlow that auto-selects a model when it renders (step 3).
vi.mock("@/components/ModelPickerFlow", () => ({
  ModelPickerFlow: ({ onSelect }: { onSelect: (s: string) => void }) => {
    React.useEffect(() => {
      onSelect("gpt-4o");
    }, [onSelect]);
    return null;
  },
}));

vi.mock("@/components/ui", () => ({
  Button: ({
    children, onClick, className, disabled, variant, size, "aria-label": ariaLabel,
    ...rest
  }: React.ButtonHTMLAttributes<HTMLButtonElement> & {
    children?: React.ReactNode; variant?: string; size?: string;
  }) => (
    <button onClick={onClick} className={className} disabled={disabled} aria-label={ariaLabel} {...rest}>
      {children}
    </button>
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
vi.mock("@/registry/app-registry", () => ({ getApp: () => null }));

import { AgentsApp } from "../AgentsApp";

import { DeployWizard } from "../agents/DeployWizard";

const json = (body: unknown) => ({
  ok: true, headers: { get: () => "application/json" }, json: async () => body,
});

const FRAMEWORKS = [
  { id: "openclaw", name: "OpenClaw", description: "d", verification_status: "beta" },
  { id: "grok-build", name: "Grok Build", description: "d", verification_status: "beta" },
];
const TARGETS = {
  own_sign_in_frameworks: ["grok-build"],
  targets: [
    { id: "", name: "This controller", free_mb: 2048, total_mb: 8192 },
    { id: "bigbox", name: "bigbox", free_mb: 10240, total_mb: 16384 },
    { id: "mystery", name: "mystery", free_mb: null, total_mb: null },
    { id: "asleep", name: "asleep", free_mb: null, total_mb: null, unavailable: "not answering" },
  ],
};

const posted: Record<string, unknown>[] = [];
const fakeFetch = vi.fn(async (url: string, init?: RequestInit) => {
  const u = String(url);
  if (u === "/api/agents/deploy" && init?.method === "POST") {
    posted.push(JSON.parse(String(init.body)));
    return json({ status: "deploying", name: "test-agent" });
  }
  if (u.includes("/api/agents/deploy/targets")) return json(TARGETS);
  if (u.includes("/api/frameworks")) return json(FRAMEWORKS);
  if (u.includes("/api/models")) return json({ models: [] });
  if (u.includes("/api/providers")) return json([]);
  if (u.includes("/api/cluster/kv-quant-options")) return json({ k: ["fp16"], v: ["fp16"] });
  if (u.includes("/api/taosmd/default")) return { ...json({}), ok: false };
  if (u.includes("/api/agents")) return json([]);
  return json({});
});

const next = () => fireEvent.click(screen.getByRole("button", { name: /^next/i }));

async function toFrameworkStep() {
  global.fetch = fakeFetch as unknown as typeof fetch;
  render(<DeployWizard open={true} onClose={() => {}} />);
  await waitFor(() => screen.getByPlaceholderText("my-agent"));
  fireEvent.change(screen.getByPlaceholderText("my-agent"), { target: { value: "test-agent" } });
  next();
  await waitFor(() => screen.getByRole("button", { name: /grok build/i }));
}

describe("DeployWizard Runs on", () => {
  beforeEach(() => { posted.length = 0; });
  afterEach(() => { vi.restoreAllMocks(); });

  it("shows free memory on each machine, unknown when it is not known", async () => {
    await toFrameworkStep();
    fireEvent.click(screen.getByRole("button", { name: /grok build/i }));
    await waitFor(() => screen.getByRole("option", { name: /bigbox.*10\.0 GB free/i }));
    expect(screen.getByRole("option", { name: /This controller.*2\.0 GB free/i })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: /mystery.*free memory unknown/i })).toBeInTheDocument();
  });

  it("shows why a machine cannot take the agent and does not offer it", async () => {
    await toFrameworkStep();
    fireEvent.click(screen.getByRole("button", { name: /grok build/i }));
    await waitFor(() => screen.getByRole("option", { name: /bigbox/i }));
    expect(screen.getByRole("option", { name: "asleep (not answering)" })).toBeDisabled();
  });

  it("offers other machines only to a framework with its own sign-in", async () => {
    await toFrameworkStep();
    fireEvent.click(screen.getByRole("button", { name: /openclaw/i }));
    await waitFor(() => screen.getByRole("option", { name: /bigbox/i }));
    expect(screen.getByRole("option", { name: /bigbox/i })).toBeDisabled();
    expect(screen.getByRole("option", { name: /This controller/i })).not.toBeDisabled();
  });

  it("sends target_worker and no model", async () => {
    await toFrameworkStep();
    fireEvent.click(screen.getByRole("button", { name: /grok build/i }));
    await waitFor(() => screen.getByRole("option", { name: /bigbox/i }));
    fireEvent.change(screen.getByLabelText("Runs on"), { target: { value: "bigbox" } });
    next();
    await waitFor(() => screen.getByText(/signs in to its own model/i));
    for (let i = 0; i < 4; i++) next();
    await waitFor(() => screen.getByRole("button", { name: /deploy agent/i }));
    fireEvent.click(screen.getByRole("button", { name: /deploy agent/i }));
    await waitFor(() => expect(posted).toHaveLength(1));
    expect(posted[0]).toMatchObject({ framework: "grok-build", target_worker: "bigbox", model: null });
  });
});
