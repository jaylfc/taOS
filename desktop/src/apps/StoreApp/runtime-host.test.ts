// desktop/src/apps/StoreApp/runtime-host.test.ts
import { describe, it, expect, vi, afterEach } from "vitest";
import { resolveRuntimeHostName, normalizeHostAddress, fetchInstallTargets, fetchRuntimeHosts } from "./runtime-host";
import type { InstallTarget } from "./types";

// #760 review follow-up: the address-to-name lookup moves out of AppCard
// into this helper so desktop and mobile resolve a runtime host the same
// way, and both sides of the comparison are written in the same form —
// an expanded IPv6 address must match the compressed form (and the other
// way round), not just differ by brackets.

const targets: InstallTarget[] = [
  { name: "local", label: "This controller", type: "local" },
  { name: "gpu-box", label: "gpu-box", type: "remote", addr: "https://192.168.1.20:8443" },
  { name: "v6-box", label: "v6-box", friendly_name: "V6 Machine", type: "remote", addr: "https://[fd00::20]:8443" },
];

describe("resolveRuntimeHostName (#760)", () => {
  it("resolves an IPv4 runtime host to the target's name", () => {
    expect(resolveRuntimeHostName("192.168.1.20", targets)).toBe("gpu-box");
  });

  it("matches an expanded IPv6 runtime host against a compressed target address", () => {
    expect(resolveRuntimeHostName("fd00:0:0:0:0:0:0:20", targets)).toBe("V6 Machine");
    expect(resolveRuntimeHostName("fd00:0000:0000:0000:0000:0000:0000:0020", targets)).toBe("V6 Machine");
  });

  it("matches a compressed IPv6 runtime host against an expanded target address", () => {
    const expanded: InstallTarget[] = [
      { name: "local", label: "This controller", type: "local" },
      { name: "v6-box", label: "v6-box", type: "remote", addr: "https://[fd00:0:0:0:0:0:0:20]:8443" },
    ];
    expect(resolveRuntimeHostName("fd00::20", expanded)).toBe("v6-box");
    expect(resolveRuntimeHostName("[fd00::20]", expanded)).toBe("v6-box");
  });

  it("gives no name when two targets share the host, rather than the wrong one", () => {
    const shared: InstallTarget[] = [
      { name: "worker-a", label: "worker-a", type: "remote", addr: "https://gateway:8443" },
      { name: "worker-b", label: "worker-b", type: "remote", addr: "https://gateway:9443" },
    ];
    expect(resolveRuntimeHostName("gateway", shared)).toBeNull();
  });

  it("still gives the name when the same machine is listed twice", () => {
    const twice: InstallTarget[] = [
      { name: "gpu-box", label: "gpu-box", type: "remote", addr: "https://gateway:8443" },
      { name: "gpu-box", label: "gpu-box", type: "remote", addr: "https://gateway:9443" },
    ];
    expect(resolveRuntimeHostName("gateway", twice)).toBe("gpu-box");
  });

  it("treats the expanded loopback as the controller (no badge)", () => {
    expect(resolveRuntimeHostName("0:0:0:0:0:0:0:1", targets)).toBeNull();
    expect(resolveRuntimeHostName("::1", targets)).toBeNull();
    expect(resolveRuntimeHostName("127.0.0.1", targets)).toBeNull();
    expect(resolveRuntimeHostName("localhost", targets)).toBeNull();
  });

  it("returns null for an address that matches no target", () => {
    expect(resolveRuntimeHostName("fd00::99", targets)).toBeNull();
    expect(resolveRuntimeHostName(null, targets)).toBeNull();
  });
});

describe("normalizeHostAddress (#760)", () => {
  it("writes expanded and compressed IPv6 in one canonical form", () => {
    expect(normalizeHostAddress("fd00:0:0:0:0:0:0:20")).toBe(normalizeHostAddress("fd00::20"));
    expect(normalizeHostAddress("[FD00::0020]")).toBe(normalizeHostAddress("fd00::20"));
  });
});

describe("install-targets / runtime-host fetches (#760)", () => {
  afterEach(() => { vi.unstubAllGlobals(); });

  it("returns the targets list on success and null on failure", async () => {
    vi.stubGlobal("fetch", vi.fn(async () =>
      new Response(JSON.stringify(targets), { status: 200, headers: { "content-type": "application/json" } })));
    await expect(fetchInstallTargets()).resolves.toEqual(targets);
    vi.stubGlobal("fetch", vi.fn(async () => new Response("no", { status: 503 })));
    await expect(fetchInstallTargets()).resolves.toBeNull();
  });

  it("maps installed entries to their runtime hosts, null on failure", async () => {
    vi.stubGlobal("fetch", vi.fn(async () =>
      new Response(JSON.stringify({ installed: [
        { app_id: "a", runtime_host: "192.168.1.20" },
        { app_id: "b", runtime_host: null },
      ] }), { status: 200, headers: { "content-type": "application/json" } })));
    await expect(fetchRuntimeHosts()).resolves.toEqual({ a: "192.168.1.20", b: null });
    vi.stubGlobal("fetch", vi.fn(async () => { throw new Error("down"); }));
    await expect(fetchRuntimeHosts()).resolves.toBeNull();
  });
});
