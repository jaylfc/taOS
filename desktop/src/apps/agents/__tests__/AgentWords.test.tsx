import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { AgentOverview } from "../AgentOverview";
import { GovernanceAuditPanel } from "../registry/GovernanceAuditPanel";
import { RegistryEntryRow } from "../registry/RegistryEntryRow";
import type { Agent } from "../types";

afterEach(() => cleanup());

const agent = (extra: Partial<Agent>) =>
  ({ name: "ada", host: "garden-pc", color: "#3b82f6", status: "running", ...extra }) as Agent;

describe("words a beginner reads", () => {
  it("calls the count Memories, and says so when there is no count", () => {
    render(<AgentOverview agent={agent({})} update={false} />);
    expect(screen.getByText("Memories")).toBeInTheDocument();
    expect(screen.getByText("Not counted yet")).toBeInTheDocument();
    expect(screen.queryByText("Vectors")).toBeNull();
    cleanup();
    render(<AgentOverview agent={agent({ vectors: 1240 })} update={false} />);
    expect(screen.getByText((1240).toLocaleString())).toBeInTheDocument();
  });

  it("names the registry history in plain words", () => {
    render(<GovernanceAuditPanel isAdmin />);
    expect(screen.getByRole("button", { name: "History of changes to agents" })).toBeInTheDocument();
    expect(screen.queryByText(/Governance/)).toBeNull();
  });

  it.each(["active", "pending"] as const)("writes the status %s with a capital", (status) => {
    const entry = {
      canonical_id: "a-1", framework: "hermes", display_name: "Ada", user_id: "u1", origin: "local", handle: "ada",
      role: null, capabilities: [], status, registered_at: "2026-01-01T00:00:00Z", updated_at: null, revoked_at: null,
    };
    render(
      <RegistryEntryRow entry={entry} isAdmin currentUserId="u1" onAction={vi.fn()} onAssign={vi.fn()}
        onGrants={vi.fn()} onPatchHandle={vi.fn()} onRevoke={vi.fn()} />,
    );
    const word = status[0]!.toUpperCase() + status.slice(1);
    expect(screen.getByLabelText(`Status: ${word}`)).toHaveTextContent(word);
  });
});
