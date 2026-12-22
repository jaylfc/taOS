import { renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useEventStream } from "@/hooks/use-event-stream";
import { useDevicesChanged } from "../devices-changed";

let send: (data: string) => void = () => {};

class FakeSource {
  onmessage: ((e: MessageEvent) => void) | null = null;
  onerror = null;
  onopen = null;
  readyState = 1;
  constructor() {
    send = (data) => this.onmessage?.({ data } as MessageEvent);
  }
  addEventListener() {}
  close() {}
}

afterEach(() => vi.unstubAllGlobals());

describe("device events", () => {
  it("make every device list read itself again", () => {
    vi.stubGlobal("EventSource", FakeSource);
    const reload = vi.fn();
    renderHook(() => {
      useEventStream(true);
      useDevicesChanged(reload);
    });
    for (const [n, type] of ["device.added", "device.removed", "device.changed"].entries()) {
      send(JSON.stringify({ type, id: String(n), payload: { device_id: "d" } }));
    }
    send(JSON.stringify({ type: "other", id: "9", payload: {} }));
    expect(reload).toHaveBeenCalledTimes(3);
  });
});
