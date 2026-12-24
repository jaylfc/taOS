import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi, afterEach } from "vitest";
import { HandleEditor } from "./HandleEditor";
import { AgentInfoPopover } from "../chat/AgentInfoPopover";

const former = [{ handle: "@strata-dev", since: 1, until: 2 }];

afterEach(() => vi.unstubAllGlobals());

describe("former handles", () => {
  it("shows them and releases one through the API", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true });
    vi.stubGlobal("fetch", fetchMock);
    const onChanged = vi.fn();
    render(
      <HandleEditor canonicalId="cid-1" handle="llm-dev" formerHandles={former} canEdit
        onPatchHandle={vi.fn()} onChanged={onChanged} />,
    );
    expect(screen.getByText(/formerly @strata-dev/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Release former handle strata-dev" }));
    await waitFor(() => expect(onChanged).toHaveBeenCalled());
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/agents/registry/cid-1/former-handles/%40strata-dev",
      expect.objectContaining({ method: "DELETE" }),
    );
  });

  it("offers no release to someone who cannot edit", () => {
    render(
      <HandleEditor canonicalId="cid-1" handle="llm-dev" formerHandles={former} canEdit={false}
        onPatchHandle={vi.fn()} onChanged={vi.fn()} />,
    );
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("is on the Messages agent card", () => {
    render(
      <AgentInfoPopover onClose={vi.fn()} info={{
        slug: "llm-dev", framework: "f", model: "m", status: "running",
        formerly: ["strata-dev"], x: 0, y: 0,
      }} />,
    );
    expect(screen.getByText("formerly @strata-dev")).toBeTruthy();
  });
});
