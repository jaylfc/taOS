import { describe, it, expect, vi, afterEach } from "vitest";
import { renderHook, act } from "@testing-library/react";
import { json } from "./agents-look.setup";
import { useAgentActions } from "../agents/use-agent-actions";
import type { AgentsData } from "../agents/use-agents-data";
import { useNotificationStore } from "@/stores/notification-store";

const WARNING = "The agent is back, but it may stay off after a restart.";

async function restore(answer: Record<string, unknown>) {
  const order: string[] = [];
  vi.stubGlobal("fetch", vi.fn(() => json(answer)));
  vi.spyOn(useNotificationStore.getState(), "addNotification").mockImplementation((n) => {
    order.push(`${n.level}: ${n.body}`);
  });
  const data = {
    fetchAgents: vi.fn(async () => void order.push("agents")),
    fetchArchived: vi.fn(async () => void order.push("archived")),
    fetchDiskStates: vi.fn(),
  } as unknown as AgentsData;
  const { result } = renderHook(() => useAgentActions(data, () => {}));
  act(() => result.current.askRestore("a1", "old"));
  await act(async () => {
    expect(await result.current.question!.run()).toBeNull();
  });
  return order;
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("restoring an agent", () => {
  it("shows the server's warning once the lists are read again", async () => {
    expect(await restore({ success: true, warning: WARNING })).toEqual(["agents", "archived", `warning: ${WARNING}`]);
  });

  it("says nothing extra without one", async () => {
    expect(await restore({ success: true })).toEqual(["agents", "archived"]);
  });
});
