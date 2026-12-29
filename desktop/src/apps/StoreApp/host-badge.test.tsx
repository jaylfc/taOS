// desktop/src/apps/StoreApp/host-badge.test.tsx
import { describe, it, expect, afterEach, beforeEach } from "vitest";
import { render, screen, cleanup } from "@testing-library/react";
import { AppCard } from "./index";
import type { CatalogApp, InstallTarget } from "./types";

// #760: an installed app that runs on a cluster worker must say so with the
// shared HostBadge showing the machine's NAME — never its raw host/IP —
// and an app running on the controller itself gets no badge.

const targets: InstallTarget[] = [
  { name: "local", label: "This controller", type: "local" },
  { name: "gpu-box", label: "gpu-box", type: "remote", addr: "https://192.168.1.20:8443" },
];

const v6Targets: InstallTarget[] = [
  { name: "local", label: "This controller", type: "local" },
  { name: "gpu-box", label: "gpu-box", type: "remote", addr: "https://[fd00::20]:8443" },
];

function installedApp(over: Partial<CatalogApp>): CatalogApp {
  return {
    id: "some-service",
    name: "Some Service",
    type: "service",
    version: "1.0.0",
    description: "A service",
    installed: true,
    compat: "green",
    install_method: "docker",
    ...over,
  } as CatalogApp;
}

function renderCard(runtimeHost: string | null, tgts: InstallTarget[] = targets) {
  return render(
    <AppCard
      app={installedApp({})}
      affected={0}
      onInstall={() => {}}
      onUninstall={() => {}}
      installTargets={tgts}
      runtimeHost={runtimeHost}
    />,
  );
}

beforeEach(() => {
  if (!Element.prototype.scrollTo) {
    Element.prototype.scrollTo = (() => {}) as typeof Element.prototype.scrollTo;
  }
});
afterEach(() => { cleanup(); });

describe("StoreApp installed-app host badge (#760)", () => {
  it("shows the machine name, never the raw host, for a remote install", () => {
    renderCard("192.168.1.20");
    expect(screen.getByRole("img", { name: "Hosted on gpu-box" })).toBeTruthy();
    expect(screen.queryByText(/192\.168\.1\.20/)).toBeNull();
  });

  it("shows no badge for an app running on the controller", () => {
    renderCard("127.0.0.1");
    expect(screen.queryByRole("img", { name: /hosted on/i })).toBeNull();
    expect(screen.queryByText(/on controller/i)).toBeNull();
  });

  it("matches an IPv6 target address against the bracket-free runtime host", () => {
    // The backend records runtime_host via Python's urlparse().hostname,
    // which strips the brackets ("fd00::20"); JS URL.hostname keeps them.
    renderCard("fd00::20", v6Targets);
    expect(screen.getByRole("img", { name: "Hosted on gpu-box" })).toBeTruthy();
    expect(screen.queryByText(/fd00::20/)).toBeNull();
  });

  it("matches an expanded IPv6 runtime host against a compressed target address", () => {
    // Thread 5032589145: both sides must be written in the same form
    // before comparing — expanded and compressed forms are the same address.
    renderCard("fd00:0:0:0:0:0:0:20", v6Targets);
    expect(screen.getByRole("img", { name: "Hosted on gpu-box" })).toBeTruthy();
  });

  it("shows no badge when the runtime host matches no install target", () => {
    // An unresolved address must not be passed to the badge as if it were
    // a machine name (#760: name, never URL/address).
    renderCard("10.9.9.9");
    expect(screen.queryByRole("img", { name: /hosted on/i })).toBeNull();
    expect(screen.queryByText(/10\.9\.9\.9/)).toBeNull();
  });
});
