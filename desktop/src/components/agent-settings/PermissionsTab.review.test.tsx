import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import React from "react";

// tsk-yfoaf3 (#133) review round: the Permissions tab must
// (a) show "Not declared" for empty fields instead of inventing grants,
// (b) show an error line and keep the input on a failed save, and clear
//     "Saved" on the next edit,
// (c) lock the fields while saving,
// (d) remount per agent (key={agent.name}) so switching agents resets the form.

vi.mock("@/components/ui", () => ({
  Button: ({ children, onClick, disabled, ...rest }: React.ButtonHTMLAttributes<HTMLButtonElement> & { children?: React.ReactNode }) => (
    <button onClick={onClick} disabled={disabled} {...rest}>{children}</button>
  ),
}));

import { PermissionsTab } from "@/components/agent-settings/PermissionsTab";
import type { Agent } from "@/apps/agents/types";

const AGENT_FULL: Agent = {
  name: "agent-full",
  display_name: "Agent Full",
  host: "localhost",
  permissions: {
    filesystem: "read",
    network: "allowlist",
    network_allowlist: ["example.com"],
    clipboard: "no",
    camera: "no",
    audio: "yes",
  },
} as unknown as Agent;

const AGENT_PARTIAL: Agent = {
  name: "agent-partial",
  display_name: "Agent Partial",
  host: "localhost",
  permissions: { filesystem: "read" },
} as unknown as Agent;

const AGENT_NONE: Agent = {
  name: "agent-none",
  display_name: "Agent None",
  host: "localhost",
} as unknown as Agent;

function jsonResponse(ok: boolean, body: unknown) {
  return Promise.resolve({
    ok,
    headers: { get: () => "application/json" },
    json: () => Promise.resolve(body),
  } as unknown as Response);
}

describe("PermissionsTab review round (tsk-yfoaf3)", () => {
  let putBodies: Array<Record<string, unknown>>;
  let fetchMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    putBodies = [];
    fetchMock = vi.fn().mockImplementation((url: string, init?: RequestInit) => {
      const method = (init?.method ?? "GET").toUpperCase();
      if (method === "PUT" && url.includes("/declared-permissions")) {
        putBodies.push(JSON.parse(String(init?.body ?? "{}")));
        return jsonResponse(true, { status: "updated" });
      }
      return jsonResponse(false, {});
    });
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("(a) shows 'Not declared' for fields the agent never declared", async () => {
    render(<PermissionsTab agent={AGENT_PARTIAL} onUpdated={() => {}} />);
    // filesystem was declared as read.
    const fsSelect = await screen.findByLabelText(/filesystem/i);
    expect(fsSelect).toHaveValue("read");
    // network / clipboard / camera / audio were NOT declared: no invented grant.
    expect(screen.getAllByText(/not declared/i).length).toBeGreaterThanOrEqual(4);
    // and the undeclared selects must not carry a grant value.
    const netSelect = screen.getByLabelText(/^network$/i);
    expect(netSelect).toHaveValue("");
    const clipSelect = screen.getByLabelText(/clipboard/i);
    expect(clipSelect).toHaveValue("");
  });

  it("(a2) an agent with no permissions at all shows every field 'Not declared'", async () => {
    render(<PermissionsTab agent={AGENT_NONE} onUpdated={() => {}} />);
    expect(await screen.findByLabelText(/filesystem/i)).toHaveValue("");
    expect(screen.getByLabelText(/^network$/i)).toHaveValue("");
    expect(screen.getAllByText(/not declared/i).length).toBeGreaterThanOrEqual(5);
  });

  it("(b) a failed save shows an error line and keeps the input", async () => {
    fetchMock.mockImplementation((url: string, init?: RequestInit) => {
      const method = (init?.method ?? "GET").toUpperCase();
      if (method === "PUT") {
        putBodies.push(JSON.parse(String(init?.body ?? "{}")));
        return jsonResponse(false, { error: "invalid permissions declaration" });
      }
      return jsonResponse(false, {});
    });
    render(<PermissionsTab agent={AGENT_FULL} onUpdated={() => {}} />);
    const fsSelect = await screen.findByLabelText(/filesystem/i);
    fireEvent.change(fsSelect, { target: { value: "write" } });
    const saveBtn = await screen.findByRole("button", { name: /save permissions/i });
    fireEvent.click(saveBtn);
    // An error line appears.
    const err = await screen.findByRole("alert");
    expect(err).toBeInTheDocument();
    // The input keeps the operator's edit (still "write", not reverted).
    expect(screen.getByLabelText(/filesystem/i)).toHaveValue("write");
    // No "Saved" confirmation on a failed save.
    expect(screen.queryByText(/^saved$/i)).not.toBeInTheDocument();
  });

  it("(b2) 'Saved' goes away on the next edit", async () => {
    render(<PermissionsTab agent={AGENT_FULL} onUpdated={() => {}} />);
    const fsSelect = await screen.findByLabelText(/filesystem/i);
    const saveBtn = await screen.findByRole("button", { name: /save permissions/i });
    fireEvent.click(saveBtn);
    await waitFor(() => expect(screen.getByText(/^saved$/i)).toBeInTheDocument());
    // Edit again: the Saved marker must disappear.
    fireEvent.change(fsSelect, { target: { value: "none" } });
    expect(screen.queryByText(/^saved$/i)).not.toBeInTheDocument();
  });

  it("(c) fields are locked while saving", async () => {
    let releaseSave: () => void = () => {};
    fetchMock.mockImplementation((url: string, init?: RequestInit) => {
      const method = (init?.method ?? "GET").toUpperCase();
      if (method === "PUT") {
        putBodies.push(JSON.parse(String(init?.body ?? "{}")));
        return new Promise((resolve) => {
          releaseSave = () => resolve(jsonResponse(true, { status: "updated" }) as never);
        });
      }
      return jsonResponse(false, {});
    });
    render(<PermissionsTab agent={AGENT_FULL} onUpdated={() => {}} />);
    const fsSelect = await screen.findByLabelText(/filesystem/i);
    const saveBtn = await screen.findByRole("button", { name: /save permissions/i });
    fireEvent.click(saveBtn);
    // While the save is in flight the fields are disabled.
    await waitFor(() => expect(fsSelect).toBeDisabled());
    expect(screen.getByLabelText(/^network$/i)).toBeDisabled();
    releaseSave();
    await waitFor(() => expect(fsSelect).not.toBeDisabled());
  });

  it("(d) switching agents resets the form (key={agent.name} remount)", async () => {
    const { rerender } = render(
      <PermissionsTab key={AGENT_FULL.name} agent={AGENT_FULL} onUpdated={() => {}} />
    );
    expect(await screen.findByLabelText(/filesystem/i)).toHaveValue("read");
    // Simulate the parent remounting on agent switch by changing the key.
    rerender(
      <PermissionsTab key={AGENT_NONE.name} agent={AGENT_NONE} onUpdated={() => {}} />
    );
    // The new agent's undeclared fields show "Not declared", not the old agent's values.
    await waitFor(() => expect(screen.getByLabelText(/filesystem/i)).toHaveValue(""));
    expect(screen.getAllByText(/not declared/i).length).toBeGreaterThanOrEqual(5);
  });
});
