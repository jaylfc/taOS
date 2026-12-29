/**
 * DeployWizard — host badge on the model summary card and the review step
 * (#760). When the chosen model is hosted on a cluster worker, both the
 * step-3 "Selected Model" summary card and the step-7 Review rows must
 * carry the shared HostBadge with the machine's name.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import React from "react";

vi.mock("@/hooks/use-is-mobile", () => ({ useIsMobile: () => false }));
vi.mock("@/lib/framework-api", () => ({ fetchLatestFrameworks: async () => ({}) }));
const worker = vi.hoisted(() => ({ name: "gpu-box" }));
vi.mock("@/lib/models", () => ({
  fetchClusterWorkers: async () => [{ name: "gpu-box" }],
  fetchClusterWorkersDetailed: async () => ({ workers: [{ name: "gpu-box" }], failed: false }),
  workersToAggregated: () => [
    {
      key: "worker:gpu-box:ollama:worker-model",
      id: "worker-model",
      name: "Worker Model",
      host: worker.name,
      hostKind: "worker",
      hostRow: { name: worker.name, device_name: worker.name, device_id: `worker:${worker.name}:1`, is_controller: false },
      backend: "ollama",
    },
  ],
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

// ModelPickerFlow that auto-selects the worker-hosted model (step 3).
vi.mock("@/components/ModelPickerFlow", () => ({
  ModelPickerFlow: ({ onSelect }: { onSelect: (s: string) => void }) => {
    React.useEffect(() => {
      onSelect("worker-model");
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

const MOCK_FRAMEWORK = {
  id: "openclaw",
  name: "OpenClaw",
  description: "General purpose agent",
  verification_status: "beta",
};

const AGENTS_RESP = [{ name: "test", display_name: "Test", host: "", color: "#888", status: "running", model: "phi3" }];

const makeFetch = vi.fn(async (url: string) => {
  const u = String(url);
  if (u.includes("/api/agents") && !u.includes("deploy")) {
    return { ok: true, headers: { get: () => "application/json" }, json: async () => AGENTS_RESP };
  }
  if (u.includes("/api/agents/archived")) {
    return { ok: true, headers: { get: () => "application/json" }, json: async () => [] };
  }
  if (u.includes("/api/frameworks")) {
    return { ok: true, headers: { get: () => "application/json" }, json: async () => [MOCK_FRAMEWORK] };
  }
  if (u.includes("/api/taosmd/default")) {
    return { ok: false, headers: { get: () => "application/json" }, json: async () => ({}) };
  }
  if (u.includes("/api/cluster/install-targets")) {
    return { ok: true, headers: { get: () => "application/json" }, json: async () => [{ name: "local", friendly_name: "Controller", tier_id: "arm-vulkan-8gb" }] };
  }
  if (u.includes("/api/models")) {
    return { ok: true, headers: { get: () => "application/json" }, json: async () => ({ models: [] }) };
  }
  if (u.includes("/api/providers")) {
    return { ok: true, headers: { get: () => "application/json" }, json: async () => [] };
  }
  if (u.includes("/api/cluster/kv-quant-options")) {
    return { ok: true, headers: { get: () => "application/json" }, json: async () => ({ k: ["fp16"], v: ["fp16"] }) };
  }
  return { ok: true, headers: { get: () => "application/json" }, json: async () => ({}) };
});

async function advanceToModelSummary() {
  global.fetch = makeFetch as unknown as typeof fetch;

  render(
    <AgentsApp
      isActive={true}
      isMobile={false}
      onShortcutClick={() => {}}
      activeShortcuts={[]}
      onWindowOpen={() => {}}
    />,
  );

  const deployBtn = await screen.findByRole("button", { name: /new agent/i });
  fireEvent.click(deployBtn);

  // Step 0: PersonaPicker auto-advances to step 1
  await waitFor(() => screen.getByPlaceholderText("my-agent"));

  // Step 1: Name + Next
  fireEvent.change(screen.getByPlaceholderText("my-agent"), { target: { value: "test-agent" } });
  fireEvent.click(screen.getByRole("button", { name: /next/i }));

  // Step 2: Framework — select the mocked framework, then Next
  await waitFor(() => screen.getByRole("button", { name: /openclaw/i }));
  fireEvent.click(screen.getByRole("button", { name: /openclaw/i }));
  fireEvent.click(screen.getByRole("button", { name: /next/i }));

  // Step 3: ModelPickerFlow auto-selects the worker model → summary card
  await waitFor(() => screen.getByRole("group", { name: "Selected Model" }));
}

describe("DeployWizard — host badge (#760)", () => {
  beforeEach(() => {
    makeFetch.mockClear();
  });

  afterEach(() => {
    worker.name = "gpu-box";
    vi.restoreAllMocks();
  });

  it("badges the worker-hosted model on the step-3 summary card", async () => {
    await advanceToModelSummary();
    expect(screen.getByRole("img", { name: "Hosted on gpu-box" })).toBeTruthy();
  });

  it("badges a model on a worker that is itself called local", async () => {
    worker.name = "local";
    await advanceToModelSummary();
    expect(screen.getByRole("img", { name: "Hosted on local" })).toBeTruthy();
  });

  it("badges the worker-hosted model on the step-7 review step", async () => {
    await advanceToModelSummary();

    // Step 3 → 4 (Memory)
    fireEvent.click(screen.getByRole("button", { name: /next/i }));
    await waitFor(() => screen.getByRole("group", { name: "Memory mode" }));
    // Step 4 → 5 (Permissions)
    fireEvent.click(screen.getByRole("button", { name: /next/i }));
    // Step 5 → 6 (Failure Policy)
    await waitFor(() => screen.getByRole("button", { name: /next/i }));
    fireEvent.click(screen.getByRole("button", { name: /next/i }));
    // Step 6 → 7 (Review)
    await waitFor(() => screen.getByRole("group", { name: "Worker Failure Policy" }));
    fireEvent.click(screen.getByRole("button", { name: /next/i }));

    await waitFor(() => screen.getByRole("group", { name: "Review Configuration" }));
    expect(screen.getByRole("img", { name: "Hosted on gpu-box" })).toBeTruthy();
  });
});
