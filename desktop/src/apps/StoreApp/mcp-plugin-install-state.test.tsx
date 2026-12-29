// desktop/src/apps/StoreApp/mcp-plugin-install-state.test.tsx
import { describe, it, expect, afterEach, beforeEach } from "vitest";
import { render, screen, cleanup, fireEvent } from "@testing-library/react";
import { AppCard } from "./index";
import { MobileStore } from "./MobileStore";
import type { CatalogApp, InstallTarget } from "./types";

function plugin(over: Partial<CatalogApp>): CatalogApp {
  return {
    id: "cloudflare-mcp",
    name: "Cloudflare MCP",
    type: "plugin",
    version: "0.1.0",
    description: "Cloudflare",
    installed: false,
    compat: "green",
    install_method: "npm",
    license: "Apache-2.0",
    ...over,
  } as CatalogApp;
}

const targets: InstallTarget[] = [];

function renderCard(app: CatalogApp) {
  return render(
    <AppCard
      app={app}
      affected={0}
      onInstall={() => {}}
      onUninstall={() => {}}
      installTargets={targets}
      runtimeHost={null}
    />,
  );
}

beforeEach(() => {
  if (!Element.prototype.scrollTo) {
    Element.prototype.scrollTo = (() => {}) as typeof Element.prototype.scrollTo;
  }
});
afterEach(() => { cleanup(); });

describe("desktop and mobile Store plugin install state", () => {
  it("shows Install for an npm plugin that is not installed", () => {
    renderCard(plugin({ install_method: "npm", installed: false }));
    expect(screen.getByRole("button", { name: "Install Cloudflare MCP" })).toBeTruthy();
  });

  it("shows Uninstall for an installed npm plugin", () => {
    renderCard(plugin({ install_method: "npm", installed: true }));
    expect(screen.getByRole("button", { name: "Remove Cloudflare MCP" })).toBeTruthy();
  });

  it("shows Install for a remote plugin that is not installed", () => {
    renderCard(plugin({
      id: "hosted-mcp",
      name: "Hosted MCP",
      install_method: "remote",
      installed: false,
    }));
    expect(screen.getByRole("button", { name: "Install Hosted MCP" })).toBeTruthy();
  });

  it("mobile Get and Installed follow npm and remote plugin state", () => {
    render(
      <MobileStore
        apps={[
          plugin({ id: "cloudflare-mcp", name: "Cloudflare MCP", install_method: "npm", installed: false }),
          plugin({ id: "hosted-mcp", name: "Hosted MCP", install_method: "remote", installed: true }),
        ]}
        loading={false}
        installTargets={targets}
        selectedDevices={[]}
        onDevicesChange={() => {}}
        selectedBackends={[]}
        compatMap={new Map()}
        onInstall={() => {}}
      />,
    );
    fireEvent.click(screen.getByRole("tab", { name: "Plugins" }));
    expect(screen.getByRole("button", { name: "Install Cloudflare MCP" })).toBeTruthy();
    expect(screen.getByRole("status", { name: "Hosted MCP installed" })).toBeTruthy();
  });
});
