/* "Add to song" for a composed audio file. The Tone fake here behaves like the
 * real thing where it matters: a player started before its file has loaded
 * throws, only a synced player stops with the transport, and a file load can be
 * held back or failed by the test. */
import { render, screen, fireEvent, waitFor, act } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";

const fake = vi.hoisted(() => {
  const loads: { resolve: () => void; reject: () => void }[] = [];
  const players: { playing: boolean; offline: boolean }[] = [];
  const offline: { duration: number }[] = [];
  const state = { mode: "ok" as "ok" | "hold" | "404", inOffline: false };
  return { loads, players, offline, state };
});

vi.mock("tone", () => {
  const load = () =>
    new Promise<void>((resolve, reject) => {
      if (fake.state.mode === "ok") resolve();
      else if (fake.state.mode === "404") reject(new Error("could not load url"));
      else fake.loads.push({ resolve, reject: () => reject(new Error("could not load url")) });
    });
  const audioBuffer = {
    numberOfChannels: 2,
    sampleRate: 8000,
    length: 8,
    duration: 10,
    getChannelData: () => new Float32Array([0, 0.5, -0.5, 1, -1, 0.25, 0, 0]),
  };
  class ToneAudioBuffer {
    duration = 10;
    getChannelData = audioBuffer.getChannelData;
    static async fromUrl() {
      await load();
      return new ToneAudioBuffer();
    }
  }
  const listeners = { start: new Set<() => void>(), stop: new Set<() => void>() };
  const scheduled: ((t: number) => void)[] = [];
  const transport = {
    bpm: { value: 120 },
    position: "0:0:0" as string | number,
    state: "stopped",
    schedule: (cb: (t: number) => void) => scheduled.push(cb),
    clear() {},
    cancel() {
      scheduled.length = 0;
    },
    start() {
      transport.state = "started";
      listeners.start.forEach((f) => f());
    },
    stop() {
      transport.state = "stopped";
      listeners.stop.forEach((f) => f());
    },
  };
  class Player {
    loaded = false;
    playing = false;
    offline = fake.state.inOffline;
    private handlers: [() => void, () => void] | null = null;
    constructor(src: unknown) {
      const url = (src as { url?: unknown })?.url ?? src;
      if (typeof url === "string") void load().then(() => (this.loaded = true), () => {});
      else this.loaded = true;
      fake.players.push(this);
    }
    connect() {
      return this;
    }
    sync() {
      let at: number | null = null;
      (this as any).armed = () => at;
      this.handlers = [() => at !== null && this.begin(), () => (this.playing = false)];
      (this as any).setAt = (t: number) => (at = t);
      listeners.start.add(this.handlers[0]);
      listeners.stop.add(this.handlers[1]);
      return this;
    }
    private begin() {
      if (!this.loaded) throw new Error("buffer is either not set or not loaded");
      this.playing = true;
    }
    start(t = 0) {
      if (this.handlers) (this as any).setAt(t);
      else this.begin();
      return this;
    }
    dispose() {
      if (this.handlers) {
        listeners.start.delete(this.handlers[0]);
        listeners.stop.delete(this.handlers[1]);
      }
      if (!this.offline) this.playing = false;
    }
  }
  // Scheduled note events are not replayed; a callback that starts a player is.
  const startTransport = transport.start;
  transport.start = () => {
    startTransport();
    scheduled.forEach((cb) => cb(0));
  };
  class Node {
    volume = { value: 0 };
    pan = { value: 0 };
    mute = false;
    solo = false;
    connect() {
      return this;
    }
    toDestination() {
      return this;
    }
    triggerAttackRelease() {}
    dispose() {}
  }
  return {
    start: vi.fn(async () => {}),
    now: () => 0,
    getTransport: () => transport,
    getContext: () => ({ sampleRate: 8000, rawContext: { createGain: () => ({ connect() {}, disconnect() {} }) } }),
    getDestination: () => ({ volume: { value: 0 } }),
    connect: vi.fn(),
    gainToDb: (g: number) => 20 * Math.log10(g),
    Midi: () => ({ toFrequency: () => 440 }),
    Offline: async (cb: (c: { transport: typeof transport }) => void, duration: number) => {
      fake.offline.push({ duration });
      fake.state.inOffline = true;
      cb({ transport: { ...transport, start() {}, schedule: () => 0, bpm: { value: 0 } } });
      fake.state.inOffline = false;
      return { get: () => audioBuffer };
    },
    Channel: Node,
    MembraneSynth: Node,
    NoiseSynth: Node,
    MonoSynth: Node,
    PolySynth: Node,
    AMSynth: Node,
    Synth: Node,
    Player,
    ToneAudioBuffer,
  };
});

vi.mock("smplr", () => ({
  SplendidGrandPiano: () => ({ start: vi.fn(), dispose: vi.fn() }),
  Soundfont: () => ({ start: vi.fn(), dispose: vi.fn() }),
}));

import { MusicStudioApp } from "./MusicStudioApp";

// Each case renders the whole app and drives it; 5 s is not enough on a busy machine.
vi.setConfig({ testTimeout: 30_000 });

const NAME = "a warm lo-fi beat";
let n = 0;

beforeEach(() => {
  fake.loads.length = fake.players.length = fake.offline.length = 0;
  fake.state.mode = "ok";
  // a new file name each time: loaded files are cached by URL
  n += 1;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => ({
      ok: true,
      status: 200,
      headers: { get: () => "application/json" },
      json: async () =>
        url === "/api/music/status"
          ? { available: true }
          : { filename: `t${n}.wav`, path: `/api/music/t${n}.wav`, duration: 10 },
    })),
  );
  URL.createObjectURL = vi.fn(() => "blob:x");
  URL.revokeObjectURL = vi.fn();
});
afterEach(() => vi.unstubAllGlobals());

async function importTrack() {
  render(<MusicStudioApp windowId="w" />);
  fireEvent.click(screen.getByRole("button", { name: "Compose" }));
  fireEvent.change(screen.getByPlaceholderText(/a warm lo-fi beat/), { target: { value: NAME } });
  await waitFor(() =>
    expect((screen.getByRole("button", { name: "Generate" }) as HTMLButtonElement).disabled).toBe(false),
  );
  fireEvent.click(screen.getByRole("button", { name: "Generate" }));
  fireEvent.click(await screen.findByRole("button", { name: /Add .* to song/ }));
  await screen.findByRole("button", { name: "Stop" });
  await act(async () => {});
}
const press = async (name: string) => {
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name }));
  });
};
const audible = () => fake.players.filter((p) => !p.offline && p.playing).length;

describe("Music Studio: an imported audio track", () => {
  it("stops playing when Stop is pressed", async () => {
    await importTrack();
    await press("Play");
    await waitFor(() => expect(audible()).toBe(1));
    await press("Stop");
    expect(audible()).toBe(0);
  });

  it("waits for the file, says so, and then plays", async () => {
    fake.state.mode = "hold";
    await importTrack();
    await press("Play");
    expect(screen.getByRole("status").textContent).toMatch(/Loading audio/);
    expect(audible()).toBe(0);
    await act(async () => fake.loads.forEach((l) => l.resolve()));
    await waitFor(() => expect(audible()).toBe(1));
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("does not start later when Stop is pressed while the file is loading", async () => {
    fake.state.mode = "hold";
    await importTrack();
    await press("Play");
    await press("Stop");
    await act(async () => fake.loads.forEach((l) => l.resolve()));
    expect(audible()).toBe(0);
    expect(screen.getByRole("button", { name: "Play" }).getAttribute("aria-pressed")).toBe("false");
  });

  it("says when the file cannot be loaded, still plays the song, and can try again", async () => {
    fake.state.mode = "404";
    await importTrack();
    await press("Play");
    expect(screen.getByRole("status").textContent).toContain(`Couldn't load the audio for "${NAME}"`);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Playing" }).getAttribute("aria-pressed")).toBe("true"),
    );
    fake.state.mode = "ok";
    await press("Try again");
    await waitFor(() => expect(screen.queryByRole("status")).toBeNull());
  });

  it("is drawn in its lane with its length, and offers no note editing", async () => {
    await importTrack();
    const clip = screen.getByRole("img", { name: `${NAME}, audio, 0:10` });
    // 10 s at 92 BPM in 4/4 is 3.83 bars of 72 px
    expect(parseFloat(clip.style.width)).toBeCloseTo(276, 0);
    fireEvent.click(clip);
    expect(screen.queryByText("Instrument")).toBeNull();
    expect(screen.getByText(/no notes to edit/i)).toBeDefined();
  });

  it("is in the .wav export when it is the only track, over its whole length", async () => {
    await importTrack();
    for (const name of ["Drums", "Bass", "Keys", "Pad", "Lead"]) {
      fireEvent.click(screen.getAllByText(name)[0]!);
      await press("Remove track");
    }
    await press("Export");
    await press("Download .wav");
    await waitFor(() => expect(fake.offline.length).toBe(1));
    expect(fake.offline[0]!.duration).toBeCloseTo(12, 5);
    expect(fake.players.filter((p) => p.offline && p.playing).length).toBe(1);
  });

  it("says the .wav export failed, and why, when the file cannot be loaded", async () => {
    fake.state.mode = "404";
    await importTrack();
    await press("Export");
    await press("Download .wav");
    await waitFor(() =>
      expect(screen.getByRole("status").textContent).toContain(`Couldn't load the audio for "${NAME}"`),
    );
    expect(fake.offline.length).toBe(0);
  });

  it("says that the .mid file leaves the audio track out", async () => {
    await importTrack();
    await press("Export");
    await press("Download .mid");
    expect(screen.getByRole("status").textContent).toContain(`"${NAME}" is audio and is not in the .mid file`);
  });
});
