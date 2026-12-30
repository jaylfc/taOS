/**
 * DeployWizard — host badges are withheld when the cluster-workers
 * source fails (#760, review round 6). The wizard used to call
 * fetchClusterWorkers(), which returns [] on every failure and never
 * throws, so a 503 from /api/cluster/workers counted as a complete
 * load: a provider-hosted model kept its badge even though a failed
 * workers source could be hiding a second host for the same model id.
 * Only the workers request fails here — every other source answers —
 * and choosing a model must keep working.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import React from "react";

const state = vi.hoisted(() => ({ workersFail: true }));

vi.mock("@/hooks/use-is-mobile", () => ({ useIsMobile: () => false }));
vi.mock("@/lib/framework-api", () => ({ fetchLatestFrameworks: async () => ({}) }));
vi.mock("@/lib/models", () => ({
  // The legacy loader always "succeeds" — that is the bug: on the old
  // head the wizard used only this and never saw the failure below.
  fetchClusterWorkers: async () => [{ name: "gpu-box" }],
  fetchClusterWorkersDetailed: async () =>
    state.workersFail
      ? { workers: [], failed: true }
      : { workers: [{ name: "gpu-box" }], failed: false },
  workersToAggregated: () => [],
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
    return { ok: true, headers: { get: () => "application/json" }, json: async () => ({ models: [] }) };
  }
  if (u.includes("/api/providers/models")) {
    return { ok: true, headers: { get: () => "application/json" }, json: async () => ({ data: [{ id: "shared-model" }] }) };
  }
  if (u.includes("/api/providers")) {
    return {
      ok: true,
      headers: { get: () => "application/json" },
      json: async () => [
        { name: "gpu-box", type: "ollama", source: "worker:gpu-box", models: [{ id: "shared-model", name: "Shared Model" }] },
      ],
    };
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

describe("DeployWizard — badges withheld when the workers source fails (#760)", () => {
  beforeEach(() => {
    makeFetch.mockClear();
    state.workersFail = true;
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("keeps model selection working but shows no host badge when only the workers request fails", async () => {
    await advanceToModelSummary();
    // The provider-hosted model was still selectable…
    expect(screen.getByText("shared-model (gpu-box)")).toBeTruthy();
    // …but its host must not be named: the workers source failed, so
    // the same model id may also live on a cluster worker.
    expect(screen.queryByRole("img", { name: "Hosted on gpu-box" })).toBeNull();
  });

  it("shows the host badge when the workers source answers (control)", async () => {
    state.workersFail = false;
    await advanceToModelSummary();
    expect(screen.getByText("shared-model (gpu-box)")).toBeTruthy();
    expect(screen.getByRole("img", { name: "Hosted on gpu-box" })).toBeTruthy();
  });
});
