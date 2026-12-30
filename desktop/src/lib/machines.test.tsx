import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { HostBadge } from "@/components/HostBadge";
import { forgetComputers, loadComputers, machineLabel, machineName, type Computers } from "./machines";

const controller = { device_id: "dl-aaaa", device_name: "hearth", is_controller: true };
const desk = { device_id: "worker:deskbox:1111", device_name: "deskbox", is_controller: false };
const atDesk: Computers = { here: desk, controller };
const atController: Computers = { here: controller, controller };
const unknown: Computers = { here: null, controller };
const old: Computers = { here: null, controller: null };

function serve(body: unknown, ok = true) {
  vi.stubGlobal("fetch", vi.fn(async () => ({ ok, json: async () => body })));
}

afterEach(() => {
  forgetComputers();
  vi.unstubAllGlobals();
});

describe("machine labels", () => {
  it("shows the controller by its name with the Controller label, never local", () => {
    const row = { name: "local", ...controller };
    expect(machineLabel(row, atDesk)).toBe("hearth, Controller");
    expect(machineLabel(row, atController)).toBe("hearth, Controller, this computer");
  });

  it("says this computer only where the person sits, beside the name", () => {
    expect(machineLabel(desk, atDesk)).toBe("deskbox, this computer");
    expect(machineLabel(desk, atController)).toBe("deskbox");
    expect(machineLabel(desk, unknown)).toBe("deskbox");
  });

  it("lets the id decide when two machines share a name", () => {
    const twin = { device_id: "worker:hearth:2222", device_name: "hearth", is_controller: false };
    expect(machineLabel(twin, atController)).toBe("hearth");
  });

  it("keeps the names it is sent by an older controller, else says Controller", () => {
    expect(machineName({ name: "local" }, old)).toBe("Controller");
    expect(machineLabel({ name: "local" }, old)).toBe("Controller");
    expect(machineLabel({ name: "gpu-box" }, old)).toBe("gpu-box");
  });

  it("asks the controller who it is, and takes no answer from an older one", async () => {
    serve({ ...desk, controller });
    expect(await loadComputers()).toEqual({ here: { ...desk, controller }, controller });
    forgetComputers();
    serve({ detail: "Not Found" }, false);
    expect(await loadComputers()).toEqual(old);
  });
});

describe("HostBadge", () => {
  it("names the controller on another computer", async () => {
    serve({ ...desk, controller });
    render(<HostBadge host="controller" hostKind="controller" />);
    expect(await screen.findByLabelText("Hosted on hearth, Controller")).toHaveTextContent(/^on hearth, Controller$/);
  });

  it("adds no badge for the controller when the person sits at it", async () => {
    serve({ ...controller, controller });
    const { container } = render(<HostBadge host="local" />);
    await loadComputers();
    expect(container).toBeEmptyDOMElement();
  });

  it("says this computer beside the worker the person sits at", async () => {
    serve({ ...desk, controller });
    render(<HostBadge host="deskbox" row={desk} />);
    expect(await screen.findByLabelText("Hosted on deskbox, this computer")).toBeInTheDocument();
  });
});

describe("a paired worker may itself be called local or controller", () => {
  it("never calls a worker the controller by its name", () => {
    expect(machineLabel({ name: "local", platform: "linux" }, atController)).toBe("local");
    expect(machineLabel({ name: "controller", is_controller: false }, atController)).toBe("controller");
    expect(machineLabel({ name: "local", device_id: null, is_controller: null }, atController)).toBe("local");
  });

  it("matches nothing with a null id", () => {
    const row = { name: "local", device_id: null, device_name: "hearth", is_controller: true };
    expect(machineLabel(row, atController)).toBe("hearth, Controller");
  });

  it("badges a worker called local as a worker", async () => {
    serve({ ...desk, controller });
    const row = { name: "local", device_id: "worker:local:3333", device_name: "local", is_controller: false };
    render(<HostBadge host="local" hostKind="worker" row={row} />);
    await loadComputers();
    expect(screen.getByLabelText("Hosted on local")).toBeInTheDocument();
  });

  it("does not badge the controller as local when its row carries no flag", async () => {
    serve({ ...desk, controller });
    render(<HostBadge host="local" hostKind="worker" row={{ name: "local", platform: "local" }} />);
    await loadComputers();
    expect(await screen.findByLabelText("Hosted on hearth, Controller")).toBeInTheDocument();
  });

  it("does not take a worker called controller for the controller when there is no row", async () => {
    serve({ ...desk, controller });
    render(<HostBadge host="controller" hostKind="worker" />);
    await loadComputers();
    expect(await screen.findByLabelText("Hosted on controller")).toBeInTheDocument();
  });

  it("says this computer only by the row's id, never by its name", async () => {
    serve({ ...desk, controller });
    render(<HostBadge host="deskbox" />);
    await loadComputers();
    expect(await screen.findByLabelText("Hosted on deskbox")).toBeInTheDocument();
  });

  it("asks again while something on screen shows a name", async () => {
    vi.useFakeTimers();
    serve({ ...desk, controller });
    render(<HostBadge host="controller" hostKind="controller" />);
    await vi.advanceTimersByTimeAsync(1);
    serve({ ...desk, controller: { ...controller, device_name: "kitchen" } });
    await vi.advanceTimersByTimeAsync(31_000);
    vi.useRealTimers(); // React paints on a real tick
    await waitFor(() => expect(screen.getByRole("img")).toHaveTextContent("kitchen, Controller"));
  });
});
