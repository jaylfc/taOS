import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";

/* Tone.js and smplr both require a real AudioContext, which jsdom does not
 * implement -- mock both so the Studio Engine can mount without them.
 * (Kept in sync with audio-engine.test.ts's mock.) */
vi.mock("tone", () => {
  class FakeChannel {
    volume: { value: number };
    pan: { value: number };
    mute: boolean;
    solo: boolean;
    constructor(opts: { volume?: number; pan?: number; mute?: boolean; solo?: boolean } = {}) {
      this.volume = { value: opts.volume ?? 0 };
      this.pan = { value: opts.pan ?? 0 };
      this.mute = opts.mute ?? false;
      this.solo = opts.solo ?? false;
    }
    connect() {
      return this;
    }
    toDestination() {
      return this;
    }
    dispose() {}
  }
  class FakeSynth {
    constructor(_opts?: unknown) {}
    connect() {
      return this;
    }
    triggerAttackRelease() {}
    dispose() {}
  }
  class FakePlayer {
    connect() {
      return this;
    }
    sync() {
      return this;
    }
    start() {}
    dispose() {}
  }
  let idCounter = 0;
  const transport = {
    bpm: { value: 120 },
    position: "0:0:0" as string | number,
    state: "stopped" as "stopped" | "started",
    schedule: vi.fn(() => {
      idCounter += 1;
      return idCounter;
    }),
    clear: vi.fn(),
    cancel: vi.fn(),
    start: vi.fn(() => {
      transport.state = "started";
    }),
    stop: vi.fn(() => {
      transport.state = "stopped";
    }),
  };
  return {
    start: vi.fn(async () => {}),
    now: vi.fn(() => 0),
    getTransport: () => transport,
    getContext: () => ({ rawContext: { createGain: () => ({ connect() {}, disconnect() {} }) } }),
    getDestination: () => ({ volume: { value: 0 } }),
    connect: vi.fn(),
    gainToDb: (gain: number) => (gain <= 0 ? -Infinity : 20 * Math.log10(gain)),
    Midi: (pitch: number) => ({ toFrequency: () => 440 * 2 ** ((pitch - 69) / 12) }),
    Channel: FakeChannel,
    MembraneSynth: FakeSynth,
    NoiseSynth: FakeSynth,
    MonoSynth: FakeSynth,
    PolySynth: FakeSynth,
    AMSynth: FakeSynth,
    Synth: FakeSynth,
    Player: FakePlayer,
    ToneAudioBuffer: {
      fromUrl: async () => ({ duration: 10, getChannelData: () => new Float32Array(8) }),
    },
  };
});

vi.mock("smplr", () => ({
  SplendidGrandPiano: () => ({ ready: Promise.resolve(), start: vi.fn(), dispose: vi.fn() }),
  Soundfont: () => ({ ready: Promise.resolve(), start: vi.fn(), dispose: vi.fn() }),
}));

function mockFetch(
  responses: Record<string, { ok: boolean; status?: number; body: unknown }>,
) {
  return vi.fn().mockImplementation((input: string, init?: RequestInit) => {
    const method = (init?.method ?? "GET").toUpperCase();
    const key = `${method} ${input}`;
    const hit = responses[key] ?? responses[input] ?? responses["*"];
    if (!hit) throw new Error(`Unmocked fetch: ${key}`);
    return Promise.resolve({
      ok: hit.ok,
      status: hit.status ?? (hit.ok ? 200 : 422),
      headers: { get: (name: string) => (name === "content-type" ? "application/json" : null) },
      json: () => Promise.resolve(hit.body),
    });
  });
}

import { MusicStudioApp } from "./MusicStudioApp";

function renderApp() {
  return render(<MusicStudioApp windowId="test-window" />);
}

describe("MusicStudioApp", () => {
  it("renders all rail items", () => {
    renderApp();
    const nav = screen.getByRole("navigation", { name: "Music Studio views" });
    expect(nav).toBeDefined();
    expect(screen.getByRole("button", { name: "Studio" })).toBeDefined();
    expect(screen.getByRole("button", { name: "Compose" })).toBeDefined();
    expect(screen.getByRole("button", { name: "Sounds" })).toBeDefined();
    expect(screen.getByRole("button", { name: "Mixer" })).toBeDefined();
    expect(screen.getByRole("button", { name: "Export" })).toBeDefined();
  });

  it("shows Studio view by default with Studio rail item active", () => {
    renderApp();
    const nav = screen.getByRole("navigation", { name: "Music Studio views" });
    const studioBtn = nav.querySelector('[aria-label="Studio"]') as HTMLElement;
    expect(studioBtn).toBeTruthy();
    expect(studioBtn.getAttribute("aria-current")).toBe("page");
  });

  it("Studio view shows transport controls", () => {
    renderApp();
    expect(screen.getByRole("button", { name: "Stop" })).toBeDefined();
    expect(screen.getByRole("button", { name: "Play" })).toBeDefined();
  });

  it("Studio view shows a track in the track list", () => {
    renderApp();
    expect(screen.getAllByText("Drums").length).toBeGreaterThan(0);
  });

  it("switches to Compose view on rail click", () => {
    renderApp();
    fireEvent.click(screen.getByRole("button", { name: "Compose" }));
    const nav = screen.getByRole("navigation", { name: "Music Studio views" });
    const composeBtn = nav.querySelector('[aria-label="Compose"]') as HTMLElement;
    expect(composeBtn.getAttribute("aria-current")).toBe("page");
    expect(screen.getByRole("heading", { name: "Compose" })).toBeDefined();
  });

  it("Compose view shows Generate button and style chips", () => {
    renderApp();
    fireEvent.click(screen.getByRole("button", { name: "Compose" }));
    expect(screen.getByRole("button", { name: "Generate" })).toBeDefined();
    expect(screen.getByRole("button", { name: "Lo-fi" })).toBeDefined();
    expect(screen.getByRole("button", { name: "Cinematic" })).toBeDefined();
  });

  it("switches to Sounds view on rail click", () => {
    renderApp();
    fireEvent.click(screen.getByRole("button", { name: "Sounds" }));
    const nav = screen.getByRole("navigation", { name: "Music Studio views" });
    const soundsBtn = nav.querySelector('[aria-label="Sounds"]') as HTMLElement;
    expect(soundsBtn.getAttribute("aria-current")).toBe("page");
    expect(screen.getByRole("heading", { name: "Sounds" })).toBeDefined();
  });

  it("Sounds view shows filter pills and instrument cards", () => {
    renderApp();
    fireEvent.click(screen.getByRole("button", { name: "Sounds" }));
    expect(screen.getByRole("button", { name: "All" })).toBeDefined();
    expect(screen.getByRole("button", { name: "Drums" })).toBeDefined();
    expect(screen.getByText("Boom Bap Kit")).toBeDefined();
    expect(screen.getByText("Rhodes Mk I")).toBeDefined();
  });

  it("shows an import action on each composed track after a compose 200", async () => {
    vi.stubGlobal(
      "fetch",
      mockFetch({
        "GET /api/music/status": { ok: true, body: { available: true } },
        "POST /api/music/compose": {
          ok: true,
          body: { filename: "track-1.wav", path: "/api/music/track-1.wav", duration: 10 },
        },
      }),
    );
    renderApp();
    fireEvent.click(screen.getByRole("button", { name: "Compose" }));
    fireEvent.change(screen.getByPlaceholderText(/a warm lo-fi beat/), {
      target: { value: "a warm lo-fi beat" },
    });
    // Wait for the backend status probe to resolve so Generate enables.
    await waitFor(() =>
      expect((screen.getByRole("button", { name: "Generate" }) as HTMLButtonElement).disabled).toBe(false),
    );
    fireEvent.click(screen.getByRole("button", { name: "Generate" }));
    // The composed track card renders once the 200 lands.
    await waitFor(() => expect(document.querySelectorAll("audio").length).toBe(1));
    // The dead end is gone: each composed track carries an import action.
    expect(screen.getByRole("button", { name: /Add .* to song/ })).toBeDefined();
    vi.unstubAllGlobals();
  });

  it("dispatches the composed track into the engine when imported", async () => {
    vi.stubGlobal(
      "fetch",
      mockFetch({
        "GET /api/music/status": { ok: true, body: { available: true } },
        "POST /api/music/compose": {
          ok: true,
          body: { filename: "track-1.wav", path: "/api/music/track-1.wav", duration: 10 },
        },
      }),
    );
    renderApp();
    fireEvent.click(screen.getByRole("button", { name: "Compose" }));
    fireEvent.change(screen.getByPlaceholderText(/a warm lo-fi beat/), {
      target: { value: "a warm lo-fi beat" },
    });
    // Wait for the backend status probe to resolve so Generate enables.
    await waitFor(() =>
      expect((screen.getByRole("button", { name: "Generate" }) as HTMLButtonElement).disabled).toBe(false),
    );
    fireEvent.click(screen.getByRole("button", { name: "Generate" }));
    await waitFor(() => expect(document.querySelectorAll("audio").length).toBe(1));
    fireEvent.click(screen.getByRole("button", { name: /Add .* to song/ }));
    // The import lands back in the Studio: the track shows in the track list.
    await waitFor(() => expect(screen.getByRole("button", { name: "Studio" })).toBeTruthy());
    expect(screen.getAllByText(/a warm lo-fi beat/).length).toBeGreaterThan(0);
    vi.unstubAllGlobals();
  });
});
