import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { TaskCard } from "../TaskCard";
import type { Task } from "../types";

const t: Task = {
  id: "t1", project_id: "p1", parent_task_id: null, title: "Wire up auth",
  body: "", status: "claimed", priority: 1, labels: ["feature"], assignee_id: "alice",
  claimed_by: "alice", claimed_at: "2026-04-26T00:00:00Z", closed_at: null, closed_by: null,
  element_id: null,
  created_by: "u", created_at: "2026-04-26T00:00:00Z", updated_at: "2026-04-26T00:00:00Z",
};

describe("TaskCard", () => {
  it("renders title, labels and priority", () => {
    render(<TaskCard task={t} onOpen={() => {}} />);
    expect(screen.getByText("Wire up auth")).toBeInTheDocument();
    expect(screen.getByText("High")).toBeInTheDocument();
    expect(screen.getByText("feature")).toBeInTheDocument();
  });

  it("calls onOpen when clicked", () => {
    const open = vi.fn();
    render(<TaskCard task={t} onOpen={open} />);
    fireEvent.click(screen.getByRole("button", { name: /Wire up auth/ }));
    expect(open).toHaveBeenCalledWith("t1");
  });

  it("shows just-claimed marker when justClaimed is true", () => {
    render(<TaskCard task={t} onOpen={() => {}} justClaimed />);
    expect(screen.getByTestId("task-card")).toHaveClass(/just-?claimed/i);
  });

  it("opens the move menu when M is pressed while focused", () => {
    const run = vi.fn();
    render(<TaskCard task={t} onOpen={() => {}} moves={[{ label: "Move to Done", run }]} />);
    const card = screen.getByRole("button");
    card.focus();
    fireEvent.keyDown(card, { key: "M" });
    fireEvent.click(screen.getByRole("menuitem", { name: "Move to Done" }));
    expect(run).toHaveBeenCalled();
  });

  it("renders quarantine badge and unquarantine action when quarantined", () => {
    const quarantined: Task = {
      ...t,
      status: "quarantined",
      strike_count: 3,
      latest_strike: { id: "s3", task_id: "t1", step: "verification failed", log_tail: "", actor: "system", created_at: 1 },
    };
    const unquarantine = vi.fn();
    render(<TaskCard task={quarantined} onOpen={() => {}} isLead onUnquarantine={unquarantine} />);
    expect(screen.getByRole("status", { name: /Quarantined: 3 strikes/i })).toBeInTheDocument();
    expect(screen.getByText(/verification failed/)).toBeInTheDocument();
    const btn = screen.getByRole("button", { name: /Unquarantine task t1/i });
    fireEvent.click(btn);
    expect(unquarantine).toHaveBeenCalledWith("t1");
  });

  it("does not render unquarantine action when not lead", () => {
    const quarantined: Task = {
      ...t,
      status: "quarantined",
      strike_count: 2,
      latest_strike: { id: "s2", task_id: "t1", step: "timeout", log_tail: "", actor: "system", created_at: 1 },
    };
    render(<TaskCard task={quarantined} onOpen={() => {}} isLead={false} onUnquarantine={() => {}} />);
    expect(screen.queryByRole("button", { name: /Unquarantine/i })).not.toBeInTheDocument();
  });

  it("activates Unquarantine on Enter without opening the card", () => {
    const quarantined: Task = {
      ...t,
      status: "quarantined",
      strike_count: 3,
      latest_strike: { id: "s3", task_id: "t1", step: "verification failed", log_tail: "", actor: "system", created_at: 1 },
    };
    const unquarantine = vi.fn();
    const open = vi.fn();
    render(<TaskCard task={quarantined} onOpen={open} isLead onUnquarantine={unquarantine} />);
    const btn = screen.getByRole("button", { name: /Unquarantine task t1/i });
    btn.focus();
    fireEvent.keyDown(btn, { key: "Enter", bubbles: true });
    expect(open).not.toHaveBeenCalled();
    expect(unquarantine).toHaveBeenCalledWith("t1");
  });

  it("activates Unquarantine on Space without opening the card", () => {
    const quarantined: Task = {
      ...t,
      status: "quarantined",
      strike_count: 3,
      latest_strike: { id: "s3", task_id: "t1", step: "verification failed", log_tail: "", actor: "system", created_at: 1 },
    };
    const unquarantine = vi.fn();
    const open = vi.fn();
    render(<TaskCard task={quarantined} onOpen={open} isLead onUnquarantine={unquarantine} />);
    const btn = screen.getByRole("button", { name: /Unquarantine task t1/i });
    btn.focus();
    fireEvent.keyDown(btn, { key: " ", bubbles: true });
    expect(open).not.toHaveBeenCalled();
    expect(unquarantine).toHaveBeenCalledWith("t1");
  });
});
