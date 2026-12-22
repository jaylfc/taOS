import * as Tone from "tone";

/* Loading of imported audio files (Track.audioUrl), shared by live playback and
 * the WAV export so both decode a file once. A failed load is not remembered,
 * so the next attempt fetches again. */

export interface AudioFile {
  buffer: Tone.ToneAudioBuffer;
  seconds: number;
  /** Loudest sample in each of PEAK_COUNT slices, 0-1: the lane's waveform. */
  peaks: number[];
}

export const PEAK_COUNT = 120;

const loaded = new Map<string, AudioFile>();
const loading = new Map<string, Promise<AudioFile>>();

function peaksOf(buffer: Tone.ToneAudioBuffer): number[] {
  const data = buffer.getChannelData(0) as Float32Array;
  const size = data.length / PEAK_COUNT;
  return Array.from({ length: PEAK_COUNT }, (_, i) => {
    let peak = 0;
    const end = Math.max(Math.floor(i * size) + 1, Math.floor((i + 1) * size));
    for (let j = Math.floor(i * size); j < end; j++) peak = Math.max(peak, Math.abs(data[j] ?? 0));
    return Math.min(1, peak);
  });
}

/** The file if it has already been decoded. */
export function loadedAudioFile(url: string): AudioFile | undefined {
  return loaded.get(url);
}

export function loadAudioFile(url: string): Promise<AudioFile> {
  const done = loaded.get(url);
  if (done) return Promise.resolve(done);
  let pending = loading.get(url);
  if (!pending) {
    pending = Tone.ToneAudioBuffer.fromUrl(url)
      .then((buffer) => {
        const file = { buffer, seconds: buffer.duration, peaks: peaksOf(buffer) };
        loaded.set(url, file);
        return file;
      })
      .finally(() => loading.delete(url));
    loading.set(url, pending);
  }
  return pending;
}
