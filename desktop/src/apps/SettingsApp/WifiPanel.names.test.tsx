/** Whose Wi-Fi it is, and the question before anything that can cut the way to taOS. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { WifiPanel } from "./WifiPanel";
import { forgetComputers } from "@/lib/machines";

const hearth = { device_id: "c1", device_name: "hearth", is_controller: true };
const wifi = {
  available: true, wifi_enabled: true, devices: [{ path: "/1", iface: "wlan0", state: 100 }],
  access_points: [
    { ssid: "HomeNet", strength: 80, frequency: 2437, secured: true, active: true },
    { ssid: "Neighbour", strength: 40, frequency: 2437, secured: true, active: false },
  ],
};
let computers: unknown;
let state: unknown;
let posts: { url: string; body: unknown }[];

beforeEach(() => {
  forgetComputers();
  computers = { controller: hearth };
  state = wifi;
  posts = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (url, init) => {
    if (init?.method === "POST") posts.push({ url: String(url), body: JSON.parse(String(init.body)) });
    const known = String(url) === "/api/cluster/this-computer";
    return new Response(JSON.stringify(known ? computers : init?.method === "POST" ? { ok: true } : state));
  });
});
afterEach(() => { vi.restoreAllMocks(); forgetComputers(); });

const click = (el: HTMLElement) => act(async () => { fireEvent.click(el); });
const dialog = () => screen.getByRole("dialog");
const menu = async (network: string, item: string) => {
  fireEvent.contextMenu(screen.getByText(network));
  await click(await screen.findByRole("menuitem", { name: item }));
};

describe("whose Wi-Fi it is", () => {
  it("names the controller", async () => {
    render(<WifiPanel />);
    expect(await screen.findByText("Wi-Fi of hearth")).toBeInTheDocument();
  });

  it("says the controller while its name is not known", async () => {
    computers = {};
    state = { available: false, wifi_enabled: null, devices: [], access_points: [] };
    render(<WifiPanel />);
    expect(await screen.findByText("Wi-Fi of the controller")).toBeInTheDocument();
    expect(screen.getByText("Wi-Fi controls need NetworkManager, which is not running on the controller.")).toBeInTheDocument();
  });

  it("stays plain on that very machine", async () => {
    computers = { device_id: "c1", device_name: "hearth", controller: hearth };
    render(<WifiPanel />);
    await screen.findByText("HomeNet");
    expect(await screen.findByText("Wi-Fi")).toBeInTheDocument();
    expect(screen.queryByText(/Wi-Fi of/)).toBeNull();
  });
});

describe("asks first and names the machine", () => {
  const cases = [
    ["turning Wi-Fi off", "Turn off Wi-Fi of hearth?", "Turn off", () => click(screen.getByRole("switch", { name: "Wi-Fi" })),
      { url: "/api/hardware/wifi/enabled", body: { enabled: false } }],
    ["disconnecting", "Disconnect hearth from HomeNet?", "Disconnect", () => click(screen.getByRole("button", { name: "Disconnect from HomeNet" })),
      { url: "/api/hardware/wifi/disconnect", body: { iface: "wlan0" } }],
    ["forgetting", "Forget HomeNet on hearth?", "Forget", () => menu("HomeNet", "Forget this network"),
      { url: "/api/hardware/wifi/forget", body: { ssid: "HomeNet" } }],
  ] as const;

  it.each(cases)("%s", async (_name, title, word, start, request) => {
    render(<WifiPanel />);
    await screen.findByText("Wi-Fi of hearth");
    await screen.findByText("HomeNet");
    await start();
    expect(dialog()).toHaveAccessibleName(title);
    expect(dialog()).toHaveTextContent("You may lose the connection to taOS.");
    expect(within(dialog()).getByRole("button", { name: "Cancel" })).toHaveFocus();
    await click(within(dialog()).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    await start();
    await act(async () => { fireEvent.keyDown(document.activeElement!, { key: "Escape" }); });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(posts).toEqual([]);
    await start();
    await click(within(dialog()).getByRole("button", { name: word }));
    expect(posts).toEqual([request]);
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

it("turning Wi-Fi on asks nothing", async () => {
  state = { ...wifi, wifi_enabled: false, access_points: [] };
  render(<WifiPanel />);
  await click(await screen.findByRole("switch", { name: "Wi-Fi" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(posts).toEqual([{ url: "/api/hardware/wifi/enabled", body: { enabled: true } }]);
});

it("offers Forget only for the connected network, the only one known to be saved", async () => {
  render(<WifiPanel />);
  await screen.findByText("Neighbour");
  fireEvent.contextMenu(screen.getByText("Neighbour"));
  expect(await screen.findByRole("menuitem", { name: "Join" })).toBeInTheDocument();
  expect(screen.queryByRole("menuitem", { name: /Forget/ })).toBeNull();
});

it("says when a network could not be forgotten", async () => {
  render(<WifiPanel />);
  await screen.findByText("HomeNet");
  vi.mocked(fetch).mockImplementation(async (_url, init) =>
    init?.method === "POST" ? new Response(JSON.stringify({ error: "write_failed" }), { status: 502 }) : new Response(JSON.stringify(wifi)));
  await menu("HomeNet", "Forget this network");
  await click(within(dialog()).getByRole("button", { name: "Forget" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Forget failed: write_failed");
});

it("can neither forget nor disconnect again while it is forgetting", async () => {
  render(<WifiPanel />);
  await screen.findByText("HomeNet");
  let answer!: (r: Response) => void;
  const usual = vi.mocked(fetch).getMockImplementation()!;
  vi.mocked(fetch).mockImplementation((url, init) =>
    init?.method === "POST" ? new Promise<Response>((done) => { answer = done; }) : usual(url, init));
  await menu("HomeNet", "Forget this network");
  await click(within(dialog()).getByRole("button", { name: "Forget" }));
  expect(screen.getByRole("button", { name: "Disconnect from HomeNet" })).toBeDisabled();
  fireEvent.contextMenu(screen.getByText("HomeNet"));
  for (const name of ["Forget this network", "Disconnect"]) {
    const item = await screen.findByRole("menuitem", { name });
    expect(item.hasAttribute("disabled") || item.getAttribute("aria-disabled") === "true").toBe(true);
  }
  await act(async () => { answer(new Response(JSON.stringify({ ok: true }))); });
  expect(await screen.findByRole("button", { name: "Disconnect from HomeNet" })).toBeEnabled();
});
