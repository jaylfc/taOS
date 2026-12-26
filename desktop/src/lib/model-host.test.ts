import { describe, it, expect } from "vitest";
import { uniqueModelHost } from "./model-host";

// #760 follow-up: a saved model id can exist on more than one host (the
// catalog keeps one entry per host). Badging the first match can name the
// wrong machine, so the badge may only be shown when every entry for the
// id agrees on a single host.

const entry = (id: string, host: string, hostKind: "controller" | "worker" | "cloud") => ({
  id,
  host,
  hostKind,
});

describe("uniqueModelHost (#760)", () => {
  it("returns null for an unknown id", () => {
    expect(uniqueModelHost([entry("a", "gpu-box", "worker")], "nope")).toBeNull();
  });

  it("returns the host when the id lives on exactly one host", () => {
    expect(uniqueModelHost([entry("a", "gpu-box", "worker")], "a")).toEqual({
      host: "gpu-box",
      hostKind: "worker",
    });
  });

  it("returns the host when the id repeats on the same host", () => {
    const models = [entry("a", "gpu-box", "worker"), entry("a", "gpu-box", "worker")];
    expect(uniqueModelHost(models, "a")).toEqual({ host: "gpu-box", hostKind: "worker" });
  });

  it("returns null when the id lives on two different workers", () => {
    const models = [entry("a", "gpu-box", "worker"), entry("a", "gpu-box-2", "worker")];
    expect(uniqueModelHost(models, "a")).toBeNull();
  });

  it("returns null when the id exists on the controller and a worker", () => {
    const models = [entry("a", "", "controller"), entry("a", "gpu-box", "worker")];
    expect(uniqueModelHost(models, "a")).toBeNull();
  });
});
