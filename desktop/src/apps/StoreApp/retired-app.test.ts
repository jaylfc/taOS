import { describe, expect, it } from "vitest";
import { inSection, SECTIONS } from "./sections";
import type { CatalogApp } from "./types";

const app = (more: Partial<CatalogApp>): CatalogApp => ({
  id: "farfalle", name: "Farfalle", type: "service", version: "main", description: "", installed: true, compat: "green", ...more,
});
const shownIn = (a: CatalogApp) => SECTIONS.filter((s) => inSection(a, s.id)).map((s) => s.id);

describe("an installed app that left the catalogue", () => {
  it("is under Installed only, so it can be removed but not found as an offer", () => {
    expect(shownIn(app({ retired: true }))).toEqual(["installed"]);
  });
  it("is nowhere once it is removed", () => {
    expect(shownIn(app({ retired: true, installed: false }))).toEqual([]);
  });
  it("changes nothing for an app of the catalogue", () => {
    expect(shownIn(app({}))).toEqual(["discover", "apps", "installed"]);
  });
});
