import { useState } from "react";
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, cleanup, act } from "@testing-library/react";
import { Dialog, Segmented, Toggle, useMenu } from "./index";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("Toggle", () => {
  it("is a switch that says its state and answers a click", () => {
    const onChange = vi.fn();
    render(<Toggle label="Wi-Fi" checked={false} onChange={onChange} />);
    const sw = screen.getByRole("switch", { name: "Wi-Fi" });
    expect(sw).not.toBeChecked();
    fireEvent.click(sw);
    expect(onChange).toHaveBeenCalledWith(true);
  });
});

describe("Segmented", () => {
  it("marks the chosen word and reports another", () => {
    const onPick = vi.fn();
    render(<Segmented label="Icon size" options={[{ id: "small", label: "Small" }, { id: "large", label: "Large" }]} value="small" onPick={onPick} />);
    expect(screen.getByRole("group", { name: "Icon size" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Small" })).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(screen.getByRole("button", { name: "Large" }));
    expect(onPick).toHaveBeenCalledWith("large");
  });
});

function Asker({ busy = false }: { busy?: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button onClick={() => setOpen(true)}>Ask</button>
      {open && <Dialog title="Sure?" busy={busy} onClose={() => setOpen(false)} actions={<button>Yes</button>}>Words</Dialog>}
    </>
  );
}

describe("Dialog", () => {
  it("takes the focus, closes on Escape and gives the focus back", () => {
    render(<Asker />);
    const ask = screen.getByText("Ask");
    ask.focus();
    fireEvent.click(ask);
    const dialog = screen.getByRole("dialog", { name: "Sure?" });
    expect(dialog.contains(document.activeElement)).toBe(true);
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(ask);
  });

  it("stays open while its work is running", () => {
    render(<Asker busy />);
    fireEvent.click(screen.getByText("Ask"));
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });
});

function Row({ onCopy }: { onCopy: () => void }) {
  const menu = useMenu(() => [{ label: "Copy", action: onCopy }]);
  return <div data-testid="row" {...menu.bind}>Row <input aria-label="Name" />{menu.node}</div>;
}

describe("useMenu", () => {
  it("opens on right-click, but leaves a text field its own menu", () => {
    const onCopy = vi.fn();
    render(<Row onCopy={onCopy} />);
    expect(fireEvent.contextMenu(screen.getByLabelText("Name"))).toBe(true);
    expect(screen.queryByRole("menu")).toBeNull();
    fireEvent.contextMenu(screen.getByTestId("row"));
    fireEvent.click(screen.getByRole("menuitem", { name: "Copy" }));
    expect(onCopy).toHaveBeenCalledOnce();
  });

  it("opens on a long press, not when the finger moves away", () => {
    vi.useFakeTimers();
    render(<Row onCopy={() => {}} />);
    const row = screen.getByTestId("row");
    fireEvent.pointerDown(row, { pointerType: "touch", clientX: 5, clientY: 5 });
    fireEvent.pointerMove(row, { pointerType: "touch", clientX: 5, clientY: 60 });
    act(() => { vi.advanceTimersByTime(700); });
    expect(screen.queryByRole("menu")).toBeNull();
    fireEvent.pointerDown(row, { pointerType: "touch", clientX: 5, clientY: 5 });
    act(() => { vi.advanceTimersByTime(700); });
    expect(screen.getByRole("menu")).toBeInTheDocument();
  });
});
