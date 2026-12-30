/**
 * DeployWizard review step — each fallback keeps its own host badge (#760).
 * The Review "Fallbacks" row must pair every fallback with the badge of
 * ITS host; rendering the joined id string with the badges appended at
 * the end makes it impossible to tell which fallback is remote.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import React from "react";

vi.mock("@/hooks/use-is-mobile", () => ({ useIsMobile: () => false }));
vi.mock("@/lib/framework-api", () => ({ fetchLatestFrameworks: async () => ({}) }));
vi.mock("@/lib/models", () => ({
  fetchClusterWorkers: async () => [{ name: "gpu-box" }, { name: "gpu-box-2" }],
  fetchClusterWorkersDetailed: async () => ({ workers: [{ name: "gpu-box" }, { name: "gpu-box-2" }], failed: false }),
  workersToAggregated: () => [
    { key: "worker:gpu-box:ollama:worker-model", id: "worker-model", name: "Worker Model", host: "gpu-box", hostKind: "worker", backend: "ollama" },
    { key: "worker:gpu-box:ollama:fb-one", id: "fb-one", name: "Fb One", host: "gpu-box", hostKind: "worker", backend: "ollama" },
    { key: "worker:gpu-box-2:ollama:fb-two", id: "fb-two", name: "Fb Two", host: "gpu-box-2", hostKind: "worker", backend: "ollama" },
  ],
  HOST_BADGE_CLASS: "",
  CLOUD_PROVIDER_TYPES: [],
}));
vi.mock("@/lib/cluster", () => ({
  availableKvQuantOptions: () => ({ k: ["fp16"], v: ["fp16"], boundary: false, flat: ["fp16"] }),
}));
vi.mock("@/lib/agent-emoji", () => ({ resolveAgentEmoji: () => "🤖" }));
vi.mock("@/components/EmojiPicker", () => ({ EmojiPickerField: () => null }));

// Probe picker modal: one button per offered model; clicking selects it.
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
vi.mock("@/components/AgentShortcutRow", () => ({ AgentShortcutRow: () => null }));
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
      onSelect("worker-model");
    }, [onSelect]);
    return null;
  },
}));

vi.mock("@/components/ui", () => ({
  Button: ({ children, onClick, className, disabled, variant, size, "aria-label": ariaLabel, ...rest }: React.ButtonHTMLAttributes<HTMLButtonElement> & { children?: React.ReactNode; variant?: string; size?: string }) => (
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

describe("DeployWizard — review fallbacks keep their own badge (#760)", () => {
  beforeEach(() => { makeFetch.mockClear(); });
  afterEach(() => { vi.restoreAllMocks(); });

  it("pairs each fallback with its own host badge on the review step", async () => {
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

    fireEvent.click(await screen.findByRole("button", { name: /new agent/i }));
    await waitFor(() => screen.getByPlaceholderText("my-agent"));
    fireEvent.change(screen.getByPlaceholderText("my-agent"), { target: { value: "test-agent" } });
    fireEvent.click(screen.getByRole("button", { name: /next/i }));

    await waitFor(() => screen.getByRole("button", { name: /openclaw/i }));
    fireEvent.click(screen.getByRole("button", { name: /openclaw/i }));
    fireEvent.click(screen.getByRole("button", { name: /next/i }));

    // Step 3: mocked picker auto-selects worker-model → summary card.
    await waitFor(() => screen.getByRole("group", { name: "Selected Model" }));
    fireEvent.click(screen.getByRole("button", { name: /next/i })); // → Memory
    await waitFor(() => screen.getByRole("group", { name: "Memory mode" }));
    fireEvent.click(screen.getByRole("button", { name: /next/i })); // → Permissions
    await waitFor(() => screen.getByRole("button", { name: /next/i }));
    fireEvent.click(screen.getByRole("button", { name: /next/i })); // → Failure Policy

    // Step 6: add both fallbacks through the picker.
    await waitFor(() => screen.getByRole("group", { name: "Worker Failure Policy" }));
    fireEvent.click(screen.getByRole("button", { name: /add fallback model/i }));
    fireEvent.click(await screen.findByRole("button", { name: "Fb One" }));
    fireEvent.click(screen.getByRole("button", { name: /add fallback model/i }));
    fireEvent.click(await screen.findByRole("button", { name: "Fb Two" }));

    fireEvent.click(screen.getByRole("button", { name: /next/i })); // → Review
    await waitFor(() => screen.getByRole("group", { name: "Review Configuration" }));

    // The fallbacks are not one joined string with badges trailing after:
    expect(screen.queryByText("fb-one, fb-two")).toBeNull();
    // Each badge sits with its own fallback: the gpu-box-2 badge's item
    // names fb-two and not fb-one.
    const badge2 = screen.getByRole("img", { name: "Hosted on gpu-box-2" });
    const item = badge2.parentElement;
    expect(item?.textContent).toContain("Fb Two");
    expect(item?.textContent).not.toContain("Fb One");
  });
});
