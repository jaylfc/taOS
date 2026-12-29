import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useRowMenu } from "./row-menu";

afterEach(() => vi.useRealTimers());

function Row({ run }: { run: () => void }) {
  const { bind, menu } = useRowMenu(() => [{ label: "Do", action: () => {} }]);
  return (<div {...bind}><button onClick={run}>Row</button>{menu}</div>);
}

// A long press that ends cancelled, or with no click at all, leaves nothing to swallow.
it.each(["cancelled", "without a click"])("does not swallow the next Enter: %s", async (how) => {
  vi.useFakeTimers();
  const run = vi.fn();
  render(<Row run={run} />);
  const row = screen.getByRole("button", { name: "Row" });
  fireEvent.pointerDown(row, { pointerType: "touch" });
  await act(() => vi.advanceTimersByTimeAsync(600));
  fireEvent.keyDown(screen.getByRole("menu"), { key: "Escape" });
  if (how === "cancelled") fireEvent.pointerCancel(row);
  else fireEvent.keyDown(row, { key: "Enter" });
  fireEvent.click(row);
  expect(run).toHaveBeenCalledOnce();
});
