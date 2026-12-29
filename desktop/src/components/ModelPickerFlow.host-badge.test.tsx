// @vitest-environment jsdom
import { describe, it, expect, afterEach } from "vitest";
import { render, screen, cleanup } from "@testing-library/react";
import { ModelPickerFlow, type AgentModel } from "./ModelPickerFlow";

// #760: the shared model picker (agent settings, chat, deploy wizard) must
// badge worker-hosted models with the shared HostBadge — machine name with
// a screen-reader label — and show no badge for controller-hosted models.
afterEach(() => cleanup());

describe("ModelPickerFlow host badge (#760)", () => {
  it("badges a worker-hosted model with its machine name", async () => {
    const models: AgentModel[] = [
      { id: "w-model", name: "Worker Model", host: "gpu-box", hostKind: "worker" },
    ];
    render(<ModelPickerFlow models={models} modelsLoaded onSelect={() => {}} />);
    expect(await screen.findByRole("img", { name: "Hosted on gpu-box" })).toBeTruthy();
    expect(screen.getByText("Worker Model")).toBeTruthy();
  });

  it("shows no host badge for a controller-hosted model", async () => {
    const models: AgentModel[] = [
      { id: "l-model", name: "Local Model", host: "controller", hostKind: "controller" },
    ];
    render(<ModelPickerFlow models={models} modelsLoaded onSelect={() => {}} />);
    expect(await screen.findByText("Local Model")).toBeTruthy();
    expect(screen.queryByRole("img", { name: /hosted on/i })).toBeNull();
  });
});
