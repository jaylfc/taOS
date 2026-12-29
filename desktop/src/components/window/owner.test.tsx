/** A menu goes with the window it was opened in, and with no other. */
import { act, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useProcessStore } from "@/stores/process-store";
import { ContextMenu } from "../ContextMenu";
import { MobileAppWindow } from "../mobile/MobileAppWindow";
import { WindowContent } from "../WindowContent";

const onClose = vi.fn();
const Probe = () => <ContextMenu x={1} y={1} items={[{ label: "Copy", action: vi.fn() }]} onClose={onClose} />;

vi.mock("@/hooks/use-is-mobile", () => ({ useIsMobile: () => false }));
vi.mock("@/registry/app-registry", () => ({
  getApp: () => ({ id: "probe", name: "Probe", icon: "box", component: async () => ({ default: Probe }) }),
}));

const store = () => useProcessStore.getState();
const size = { w: 800, h: 600 };

afterEach(() => {
  act(() => store().windows.forEach((w) => store().removeWindow(w.id)));
  onClose.mockClear();
});

describe.each([
  ["a desktop window", (id: string) => <WindowContent appId="probe" windowId={id} />],
  ["a phone window", (id: string) => <MobileAppWindow appId="probe" windowId={id} onClose={vi.fn()} onMinimise={vi.fn()} />],
])("a menu in %s", (_name, draw) => {
  it("closes with its own window and stays when another one is minimised", async () => {
    const own = store().openWindow("activity", size);
    const other = store().openWindow("files", size);
    expect(other).not.toBe(own);
    render(draw(own));
    await waitFor(() => expect(screen.getByRole("menu")).toBeInTheDocument());
    act(() => store().minimizeWindow(other));
    expect(onClose).not.toHaveBeenCalled();
    act(() => store().minimizeWindow(own));
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});

it("a menu of the desktop stays when a window is minimised", () => {
  const id = store().openWindow("activity", size);
  render(<Probe />);
  act(() => store().minimizeWindow(id));
  expect(onClose).not.toHaveBeenCalled();
});
