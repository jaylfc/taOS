import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { ModelRoutingPanel } from "./ModelRoutingPanel";

function json(obj: unknown, status = 200) {
  return new Response(JSON.stringify(obj), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("ModelRoutingPanel", () => {
  afterEach(() => vi.restoreAllMocks());

  it("loads the current routing and renders the three options", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ routing: "split" }));
    render(<ModelRoutingPanel />);
    await screen.findByText(/Model routing/i);
    expect(screen.getByText(/Split: phone for quick tasks/i)).toBeInTheDocument();
    expect(screen.getByText(/Home GPU for everything/i)).toBeInTheDocument();
    expect(screen.getByText(/Phone only/i)).toBeInTheDocument();
    const split = await screen.findByLabelText(/Use Split: phone for quick tasks/i, { selector: "button" });
    expect(split).toHaveAttribute("aria-pressed", "true");
  });

  it("shows the plain-word evidence under the default split option", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ routing: "split" }));
    render(<ModelRoutingPanel />);
    await screen.findByText(/9 of 9/i);
    expect(screen.getByText(/0 of 6/i)).toBeInTheDocument();
    expect(screen.getByText(/2 of 6/i)).toBeInTheDocument();
    expect(screen.getByText(/2 to 3 minutes/i)).toBeInTheDocument();
  });

  it("PUTs the selected routing after the person confirms", async () => {
    const put: Array<{ url: string; body: unknown }> = [];
    vi.spyOn(globalThis, "fetch").mockImplementation((_u, init) => {
      const url = String(_u);
      if (url === "/api/settings/model-routing" && init?.method === "GET") {
        return Promise.resolve(json({ routing: "split" }));
      }
      if (url === "/api/settings/model-routing" && init?.method === "PUT") {
        put.push({ url, body: JSON.parse(String(init!.body)) });
        return Promise.resolve(json({ routing: "home" }));
      }
      return Promise.resolve(json({}));
    });
    render(<ModelRoutingPanel />);
    await screen.findByText(/Home GPU for everything/i);
    // Choose home -> confirm dialog opens.
    fireEvent.click(await screen.findByLabelText(/Use Home GPU for everything/i, { selector: "button" }));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    fireEvent.click(screen.getByText(/Yes, switch/i));
    await waitFor(() =>
      expect(screen.getByLabelText(/Use Home GPU for everything/i, { selector: "button" })).toHaveAttribute("aria-pressed", "true"),
    );
    expect(put.length).toBe(1);
    expect(put[0].body).toEqual({ routing: "home" });
  });

  it("does not save when the person cancels the confirmation", async () => {
    const spy = vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ routing: "split" }));
    render(<ModelRoutingPanel />);
    fireEvent.click(await screen.findByLabelText(/Use Phone only/i, { selector: "button" }));
    fireEvent.click(screen.getByText(/Cancel/i));
    await waitFor(() =>
      expect(screen.getByLabelText(/Use Split: phone for quick tasks/i, { selector: "button" })).toHaveAttribute("aria-pressed", "true"),
    );
    const puts = spy.mock.calls.filter(([, i]) => i?.method === "PUT");
    expect(puts).toHaveLength(0);
  });
});
