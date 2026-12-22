import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CollectorList } from "../CollectorList";

afterEach(() => vi.unstubAllGlobals());

describe("CollectorList", () => {
  it("lists the machines and removes one", async () => {
    let items = [{ collector_id: "c1", machine: "workbench", status: "online" }];
    const fetch = vi.fn(async (_url: string, init?: RequestInit) => {
      if (init?.method === "DELETE") items = [];
      return { ok: true, json: async () => ({ collectors: items }) };
    });
    vi.stubGlobal("fetch", fetch);
    render(<CollectorList />);
    fireEvent.click(await screen.findByRole("button", { name: "Remove workbench" }));
    await waitFor(() => expect(screen.queryByText("workbench")).toBeNull());
    expect(fetch).toHaveBeenCalledWith("/api/coding-sessions/collector/credentials/c1", { method: "DELETE" });
  });
});
