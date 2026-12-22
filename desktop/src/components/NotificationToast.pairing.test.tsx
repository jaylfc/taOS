import { act, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { NotificationToasts } from "./NotificationToast";
import { useDevicePairingStore } from "@/stores/device-pairing-store";
import { useNotificationStore } from "@/stores/notification-store";

const add = (title: string, pairId?: string) =>
  useNotificationStore.getState().addNotification({
    source: "pair_requests",
    title,
    body: "wants to connect",
    level: "warning",
    ...(pairId ? { data: { pair_request_id: pairId } } : {}),
  });

beforeEach(() => {
  useNotificationStore.setState({ notifications: [] });
  useDevicePairingStore.setState({ open: null, gone: [] });
});

describe("pairing toasts", () => {
  it("are not shown for the request the dialog holds, and leave when it ends", () => {
    useDevicePairingStore.setState({ open: "r1" });
    render(<NotificationToasts />);
    act(() => {
      add("Held by the dialog", "r1");
      add("Another one", "r2");
      add("Not about pairing");
    });
    expect(screen.queryByText("Held by the dialog")).toBeNull();
    expect(screen.getByText("Another one")).toBeTruthy();
    expect(screen.getByText("Not about pairing")).toBeTruthy();
    act(() => useDevicePairingStore.getState().ended("r2"));
    expect(screen.queryByText("Another one")).toBeNull();
    expect(screen.getByText("Not about pairing")).toBeTruthy();
  });
});
