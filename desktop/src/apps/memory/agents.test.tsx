import { screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { button, flush, go, later, open, press } from "./test-app";

afterEach(() => vi.unstubAllGlobals());

const URL = "/api/agents/mira/memory-config";
const OLD = { strategy: "fast", layers: ["archive"] };
const off = (el: HTMLElement) => (el as HTMLButtonElement).disabled;
const radio = () => screen.getByRole("radio", { name: "Thorough" });
const facts = () => screen.getByRole("switch", { name: "Facts" });

describe("Memory agent settings", () => {
  it("keeps a dropped read out of the agent list", async () => {
    const slow = later();
    const answers: unknown[] = [slow.promise];
    await open({ [URL]: () => answers.shift() ?? OLD, [`PUT ${URL}`]: { ...OLD, strategy: "thorough" } });
    await go("Agents");
    await press(button("pip"));
    await press(button("Mira"));
    await press(radio());
    const list = within(screen.getByRole("list", { name: "Agents" }));
    expect(list.getByText("Thorough strategy")).toBeTruthy();
    slow.done(OLD);
    await flush();
    expect(list.getByText("Thorough strategy")).toBeTruthy();
    expect(list.queryByText("Fast strategy")).toBeNull();
  });

  it("takes no change while it reads again after a failed one", async () => {
    const slow = later();
    const answers: unknown[] = [OLD, slow.promise];
    const s = await open({ [URL]: () => answers.shift(), [`PUT ${URL}`]: 500 });
    await go("Agents");
    await press(facts());
    expect(off(facts())).toBe(true);
    expect(off(radio())).toBe(true);
    await press(radio());
    expect(s.sent("PUT")).toHaveLength(1);
    slow.done({ strategy: "fast", layers: ["archive", "kg"] });
    await flush();
    expect(off(facts())).toBe(false);
    expect(off(radio())).toBe(false);
  });
});
