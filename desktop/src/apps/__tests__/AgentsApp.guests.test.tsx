import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";

vi.mock("@/hooks/use-is-mobile", () => ({ useIsMobile: vi.fn(() => false) }));
vi.mock("@/lib/framework-api", () => ({ fetchLatestFrameworks: async () => ({}) }));
vi.mock("@/components/persona-picker/PersonaPicker", () => ({ PersonaPicker: () => null }));
vi.mock("@/components/onboarding/first-chat", () => ({ openFirstChat: vi.fn() }));

import { useIsMobile } from "@/hooks/use-is-mobile";
import { openFirstChat } from "@/components/onboarding/first-chat";
import { AgentsApp } from "../AgentsApp";

const json = (body: unknown, ok = true, status = 200) =>
  Promise.resolve({
    ok,
    status,
    headers: { get: () => "application/json" },
    json: () => Promise.resolve(body),
  } as unknown as Response);

const normal = {
  name: "ada",
  display_name: "Ada",
  host: "garden-pc",
  color: "#3b82f6",
  status: "stopped",
  vectors: 7,
  framework: "hermes",
  model: "small-model",
  paused: false,
};

const guest = {
  name: "guest-ada",
  canonical_id: "agent:guest-ada",
  handle: "@ada",
  guest: true,
};

function serve(agents: unknown[]) {
  const mock = vi.fn().mockImplementation((url: string) => {
    if (url === "/api/agents?include_guests=1") return json(agents);
    if (url === "/api/agents/archived") return json([]);
    if (url === "/auth/status") return json({ user: { id: "u1" } });
    if (url.startsWith("/api/agents/containers")) return json([]);
    return json({}, false, 404);
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.clearAllMocks();
  vi.mocked(useIsMobile).mockReturnValue(false);
});

describe("Agents app — outside agents", () => {
  it("lists a guest in its own section, outside the agent count", async () => {
    serve([normal, guest]);
    render(<AgentsApp windowId="t" />);
    expect(await screen.findByRole("button", { name: "Ada" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "guest-ada" })).toHaveAccessibleDescription("Runs outside taOS");
    expect(screen.getByRole("heading", { name: "Outside agents" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Your agents, 1" })).toBeInTheDocument();
  });

  it("offers only Message for a guest and opens its chat", async () => {
    serve([normal, guest]);
    render(<AgentsApp windowId="t" />);
    const button = await screen.findByRole("button", { name: "Message guest-ada" });
    for (const action of ["Start", "Stop", "Restart", "Pause", "Remove", "Logs", "Settings"]) {
      expect(screen.queryByRole("button", { name: new RegExp(`${action}.*guest-ada|guest-ada.*${action}`) })).toBeNull();
    }
    fireEvent.click(button);
    expect(openFirstChat).toHaveBeenCalledWith("guest-ada", []);
  });

  it("shows no Outside agents heading when there are no guests", async () => {
    serve([normal]);
    render(<AgentsApp windowId="t" />);
    expect(await screen.findByRole("button", { name: "Ada" })).toBeInTheDocument();
    expect(screen.queryByText("Outside agents")).toBeNull();
  });

  it("leaves no empty heading when the search finds no outside agent", async () => {
    serve([normal, guest]);
    render(<AgentsApp windowId="t" />);
    await screen.findByRole("button", { name: "Message guest-ada" });
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "zzz" } });
    expect(screen.queryByText("Outside agents")).toBeNull();
  });

  it("asks for the list once when nobody has an agent yet", async () => {
    const asked = serve([]);
    render(<AgentsApp windowId="t" />);
    await screen.findAllByText(/deploy/i);
    const lists = asked.mock.calls.map((c) => String(c[0])).filter((u) => /^\/api\/agents(\?|$)/.test(u));
    expect(lists.every((u) => u.includes("include_guests=1"))).toBe(true);
  });

  it("shows guests on a phone too", async () => {
    vi.mocked(useIsMobile).mockReturnValue(true);
    serve([normal, guest]);
    render(<AgentsApp windowId="t" />);
    expect(await screen.findByRole("button", { name: "Message guest-ada" })).toBeVisible();
  });
});
