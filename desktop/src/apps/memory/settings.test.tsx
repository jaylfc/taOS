import { fireEvent, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { button, flush, go, later, open, press } from "./test-app";

afterEach(() => vi.unstubAllGlobals());

const UNSURE = "Could not confirm whether the change was saved";
const HELD = "Shown now is what the controller has.";
const SETTINGS = "/api/memory/settings";
const field = () => screen.getByLabelText("Retention hot threshold") as HTMLInputElement;
const change = async () => {
  fireEvent.change(field(), { target: { value: "0.1" } });
  await flush();
  await press(button("Save settings"));
};

describe("Memory settings, what is certain", () => {
  it("lists a model a provider names as plain text", async () => {
    await open({ "/api/providers": [{ name: "cloud", models: ["custom-chat", { id: "qwen3:4b" }] }] });
    await go("Settings");
    await press(button("Change the memory model"));
    const box = within(screen.getByRole("dialog"));
    expect(box.getByRole("button", { name: "custom-chat" })).toBeTruthy();
    expect(box.getByRole("button", { name: "qwen3:4b" })).toBeTruthy();
  });

  it("calls a lost answer unconfirmed, and clears that once it has read again", async () => {
    const slow = later();
    const answers: unknown[] = [{ retention_hot_threshold: 0.8 }, slow.promise];
    await open({ [SETTINGS]: () => answers.shift(), [`PUT ${SETTINGS}`]: new Error("lost") });
    await go("Settings");
    await change();
    expect(screen.getByRole("alert").textContent).toContain(UNSURE);
    expect(document.body.textContent).not.toContain("Not saved");
    slow.done({ retention_hot_threshold: 0.1 });
    await flush();
    expect(screen.queryByText(new RegExp(UNSURE))).toBeNull();
    expect(screen.getByText(HELD)).toBeTruthy();
    expect(field().value).toBe("0.1");
  });

  it("keeps the doubt when reading again fails too", async () => {
    const answers: unknown[] = [{ retention_hot_threshold: 0.8 }, 500];
    await open({ [SETTINGS]: () => answers.shift(), [`PUT ${SETTINGS}`]: new Error("lost") });
    await go("Settings");
    await change();
    expect(screen.getByText(new RegExp(UNSURE))).toBeTruthy();
    expect(screen.queryByText(HELD)).toBeNull();
  });

  it("says not saved when the controller turned the change down", async () => {
    await open({ [`PUT ${SETTINGS}`]: 400 });
    await go("Settings");
    await change();
    expect(screen.getByRole("alert").textContent).toContain("Not saved");
  });

  it("does the same for the memory model", async () => {
    const slow = later();
    const answers: unknown[] = [{ model: null, supported: true }, slow.promise];
    await open({ "/api/memory/model": () => answers.shift(), "PUT /api/memory/model": new Error("lost") });
    await go("Settings");
    await press(button("Change the memory model"));
    const box = within(screen.getByRole("dialog"));
    await press(box.getByRole("button", { name: "phi4" }));
    expect(box.getByText(new RegExp(UNSURE))).toBeTruthy();
    slow.done({ model: "phi4", supported: true });
    await flush();
    expect(box.queryByText(new RegExp(UNSURE))).toBeNull();
  });
});
