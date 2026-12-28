import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import React from "react";

// tsk-rjy7r4 (#137) design-round review fixes (lead msg 10293), RED-first:
// (1) the AgentPicker dropdown must be OPAQUE (the app's shell-surface token is
// rgba white 0.04, translucent, so pane content showed through the list), with
// a strong border + shadow + a z-index above pane content, and it must stay
// inside the viewport on phone (flip upward near the bottom edge);
// (2) desktop pane headers get picker room (metrics move to a footer, picker
// keeps a ~140px floor so full names show). These tests pin the AgentPicker
// half; the CompareView footer/min-width half lives in the design test file.

import { AgentPicker } from "@/apps/chat/AgentPicker";

const AGENTS = [
  { id: "agent-atlas", name: "Atlas" },
  { id: "agent-brisk", name: "Brisk" },
  { id: "agent-cinder", name: "Cinder" },
  { id: "agent-dune", name: "Dune" },
];

function rect(bottom: number): DOMRect {
  return { bottom, top: bottom - 40, left: 0, right: 120, width: 120, height: 40, x: 0, y: bottom - 40, toJSON: () => ({}) } as DOMRect;
}

describe("AgentPicker dropdown surface (msg 10293 fix 2)", () => {
  it("the open listbox is opaque with a strong border, shadow, and high z-index", async () => {
    render(React.createElement(AgentPicker, { value: "Atlas", options: AGENTS, onSelect: () => {}, label: "Agent" }));
    fireEvent.click(screen.getByRole("combobox"));
    const listbox = await screen.findByRole("listbox");
    // Opaque surface (not the translucent shell-surface), strong border, shadow.
    expect(listbox.className).toMatch(/bg-shell-bg-deep|bg-shell-bg\b/);
    expect(listbox.className).not.toMatch(/bg-shell-surface\b/);
    expect(listbox.className).toMatch(/border-shell-border-strong/);
    expect(listbox.className).toMatch(/shadow/);
    // z-index above pane content (z-50 or higher).
    expect(listbox.className).toMatch(/z-50|z-\[5\d+\]|z-\[6\d+\]|z-\[7\d+\]/);
  });

  it("the listbox opens downward when there is room below the trigger", async () => {
    render(React.createElement(AgentPicker, { value: "Atlas", options: AGENTS, onSelect: () => {}, label: "Agent" }));
    const trigger = screen.getByRole("combobox");
    vi.spyOn(trigger.parentElement as HTMLElement, "getBoundingClientRect").mockReturnValue(rect(100));
    fireEvent.click(trigger);
    const listbox = await screen.findByRole("listbox");
    expect(listbox.className).toMatch(/top-full/);
    expect(listbox.className).not.toMatch(/bottom-full/);
  });

  it("phone: the listbox flips upward when the trigger is near the viewport bottom", async () => {
    render(React.createElement(AgentPicker, { value: "Atlas", options: AGENTS, onSelect: () => {}, label: "Agent" }));
    const trigger = screen.getByRole("combobox");
    // jsdom innerHeight is 768; a trigger at bottom 700 leaves 68px below.
    vi.spyOn(trigger.parentElement as HTMLElement, "getBoundingClientRect").mockReturnValue(rect(700));
    fireEvent.click(trigger);
    const listbox = await screen.findByRole("listbox");
    expect(listbox.className).toMatch(/bottom-full/);
    expect(listbox.className).not.toMatch(/top-full/);
  });
});