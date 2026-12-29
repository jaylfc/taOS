/** The Store while answers come late, a question is changed, or nothing more
 *  is going to happen. */
import { describe, it, expect, vi, afterEach } from "vitest";
import { act, cleanup, fireEvent, render, renderHook, screen } from "@testing-library/react";
import { useState } from "react";
import { useStoreData } from "./use-store-data";
import { DeviceFilter } from "./DeviceSheet";
import { StoreShell } from "./StoreShell";
import { StoreApp } from "./index";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers(); window.localStorage.clear(); });

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const settle = () => act(async () => {});
const TARGETS = [
  { name: "local", label: "Controller", type: "local" as const },
  { name: "gpu-box", label: "gpu-box", type: "remote" as const },
];
const APPS = [{ id: "searx", name: "SearX", type: "service", version: "1", description: "Search", installed: false, install_method: "docker" }];

describe("what is said about the apps", () => {
  const entry = (update_available: boolean) => ({ apps: [{ id: "mail", version: "1", installed: true, update_available }] });

  it("an older answer does not replace the one Try again brought", async () => {
    const held: Array<(body: unknown) => Promise<void>> = [];
    vi.stubGlobal("fetch", vi.fn((url: string) => {
      if (url === "/api/apps/optional/catalog") {
        return new Promise<Response>((done) => held.push((body) => act(async () => { done(json(body)); })));
      }
      return Promise.resolve(new Response(null, { status: 404 }));
    }));
    const { result } = renderHook(() => useStoreData());
    await settle();
    act(() => result.current.retry());
    await held[1]!(entry(true));
    await held[0]!(entry(false));
    expect(result.current.optionalCatalog[0]!.update_available).toBe(true);
  });

  it("a filter chosen before the machines were known stays chosen", async () => {
    window.localStorage.setItem("taos.store.filter.anon.default", JSON.stringify({ devices: ["gpu-box"], backends: ["docker"] }));
    let asked = 0;
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (url === "/api/store/catalog") return json(APPS);
      if (url === "/api/cluster/install-targets") return ++asked === 1 ? json({}, 503) : json(TARGETS);
      return new Response(null, { status: 404 });
    }));
    const { result } = renderHook(() => useStoreData());
    await settle();
    act(() => result.current.setSelectedDevices(["local"]));
    act(() => result.current.handleInstall("searx"));
    await settle();
    expect(result.current.selectedDevices).toEqual(["local"]);
    // the filter nobody touched is still brought back, and both are kept
    expect(result.current.selectedBackends).toEqual(["docker"]);
    expect(JSON.parse(window.localStorage.getItem("taos.store.filter.anon.default")!)).toEqual({ devices: ["local"], backends: ["docker"] });
  });
});

describe("where an app runs", () => {
  it("is not put back by a read asked before the app was installed", async () => {
    const held: Array<(body: unknown) => Promise<void>> = [];
    let asked = 0;
    vi.stubGlobal("fetch", vi.fn((url: string) => {
      if (url !== "/api/store/installed-v2") return Promise.resolve(new Response(null, { status: 404 }));
      if (asked++ > 0) return Promise.resolve(json({}, 503));
      return new Promise<Response>((done) => held.push((body) => act(async () => { done(json(body)); })));
    }));
    const { result } = renderHook(() => useStoreData());
    await settle();
    act(() => result.current.handleInstall("searx"));
    await settle();
    await held[0]!({ installed: [{ app_id: "searx", runtime_host: "old-box" }] });
    expect(result.current.runtimeHosts.searx).toBeUndefined();
  });
});

describe("the phone's device filter", () => {
  function Filter() {
    const [selected, setSelected] = useState(["local"]);
    return <DeviceFilter installTargets={TARGETS} selected={selected} onChange={setSelected} />;
  }

  it("keeps the focus in the sheet after Clear, so Escape still closes it", () => {
    render(<Filter />);
    fireEvent.click(screen.getByRole("button", { name: /filter by device/i }));
    const clear = screen.getByRole("button", { name: "Clear" });
    clear.focus();
    fireEvent.click(clear);
    expect(screen.getByRole("dialog")).toContainElement(document.activeElement as HTMLElement);
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

describe("where the footer says installs go", () => {
  it("is the chosen device on a list, and the controller on Discover", () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(null, { status: 404 })));
    render(<StoreShell apps={APPS as any} loading={false} installTargets={TARGETS} selectedDevices={["gpu-box"]}
      onDevicesChange={() => {}} selectedBackends={[]} compatMap={new Map()} onInstall={() => {}} />);
    const footer = () => screen.getByRole("group", { name: /installs go here/i });
    expect(footer()).toHaveTextContent("Controller");
    fireEvent.click(screen.getByRole("button", { name: "Apps" }));
    expect(footer()).toHaveTextContent("gpu-box");
    fireEvent.click(screen.getByRole("button", { name: "Discover" }));
    expect(footer()).toHaveTextContent("Controller");
    // a search from Discover is a list
    fireEvent.change(screen.getByRole("searchbox", { name: "Search the Store" }), { target: { value: "sea" } });
    expect(footer()).toHaveTextContent("gpu-box");
  });

  const open = () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(null, { status: 404 })));
    render(<StoreShell apps={APPS as any} loading={false} installTargets={TARGETS} selectedDevices={["gpu-box"]}
      onDevicesChange={() => {}} selectedBackends={[]} compatMap={new Map()} onInstall={() => {}} />);
    return () => screen.getByRole("group", { name: /installs go here/i });
  };

  it("is the controller on Studios, which installs there, and the list's on a search", () => {
    const footer = open();
    fireEvent.click(screen.getByRole("button", { name: "Studios" }));
    expect(footer()).toHaveTextContent("Controller");
    fireEvent.change(screen.getByRole("searchbox", { name: "Search the Store" }), { target: { value: "sea" } });
    expect(footer()).toHaveTextContent("gpu-box");
  });

  it("stays the controller on a search of the themes, which lists no apps", () => {
    const footer = open();
    fireEvent.click(screen.getByRole("button", { name: "Themes" }));
    fireEvent.change(screen.getByRole("searchbox", { name: "Search the Store" }), { target: { value: "sea" } });
    expect(footer()).toHaveTextContent("Controller");
  });

  it("is the machine picked on an app's page", () => {
    const footer = open();
    fireEvent.click(screen.getByRole("button", { name: "Apps" }));
    fireEvent.click(screen.getByRole("button", { name: "SearX" }));
    expect(footer()).toHaveTextContent("gpu-box");
    fireEvent.change(screen.getByRole("combobox", { name: "Install on" }), { target: { value: "local" } });
    expect(footer()).toHaveTextContent("Controller");
  });
});

describe("waiting for a base image", () => {
  const HERMES = { id: "hermes", name: "Hermes", type: "agent-framework", version: "1", description: "Gateway", installed: false };
  let looks = 0;

  async function install(status: (look: number) => string | null) {
    looks = 0;
    vi.useFakeTimers();
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (url === "/api/store/catalog") return json([HERMES]);
      if (url === "/api/store/install-v2") return json({ ok: true, prefetch: "started" });
      if (url === "/api/agent-image/status") {
        const said = status(looks++);
        return said === null ? json({}, 502) : json({ status: said });
      }
      return new Response(null, { status: 404 });
    }));
    render(<StoreApp windowId="t" />);
    await settle();
    fireEvent.click(screen.getByRole("button", { name: /^agents$/i }));
    fireEvent.click(screen.getByRole("button", { name: /install hermes/i }));
    await settle();
  }
  const wait = (seconds: number) => act(async () => { await vi.advanceTimersByTimeAsync(seconds * 1000); });

  it.each([["idle", "idle"], ["not answering", null]])("ends when the status stays %s", async (_, said) => {
    await install(() => said);
    await wait(300);
    const after = looks;
    await wait(300);
    expect(looks).toBe(after);
    expect(screen.queryByText(/downloading base image|base image ready/i)).toBeNull();
  });

  it("waits through an idle start and follows the download", async () => {
    await install((n) => (n < 10 ? "idle" : n < 200 ? "downloading" : "done"));
    await wait(30);
    expect(screen.getByText(/downloading base image/i)).toBeInTheDocument();
    await wait(600);
    expect(screen.getByText(/base image ready/i)).toBeInTheDocument();
  });
});
