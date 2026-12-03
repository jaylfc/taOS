import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { AgentTokensPanel, describeTokenLeft, type AgentTokenRow } from "./AgentTokensPanel";

let mobile = false;
vi.mock("@/hooks/use-is-mobile", () => ({ useIsMobile: () => mobile }));

function json(obj: unknown, status = 200) {
  return new Response(JSON.stringify(obj), { status, headers: { "Content-Type": "application/json" } });
}

const row = (over: Partial<AgentTokenRow>): AgentTokenRow => ({
  canonical_id: "a-1", display_name: "Scout", token_expires_at: 1, token_seconds_left: 3 * 86400,
  token_state: "lapsing", token_issued_by: "deploy", token_last_error: null, ...over,
});

describe("AgentTokensPanel", () => {
  afterEach(() => { vi.restoreAllMocks(); mobile = false; });

  it("says so when nothing lapses soon", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ lapsing_within_days: 7, agents: [row({ token_state: "ok" })], lapsing: [] }));
    render(<AgentTokensPanel />);
    expect(await screen.findByText(/No agent token lapses within 7 days/)).toBeInTheDocument();
  });

  it.each([false, true])("lists lapsing and unknown agents (mobile=%s)", async (m) => {
    mobile = m;
    const lapsing = [
      row({}),
      row({ canonical_id: "a-2", display_name: "Quill", token_state: "unknown", token_seconds_left: null, token_expires_at: null, token_last_error: "incus exec failed" }),
    ];
    vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ lapsing_within_days: 7, agents: lapsing, lapsing }));
    render(<AgentTokensPanel />);
    expect(await screen.findByText("Scout")).toBeInTheDocument();
    expect(screen.getByText("3 days left")).toBeInTheDocument();
    expect(screen.getByText("Quill")).toBeInTheDocument();
    expect(screen.getByText(/Not known yet/)).toBeInTheDocument();
    expect(screen.getByText(/incus exec failed/)).toBeInTheDocument();
    expect(Boolean(screen.queryByRole("table"))).toBe(!m);
    expect(Boolean(screen.queryByRole("list", { name: /lapsing soon/ }))).toBe(m);
  });

  it("reports a load failure instead of an empty all-clear", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(json({}, 500));
    render(<AgentTokensPanel />);
    expect(await screen.findByRole("alert")).toHaveTextContent(/Could not load/);
    expect(screen.queryByText(/No agent token lapses/)).toBeNull();
  });

  it("never describes an unknown or lapsed token as fine", () => {
    expect(describeTokenLeft(row({ token_state: "unknown", token_seconds_left: null }))).toMatch(/Not known/);
    expect(describeTokenLeft(row({ token_state: "lapsed", token_seconds_left: -5 }))).toMatch(/Lapsed/);
  });
});
