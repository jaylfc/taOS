import { describe, it, expect } from "vitest";
import { render, screen } from "@testing-library/react";
import React from "react";
import { MobileSplitView } from "../MobileSplitView";

// The vitest setup stubs window.matchMedia to always report "no match"
// (desktop), so MobileSplitView renders its side-by-side branch here.

describe("MobileSplitView desktop layout", () => {
  it("renders detailActions in the desktop detail pane (defect A: they were mobile-only)", () => {
    render(
      <MobileSplitView
        selectedId="row-1"
        onBack={() => {}}
        listTitle="Chats"
        detailTitle="Kilo"
        detailActions={<button type="button">Open terminal</button>}
        list={<div data-testid="list-pane">list</div>}
        detail={<div data-testid="detail-pane">detail</div>}
      />,
    );

    // Both panes are visible side-by-side on desktop...
    expect(screen.getByTestId("list-pane")).toBeTruthy();
    expect(screen.getByTestId("detail-pane")).toBeTruthy();
    // ...and the detail actions are rendered, not dropped.
    expect(screen.getByRole("button", { name: "Open terminal" })).toBeTruthy();
  });

  it("renders nothing extra for detailActions when none are passed", () => {
    const { container } = render(
      <MobileSplitView
        selectedId="row-1"
        onBack={() => {}}
        listTitle="Chats"
        detailTitle="Kilo"
        list={<div data-testid="list-pane">list</div>}
        detail={<div data-testid="detail-pane">detail</div>}
      />,
    );
    expect(screen.getByTestId("detail-pane")).toBeTruthy();
    // No nav bar / action area is injected when the caller passes nothing.
    expect(container.querySelectorAll("nav").length).toBe(0);
  });
});