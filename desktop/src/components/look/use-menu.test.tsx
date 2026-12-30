import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useMenu } from "./use-menu";

afterEach(() => vi.useRealTimers());

function Thing({ run }: { run: () => void }) {
  const { bind, node } = useMenu(() => [{ label: "Do", action: () => {} }]);
  return (<div {...bind}><button onClick={run}>Row</button>{node}</div>);
}

// A long press that ends cancelled, or with no click at all, leaves nothing to swallow.
it.each(["cancelled", "without a click"])("does not swallow the next Enter: %s", async (how) => {
  vi.useFakeTimers();
  const run = vi.fn();
  render(<Thing run={run} />);
  const row = screen.getByRole("button", { name: "Row" });
  fireEvent.pointerDown(row, { pointerType: "touch" });
  await act(() => vi.advanceTimersByTimeAsync(600));
  fireEvent.keyDown(screen.getByRole("menu"), { key: "Escape" });
  if (how === "cancelled") fireEvent.pointerCancel(row);
  else fireEvent.keyDown(row, { key: "Enter" });
  fireEvent.click(row);
  expect(run).toHaveBeenCalledOnce();
});

it("opens only the menu of the inner thing with the menu key", () => {
  function Outer() {
    const { bind, node } = useMenu(() => [{ label: "Day", action: () => {} }]);
    return (<div {...bind}><Thing run={() => {}} />{node}</div>);
  }
  render(<Outer />);
  fireEvent.keyDown(screen.getByRole("button", { name: "Row" }), { key: "ContextMenu" });
  expect(screen.getAllByRole("menuitem").map((m) => m.textContent)).toEqual(["Do"]);
});

it("stops the browser's menu that follows the released menu key, once", async () => {
  vi.useFakeTimers();
  render(<Thing run={() => {}} />);
  fireEvent.keyDown(screen.getByRole("button", { name: "Row" }), { key: "ContextMenu" });
  const item = screen.getByRole("menuitem");
  fireEvent.keyUp(item, { key: "ContextMenu" });
  expect(fireEvent.contextMenu(item)).toBe(false); // false: the browser shows nothing
  expect(screen.getByRole("menuitem")).toBeInTheDocument();
  await act(() => vi.advanceTimersByTimeAsync(10));
  expect(fireEvent.contextMenu(document.body)).toBe(true);
});
