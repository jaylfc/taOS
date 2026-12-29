/**
 * DeployWizard — host badges are withheld when a model source failed
 * (#760, review round 5). The wizard has its own model loader: if
 * /api/models fails, the controller's entry for a model is missing, so a
 * model that also lives on the controller can look unique to a worker.
 * The badge must be suppressed (selected model, fallbacks and review)
 * until a load completes with every source answering — while choosing a
 * model keeps working.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import React from "react";

const state = vi.hoisted(() => ({ modelsFail: true }));

vi.mock("@/hooks/use-is-mobile", () => ({ useIsMobile: () => false }));
vi.mock("@/lib/framework-api", () => ({ fetchLatestFrameworks: async () => ({}) }));
vi.mock("@/lib/models", () => ({
  fetchClusterWorkers: async () => [{ name: "gpu-box" }],
  fetchClusterWorkersDetailed: async () => ({ workers: [{ name: "gpu-box" }], failed: false }),
  workersToAggregated: () => [
    {
      key: "worker:gpu-box:ollama:shared-model",
      id: "shared-model",
      name: "Shared Model",
      host: "gpu-box",
      hostKind: "worker",
      backend: "ollama",
    },
    {
      key: "worker:gpu-box:ollama:fb-one",
      id: "fb-one",
      name: "Fb One",
      host: "gpu-box",
      hostKind: "worker",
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
vi.mock("@/components/ModelPickerModal", () => ({
  ModelPickerModal: ({ open, models, onSelect, onClose }: {
    open: boolean;
    models: { id: string; name: string }[];
    onSelect: (id: string) => void;
    onClose: () => void;
  }) =>
    open ? (
      <div data-testid="picker-probe">
        {models.map((m) => (
          <button
            key={m.id}
            onClick={() => { onSelect(m.id); onClose(); }}
          >
            {m.name}
          </button>
        ))}
      </div>
    ) : null,
}));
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

vi.mock("@/components/persona-picker/PersonaPicker", () => ({
  PersonaPicker: ({ onSelect }: { onSelect: (s: unknown) => void }) => {
    React.useEffect(() => {
      onSelect({ soul_md: "", agent_md: "", source_persona_id: null, save_to_library: null });
    }, [onSelect]);
    return null;
  },
}));

vi.mock("@/components/ModelPickerFlow", () => ({
  ModelPickerFlow: ({ onSelect }: { onSelect: (s: string) => void }) => {
    React.useEffect(() => {
      onSelect("shared-model");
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
    if (state.modelsFail) {
      return { ok: false, status: 503, headers: { get: () => "application/json" }, json: async () => ({}) };
    }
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
  await waitFor(() => screen.getByPlaceholderText("my-agent"));
  fireEvent.change(screen.getByPlaceholderText("my-agent"), { target: { value: "test-agent" } });
  fireEvent.click(screen.getByRole("button", { name: /next/i }));
  await waitFor(() => screen.getByRole("button", { name: /openclaw/i }));
  fireEvent.click(screen.getByRole("button", { name: /openclaw/i }));
  fireEvent.click(screen.getByRole("button", { name: /next/i }));
  await waitFor(() => screen.getByRole("group", { name: "Selected Model" }));
}

async function advanceToFailurePolicy() {
  await advanceToModelSummary();
  fireEvent.click(screen.getByRole("button", { name: /next/i })); // → Memory
  await waitFor(() => screen.getByRole("group", { name: "Memory mode" }));
  fireEvent.click(screen.getByRole("button", { name: /next/i })); // → Permissions
  await waitFor(() => screen.getByRole("button", { name: /next/i }));
  fireEvent.click(screen.getByRole("button", { name: /next/i })); // → Failure Policy
  await waitFor(() => screen.getByRole("group", { name: "Worker Failure Policy" }));
}

describe("DeployWizard — badges withheld when a model source fails (#760)", () => {
  beforeEach(() => {
    makeFetch.mockClear();
    state.modelsFail = true;
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("keeps model selection working but shows no host badge on the summary card when /api/models fails", async () => {
    await advanceToModelSummary();
    // The worker-hosted model was still selectable…
    expect(screen.getByText("Shared Model")).toBeTruthy();
    // …but its host must not be named: the controller source failed, so
    // the model may also live on the controller.
    expect(screen.queryByRole("img", { name: "Hosted on gpu-box" })).toBeNull();
  });

  it("shows no host badge for fallbacks or on the review step when /api/models fails", async () => {
    await advanceToFailurePolicy();
    fireEvent.click(screen.getByRole("button", { name: /add fallback model/i }));
    fireEvent.click(await screen.findByRole("button", { name: "Fb One" }));
    expect(screen.getByText("Fb One")).toBeTruthy();
    expect(screen.queryByRole("img", { name: "Hosted on gpu-box" })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: /next/i })); // → Review
    await waitFor(() => screen.getByRole("group", { name: "Review Configuration" }));
    expect(screen.queryByRole("img", { name: "Hosted on gpu-box" })).toBeNull();
  });

  it("shows the host badge when every source answers (control)", async () => {
    state.modelsFail = false;
    await advanceToModelSummary();
    expect(screen.getByRole("img", { name: "Hosted on gpu-box" })).toBeTruthy();
  });
});
