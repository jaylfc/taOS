import { describe, it, expect, vi, afterEach } from "vitest";
import { StrictMode } from "react";
import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import { OfflineModelPanel } from "./OfflineModelPanel";

function json(obj: unknown, status = 200) {
  return new Response(JSON.stringify(obj), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("OfflineModelPanel", () => {
  afterEach(() => vi.restoreAllMocks());

  it("renders the switch and reports availability", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      json({
        available: true,
        enabled: false,
        running: false,
        healthy: false,
        model: "LFM3 1.7B (on this phone, offline)",
        licence: "Apache-2.0",
        licence_note: "Freely redistributable.",
        performance_note: "Runs on-device, no network round trip.",
      }),
    );
    render(<OfflineModelPanel />);
    const sw = await screen.findByLabelText(
      /Offline model/,
      { selector: "button" },
    );
    expect(sw).toHaveAttribute("aria-checked", "false");
    expect(screen.getByText("Freely redistributable.")).toBeInTheDocument();
    expect(
      screen.getByText("Runs on-device, no network round trip."),
    ).toBeInTheDocument();
  });

  it("says when the model is not available on this device", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      json({
        available: false,
        enabled: false,
        running: false,
        healthy: false,
        model: "",
        licence: "",
        licence_note: "",
        performance_note: "",
      }),
    );
    render(<OfflineModelPanel />);
    expect(
      await screen.findByText(
        "The offline model is not available on this device.",
      ),
    ).toBeInTheDocument();
  });

  it("PUTs the new value and reflects the server's answer", async () => {
    const spy = vi.spyOn(globalThis, "fetch").mockImplementation((_u, init) =>
      Promise.resolve(
        init?.method === "PUT"
          ? json({
              ok: true,
              status: "disabled",
              enabled: false,
              available: true,
            })
          : json({
              available: true,
              enabled: true,
              running: true,
              healthy: true,
              model: "LFM3 1.7B (on this phone, offline)",
              licence_note: "Freely redistributable.",
              performance_note: "Runs on-device, no network round trip.",
            }),
      ),
    );
    render(<OfflineModelPanel />);
    fireEvent.click(await screen.findByLabelText(/Offline model/, { selector: "button" }));
    await waitFor(() =>
      expect(
        screen.getByLabelText(/Offline model/, { selector: "button" }),
      ).toHaveAttribute("aria-checked", "false"),
    );
    const put = spy.mock.calls.find(([, i]) => i?.method === "PUT")!;
    expect(put[0]).toBe("/api/system/offline-model");
    expect(JSON.parse(String(put[1]!.body))).toEqual({ enabled: false });
  });

  it("keeps the old state and says so when the save is refused", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((_u, init) =>
      Promise.resolve(
        init?.method === "PUT"
          ? json({ detail: "forbidden" }, 403)
          : json({
              available: true,
              enabled: true,
              running: true,
              healthy: true,
              model: "LFM3 1.7B (on this phone, offline)",
            }),
      ),
    );
    render(<OfflineModelPanel />);
    fireEvent.click(await screen.findByLabelText(/Offline model/, { selector: "button" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("forbidden");
    expect(
      screen.getByLabelText(/Offline model/, { selector: "button" }),
    ).toHaveAttribute("aria-checked", "true");
  });

  const licensed = (accepted: boolean) => ({
    available: true,
    enabled: false,
    running: false,
    healthy: false,
    model: "LFM3 1.7B (on this phone, offline)",
    licence: "LFM Open License",
    licence_version: "1.0",
    licence_accepted: accepted,
    licence_note: "Read before use.",
    performance_note: "",
    model_id: "lfm3-1.7b",
    sha256: "a".repeat(64),
  });

  it("gives the Accept button the readable on-accent text, not the shared white", async () => {
    // The shared Button default stays text-white (a separate app-wide card);
    // only this panel's Accept uses the on-accent token that meets AA.
    vi.spyOn(globalThis, "fetch").mockResolvedValue(json(licensed(false)));
    render(<OfflineModelPanel />);
    const btn = await screen.findByRole("button", { name: "Accept licence" });
    expect(btn).toHaveClass("text-on-accent");
    expect(btn).not.toHaveClass("text-white");
  });

  it("shows the licence and an Accept button, switch disabled, until accepted", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(json(licensed(false)));
    render(<OfflineModelPanel />);
    expect(await screen.findByText(/LFM Open License/)).toBeInTheDocument();
    expect(screen.getByText(/1\.0/)).toBeInTheDocument();
    expect(screen.getByText("Read before use.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Accept licence" })).toBeInTheDocument();
    expect(
      screen.getByLabelText(/Offline model/, { selector: "button" }),
    ).toBeDisabled();
  });

  it("hides the button and enables the switch once accepted", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(json(licensed(true)));
    render(<OfflineModelPanel />);
    const sw = await screen.findByLabelText(/Offline model/, { selector: "button" });
    expect(sw).not.toBeDisabled();
    expect(screen.queryByRole("button", { name: "Accept licence" })).toBeNull();
  });

  it("POSTs the acceptance and enables the switch on success", async () => {
    const spy = vi.spyOn(globalThis, "fetch").mockImplementation((_u, init) =>
      Promise.resolve(
        init?.method === "POST"
          ? json({ accepted: true, exit_code: 0, message: "ok" })
          : json(licensed(false)),
      ),
    );
    render(<OfflineModelPanel />);
    fireEvent.click(await screen.findByRole("button", { name: "Accept licence" }));
    await waitFor(() =>
      expect(
        screen.getByLabelText(/Offline model/, { selector: "button" }),
      ).not.toBeDisabled(),
    );
    const post = spy.mock.calls.find(([, i]) => i?.method === "POST")!;
    expect(post[0]).toBe("/api/system/offline-model/accept-licence");
    expect(JSON.parse(String(post[1]!.body))).toEqual({
      model_id: "lfm3-1.7b",
      sha256: "a".repeat(64),
    });
  });

  it("keeps the switch disabled and shows the refusal when accept fails", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((_u, init) =>
      Promise.resolve(
        init?.method === "POST"
          ? json({ error: "sudo refused the licence helper" }, 502)
          : json(licensed(false)),
      ),
    );
    render(<OfflineModelPanel />);
    fireEvent.click(await screen.findByRole("button", { name: "Accept licence" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("sudo refused");
    expect(
      screen.getByLabelText(/Offline model/, { selector: "button" }),
    ).toBeDisabled();
  });

  const PLAIN =
    "taOS could not finish setting up the model. Try again, or open Settings > Software update to repair.";

  it("shows a pending state with progress and a disabled switch while the PUT is in flight", async () => {
    let release: (r: Response) => void = () => {};
    vi.spyOn(globalThis, "fetch").mockImplementation((_u, init) =>
      init?.method === "PUT"
        ? new Promise<Response>((r) => { release = r; })
        : Promise.resolve(json({ ...licensed(true), size_bytes: 1_000_000_000 })),
    );
    render(<OfflineModelPanel />);
    const sw = await screen.findByLabelText(/Offline model/, { selector: "button" });
    fireEvent.click(sw);
    // Until the server reports a download, a pending start is only "starting":
    // a later start of a model already on disk is quick.
    expect(await screen.findByText("Starting the model...")).toBeInTheDocument();
    expect(screen.queryByText(/Downloading the model/)).toBeNull();
    expect(screen.getByRole("progressbar")).not.toHaveAttribute("aria-valuenow");
    expect(sw).toBeDisabled();
    release(json({ status: "enabled", enabled: true }));
    await waitFor(() => expect(screen.queryByRole("progressbar")).toBeNull());
    await waitFor(() => expect(sw).not.toBeDisabled());
  });

  it("names the download size when the server reports a download without a percentage", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      json({ ...licensed(true), state: "downloading", progress: null, size_bytes: 1_000_000_000 }),
    );
    render(<OfflineModelPanel />);
    expect(await screen.findByText("Downloading the model (about 1.0 GB)...")).toBeInTheDocument();
  });

  it("clears a transient poll error once a later poll succeeds", async () => {
    // 1: downloading (starts the poller), 2: a transient 503, 3+: downloading again.
    let calls = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation(() => {
      calls += 1;
      return Promise.resolve(calls === 2 ? json({ error: "busy" }, 503)
        : json({ ...licensed(true), state: "downloading", progress: 10 * calls }));
    });
    render(<OfflineModelPanel />);
    expect(await screen.findByText("Could not load offline model status.", {}, { timeout: 4000 })).toBeInTheDocument();
    await waitFor(() => expect(calls).toBeGreaterThanOrEqual(3), { timeout: 4000 });
    await waitFor(() => expect(screen.queryByText("Could not load offline model status.")).toBeNull());
  });

  it("polls a background start and shows the percentage", async () => {
    let polls = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation((_u, init) => {
      if (init?.method === "PUT")
        return Promise.resolve(json({ status: "starting", state: "downloading" }, 202));
      polls += 1;
      return Promise.resolve(
        json(polls < 2
          ? licensed(true)
          : { ...licensed(true), state: "downloading", progress: 42 }),
      );
    });
    render(<OfflineModelPanel />);
    fireEvent.click(await screen.findByLabelText(/Offline model/, { selector: "button" }));
    expect(await screen.findByText("Downloading the model... 42%", {}, { timeout: 4000 })).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "42");
    // The idle status line must not contradict the bar.
    expect(screen.queryByText("Stopped.")).toBeNull();
    expect(
      screen.getByLabelText(/Offline model/, { selector: "button" }),
    ).toBeDisabled();
  });

  it("shows a plain error with the raw helper text collapsed under Details", async () => {
    const raw = "sudo refused the licence helper: sudo: a password is required";
    vi.spyOn(globalThis, "fetch").mockImplementation((_u, init) =>
      Promise.resolve(
        init?.method === "POST"
          ? json({ error: raw }, 502)
          : json(licensed(false)),
      ),
    );
    render(<OfflineModelPanel />);
    fireEvent.click(await screen.findByRole("button", { name: "Accept licence" }));
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText(PLAIN)).toBeVisible();
    expect(within(alert).getByText(raw)).not.toBeVisible();
    const details = alert.querySelector("details")!;
    expect(details.open).toBe(false);
    fireEvent.click(within(alert).getByText("Details"));
    expect(details.open).toBe(true);
    expect(within(alert).getByText(raw)).toBeVisible();
  });

  it("finishes loading inside React.StrictMode", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(json(licensed(true)));
    render(<StrictMode><OfflineModelPanel /></StrictMode>);
    expect(
      await screen.findByLabelText(/Offline model/, { selector: "button" }),
    ).toBeInTheDocument();
  });

  it("describes the model without a double-dash", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(json(licensed(true)));
    render(<OfflineModelPanel />);
    await screen.findByLabelText(/Offline model/, { selector: "button" });
    expect(document.body.textContent).not.toMatch(/ -- /);
  });

  it("accept shows body.details, not the short error, under Details", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((_u, init) =>
      Promise.resolve(
        init?.method === "POST"
          ? json({ error: "short", details: "full helper output line 1\nline 2" }, 502)
          : json(licensed(false)),
      ),
    );
    render(<OfflineModelPanel />);
    fireEvent.click(await screen.findByRole("button", { name: "Accept licence" }));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("full helper output line 1");
    expect(alert.textContent).not.toContain("short");
  });
});
