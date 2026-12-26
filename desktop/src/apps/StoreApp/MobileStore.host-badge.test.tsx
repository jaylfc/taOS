// desktop/src/apps/StoreApp/MobileStore.host-badge.test.tsx
// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, cleanup } from "@testing-library/react";
import { MobileStore } from "./MobileStore";
import type { CatalogApp, InstallTarget } from "./types";

// #760 review follow-up (jaylfc): the phone store showed installed apps
// but never the machine they run on. An installed app hosted on a cluster
// worker must carry the shared HostBadge there too — the badge sits in
// the row's text column, which is flexible-width, so the row has room.

const targets: InstallTarget[] = [
  { name: "local", label: "This controller", type: "local" },
  { name: "gpu-box", label: "gpu-box", type: "remote", addr: "https://192.168.1.20:8443" },
];

function installedApp(over: Partial<CatalogApp>): CatalogApp {
  return {
    id: "some-service", name: "Some Service", type: "home", version: "1.0.0",
    description: "A service", installed: true, compat: "green", ...over,
  } as CatalogApp;
}

function renderMobile(runtimeHosts: Record<string, string | null>) {
  return render(
    <MobileStore
      apps={[installedApp({})]}
      loading={false}
      installTargets={targets}
      selectedDevices={[]}
      onDevicesChange={() => {}}
      selectedBackends={[]}
      compatMap={new Map()}
      onInstall={() => {}}
      runtimeHosts={runtimeHosts}
    />,
  );
}

beforeEach(() => {
  if (!Element.prototype.scrollTo) {
    Element.prototype.scrollTo = (() => {}) as typeof Element.prototype.scrollTo;
  }
});
afterEach(() => cleanup());

describe("MobileStore installed-app host badge (#760)", () => {
  it("badges a worker-hosted installed app with the machine name", () => {
    renderMobile({ "some-service": "192.168.1.20" });
    fireEvent.click(screen.getByRole("button", { name: "Apps" }));
    expect(screen.getByRole("img", { name: "Hosted on gpu-box" })).toBeTruthy();
    expect(screen.queryByText(/192\.168\.1\.20/)).toBeNull();
  });

  it("shows no badge for an app running on the controller", () => {
    renderMobile({ "some-service": "127.0.0.1" });
    fireEvent.click(screen.getByRole("button", { name: "Apps" }));
    expect(screen.queryByRole("img", { name: /hosted on/i })).toBeNull();
  });
});
