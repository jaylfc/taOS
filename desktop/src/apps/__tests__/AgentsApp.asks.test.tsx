import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import { agent, serve, json } from "./agents-look.setup";

vi.mock("@/hooks/use-is-mobile", () => ({ useIsMobile: () => false }));
vi.mock("@/lib/framework-api", () => ({ fetchLatestFrameworks: async () => ({}) }));
vi.mock("@/components/persona-picker/PersonaPicker", () => ({ PersonaPicker: () => null }));

const wizard = vi.hoisted(() => ({ setFallbackModelOpen: vi.fn() }));
vi.mock("../agents/deploy/use-deploy-wizard", () => ({
  STEPS: ["Persona", "Name & Color", "Framework", "Model", "Memory", "Permissions", "Failure policy", "Review"],
  useDeployWizard: () => ({
    step: 0, reviewStep: 7, fallbackModelOpen: true, setFallbackModelOpen: wizard.setFallbackModelOpen,
    deploying: false, deployError: null, selectedModel: "", canNext: () => false,
    setStep: vi.fn(), setPersona: vi.fn(), handleDeploy: vi.fn(),
  }),
}));

import { AgentsApp } from "../AgentsApp";
import { DeployWizard } from "../agents/DeployWizard";
import { BaseImagesPanel } from "../agents/BaseImagesPanel";

afterEach(() => vi.unstubAllGlobals());

const OLD = { id: "a1", archived_slug: "old", archived_at: "20260101T000000", original: { name: "old", display_name: "old" } };
const sent = (mock: ReturnType<typeof serve>) =>
  mock.mock.calls.filter(([, init]) => init?.method && init.method !== "GET").map(([url, init]) => `${init.method} ${url}`);

async function openArchived() {
  const fetchMock = serve([agent("ada")], { archived: [OLD] });
  render(<AgentsApp windowId="t" />);
  fireEvent.click(await screen.findByRole("button", { name: "Archived" }));
  return fetchMock;
}

describe("Agents, the questions", () => {
  it("restores only after the answer, on the same route", async () => {
    const fetchMock = await openArchived();
    fireEvent.click(screen.getByRole("button", { name: "Restore old" }));
    const box = screen.getByRole("dialog", { name: 'Restore "old"?' });
    expect(sent(fetchMock)).toEqual([]);
    fireEvent.click(within(box).getByRole("button", { name: "Restore" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(sent(fetchMock)).toEqual(["POST /api/agents/archived/a1/restore"]);
  });

  it("deletes for good only after the answer, on the same route", async () => {
    const fetchMock = await openArchived();
    fireEvent.click(screen.getByRole("button", { name: "Permanently delete old" }));
    const box = screen.getByRole("dialog", { name: 'Permanently delete "old"?' });
    expect(sent(fetchMock)).toEqual([]);
    fireEvent.click(within(box).getByRole("button", { name: "Delete permanently" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(sent(fetchMock)).toEqual(["DELETE /api/agents/archived/a1"]);
  });

  it("prunes a base image only after the answer, on the same route", async () => {
    const image = { alias: "taos-openclaw-base", aliases: ["taos-openclaw-base"], architecture: "x86_64", size: "1MiB", size_bytes: 1, uploaded_at: "", framework: "openclaw" };
    const fetchMock = vi.fn().mockImplementation(() => json({ images: [image], total_size_bytes: 1, prefetch_enabled: false, incus_available: true }));
    vi.stubGlobal("fetch", fetchMock);
    render(<BaseImagesPanel page />);
    fireEvent.click(await screen.findByRole("button", { name: /^Prune .* base image$/ }));
    const box = screen.getByRole("dialog");
    expect(sent(fetchMock)).toEqual([]);
    fireEvent.click(within(box).getByRole("button", { name: "Prune" }));
    await waitFor(() => expect(sent(fetchMock)).toEqual(["DELETE /api/agent-images/taos-openclaw-base"]));
  });

  it("closes an open model picker first on Escape, not the deploy dialog", () => {
    const onClose = vi.fn();
    render(<DeployWizard open onClose={onClose} />);
    fireEvent.keyDown(screen.getByRole("dialog", { name: "Deploy Agent" }), { key: "Escape" });
    expect(wizard.setFallbackModelOpen).toHaveBeenCalledWith(false);
    expect(onClose).not.toHaveBeenCalled();
  });
});
