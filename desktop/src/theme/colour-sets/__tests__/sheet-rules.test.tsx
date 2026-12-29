/** colour-sets.css against what the app really renders: does a rule reach the element? */
import { readFileSync } from "node:fs";
import path from "node:path";
import { render } from "@testing-library/react";
import { Switch } from "@/components/ui/switch";

const sheet = readFileSync(path.resolve(__dirname, "../colour-sets.css"), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
const rules = [...sheet.matchAll(/([^{}]+)\{([^}]*)\}/g)].map(([, selectors, body]) => ({
  selectors: selectors!.split(",").map((s) => s.trim().replace(/:hover$/, "")),
  body: body!,
}));
const reaches = (el: Element, declaration: string) =>
  rules.some((r) => r.body.includes(declaration) && r.selectors.some((s) => el.matches(s)));
const draw = (html: string) => {
  document.body.innerHTML = html;
  return document.body.querySelector("[data-probe]")!;
};

beforeEach(() => {
  document.documentElement.dataset.colourSet = "graphite-mono";
  document.documentElement.dataset.scheme = "light";
});
afterEach(() => {
  delete document.documentElement.dataset.colourSet;
  delete document.documentElement.dataset.scheme;
  document.body.innerHTML = "";
});

describe("the knob on a switch that is on", () => {
  it("takes the on-accent colour, so it shows on a nearly white accent", () => {
    const { container } = render(<Switch checked aria-label="x" />);
    expect(reaches(container.querySelector("span")!, "background-color: var(--color-on-accent)")).toBe(true);
  });
  it("stays as it is when the switch is off", () => {
    const { container } = render(<Switch checked={false} aria-label="x" />);
    expect(reaches(container.querySelector("span")!, "background-color: var(--color-on-accent)")).toBe(false);
  });
  it("is found in a hand-made toggle too", () => {
    const knob = draw(`<button class="bg-accent"><span data-probe class="bg-white"></span></button>`);
    expect(reaches(knob, "background-color: var(--color-on-accent)")).toBe(true);
  });
});

describe("accent words on a light ground", () => {
  it.each([
    `<a data-probe class="text-accent">a</a>`,
    `<a data-probe class="text-accent/70">a</a>`,
    `<a data-probe class="hover:text-accent">a</a>`,
    `<a data-probe style="color: var(--color-accent)">a</a>`,
  ])("are darkened however they are spelled: %s", (html) => {
    expect(reaches(draw(html), "color: var(--color-accent-strong)")).toBe(true);
  });
});
