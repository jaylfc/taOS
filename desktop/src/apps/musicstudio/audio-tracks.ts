import * as Tone from "tone";
import { loadAudioFile, loadedAudioFile, type AudioFile } from "./audio-files";

/* The imported-audio half of the engine: one Tone.Player per audio track, tied
 * to the transport so it starts and stops with the song. A player is only made
 * once its file has loaded: starting one without a buffer throws. */

export type AudioState =
  | { status: "loading" }
  | { status: "ready"; seconds: number; peaks: number[] }
  | { status: "failed" };

export type AudioStates = Record<string, AudioState>;

interface Nodes {
  channel: Tone.Channel;
  player: Tone.Player | null;
  state: AudioState;
  /** Settles when the load has finished, either way. */
  settled: Promise<void>;
}

export class AudioTracks {
  private nodes = new Map<string, Nodes>();
  onChange: (states: AudioStates) => void = () => {};

  add(trackId: string, url: string, channel: Tone.Channel): void {
    const nodes: Nodes = { channel, player: null, state: { status: "loading" }, settled: Promise.resolve() };
    this.nodes.set(trackId, nodes);
    const attach = (file: AudioFile) => {
      nodes.player = new Tone.Player({ url: file.buffer }).connect(channel);
      nodes.player.sync().start(0);
      nodes.state = { status: "ready", seconds: file.seconds, peaks: file.peaks };
    };
    const cached = loadedAudioFile(url);
    if (cached) {
      attach(cached);
    } else {
      // The song may have been rebuilt while this was loading.
      const current = () => this.nodes.get(trackId) === nodes;
      nodes.settled = loadAudioFile(url)
        .then((file) => {
          if (current()) attach(file);
        })
        .catch(() => {
          if (current()) nodes.state = { status: "failed" };
        })
        .then(() => {
          if (current()) this.publish();
        });
    }
    this.publish();
  }

  async settled(): Promise<void> {
    await Promise.all([...this.nodes.values()].map((n) => n.settled));
  }

  has(trackId: string): boolean {
    return this.nodes.has(trackId);
  }

  channel(trackId: string): Tone.Channel | undefined {
    return this.nodes.get(trackId)?.channel;
  }

  clear(): void {
    for (const n of this.nodes.values()) {
      n.player?.dispose();
      n.channel.dispose();
    }
    this.nodes.clear();
    this.publish();
  }

  private publish(): void {
    this.onChange(Object.fromEntries([...this.nodes].map(([id, n]) => [id, n.state])));
  }
}
