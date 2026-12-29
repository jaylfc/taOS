import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import { NotificationsPanel } from "./NotificationsPanel";

function jsonResponse(obj: unknown) {
  return new Response(JSON.stringify(obj), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

describe("NotificationsPanel", () => {
  afterEach(() => vi.restoreAllMocks());

  it("announces the prefs-load error via role=alert", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(null, { status: 500 }),
    );
    render(<NotificationsPanel />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not load notification preferences.",
    );
  });

  it("announces the prefs-load rejection via role=alert", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("network"));
    render(<NotificationsPanel />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not reach backend.",
    );
  });

  it("renders the toggle list on successful fetch with no alert present", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      jsonResponse([
        { event_type: "worker.join", muted: false },
        { event_type: "backend.up", muted: true },
      ]),
    );
    render(<NotificationsPanel />);
    expect(await screen.findByText("What may notify you")).toBeInTheDocument();
    expect(screen.getByText("Worker joined")).toBeInTheDocument();
    expect(screen.getByText("Backend up")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("announces a toggle-save failure via role=alert", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      if (String(input).endsWith("/dnd")) {
        return Promise.resolve(jsonResponse({ enabled: false, start: "22:00", end: "07:00" }));
      }
      if (!init?.method) {
        return Promise.resolve(jsonResponse([{ event_type: "worker.join", muted: false }]));
      }
      return Promise.resolve(new Response(null, { status: 500 }));
    });
    render(<NotificationsPanel />);
    expect(await screen.findByText("Worker joined")).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("Worker joined notifications"));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Failed to save (500)",
    );
    // A save-time error keeps the loaded list: Retry belongs to the
    // could-not-load branch only, so it must not appear beside the toggles.
    expect(screen.queryByText("Try again")).not.toBeInTheDocument();
    expect(screen.getByText("Worker joined")).toBeInTheDocument();
  });

  it("shows loading state while genuinely pending", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(() => {
      return new Promise(() => {}); // never resolves
    });
    render(<NotificationsPanel />);
    expect(await screen.findByText("Loading...")).toBeInTheDocument();
  });

  it("recovers to the toggle list when Retry succeeds after a rejected fetch", async () => {
    let callCount = 0;
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(() => {
      callCount += 1;
      if (callCount === 1) return Promise.reject(new Error("network"));
      return Promise.resolve(
        jsonResponse([
          { event_type: "worker.join", muted: false },
          { event_type: "backend.up", muted: true },
        ]),
      );
    });
    render(<NotificationsPanel />);

    expect(await screen.findByRole("alert")).toHaveTextContent("Could not reach backend.");
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    // loadPrefs resets state before re-fetching, so the loading state returns.
    expect(screen.getByText("Loading...")).toBeInTheDocument();

    expect(await screen.findByText("Worker joined")).toBeInTheDocument();
    expect(screen.getByText("Backend up")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    // 2 prefs loads + 1 DND load, which is chained after a successful
    // prefs load (#206) and silently ignored on shape mismatch.
    expect(fetchSpy).toHaveBeenCalledTimes(3);
  });

  it("re-shows the error when Retry still fails (not a blank panel or spinner)", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("network"));
    render(<NotificationsPanel />);

    expect(await screen.findByRole("alert")).toHaveTextContent("Could not reach backend.");
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));

    // The loading state confirms `loaded` was reset to false before the re-fetch.
    expect(screen.getByText("Loading...")).toBeInTheDocument();
    // The error returns once the re-fetch rejects, rather than a blank panel or a
    // permanent spinner (which a broken `loaded` reset would produce).
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not reach backend.");
    expect(screen.queryByText("Loading...")).not.toBeInTheDocument();
    expect(fetchSpy).toHaveBeenCalledTimes(2);
  });
});

describe("NotificationsPanel delivery controls (#206)", () => {
  afterEach(() => vi.restoreAllMocks());

  function routedFetch(calls: { url: string; method: string; body?: unknown }[]) {
    return vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      calls.push({
        url,
        method,
        body: init?.body ? JSON.parse(String(init.body)) : undefined,
      });
      if (url === "/api/notifications/dnd") {
        return Promise.resolve(
          jsonResponse({ enabled: false, start: "22:00", end: "07:00" }),
        );
      }
      if (method === "PUT") return Promise.resolve(jsonResponse({}));
      return Promise.resolve(
        jsonResponse([
          { event_type: "worker.join", muted: false, style: "banner", show_centre: true },
        ]),
      );
    });
  }

  it("saves a delivery style change for a source", async () => {
    const calls: { url: string; method: string; body?: unknown }[] = [];
    routedFetch(calls);
    render(<NotificationsPanel />);
    expect(await screen.findByText("Worker joined")).toBeInTheDocument();
    const styleGroup = screen.getByRole("group", {
      name: "Worker joined delivery style",
    });
    fireEvent.click(within(styleGroup).getByRole("button", { name: "Alert" }));
    await waitFor(() => {
      expect(
        calls.some(
          (c) =>
            c.method === "PUT" &&
            c.url.includes("/api/notifications/prefs/worker.join") &&
            (c.body as { style?: string })?.style === "alert",
        ),
      ).toBe(true);
    });
  });

  it("saves a Notification Centre visibility change", async () => {
    const calls: { url: string; method: string; body?: unknown }[] = [];
    routedFetch(calls);
    render(<NotificationsPanel />);
    expect(await screen.findByText("Worker joined")).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("Worker joined in Notification Centre"));
    await waitFor(() => {
      expect(
        calls.some(
          (c) =>
            c.method === "PUT" &&
            c.url.includes("/api/notifications/prefs/worker.join") &&
            (c.body as { show_centre?: boolean })?.show_centre === false,
        ),
      ).toBe(true);
    });
  });

  it("renders Do Not Disturb and saves the toggle", async () => {
    const calls: { url: string; method: string; body?: unknown }[] = [];
    routedFetch(calls);
    render(<NotificationsPanel />);
    const dndSwitch = await screen.findByLabelText("Do Not Disturb");
    fireEvent.click(dndSwitch);
    await waitFor(() => {
      expect(
        calls.some(
          (c) =>
            c.method === "PUT" &&
            c.url === "/api/notifications/dnd" &&
            (c.body as { enabled?: boolean })?.enabled === true,
        ),
      ).toBe(true);
    });
  });
});
