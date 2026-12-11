/**
 * Desktop voice loop transport: the client side of the local speech helpers.
 *
 * Both routes call the same in-process helpers as the gateway's
 * `/api/llm/v1/audio/*` routes (no cloud, no fallback). Audio and transcripts
 * are never logged or stored here. The mic is 16 kHz mono PCM16, which is
 * exactly what `POST /api/device/v1/voice` accepts; `POST /api/device/v1/voice/tts`
 * resamples the reply to the same rate so playback matches capture.
 */
export const VOICE_SAMPLE_RATE = 16000;
/** 256 ms of audio at 16 kHz: the VAD frame the composer captures. */
export const VOICE_FRAME_SAMPLES = 4096;
export const STT_ROUTE = "/api/device/v1/voice";
export const TTS_ROUTE = "/api/device/v1/voice/tts";

/** Float samples in [-1, 1] to little-endian PCM16. */
export function pcm16FromFloat32(samples: Float32Array): Uint8Array {
  const pcm = new Uint8Array(samples.length * 2);
  const view = new DataView(pcm.buffer);
  for (let i = 0; i < samples.length; i++) {
    const clamped = Math.max(-1, Math.min(1, samples[i] ?? 0));
    view.setInt16(i * 2, clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff, true);
  }
  return pcm;
}

/** Linear resample when the browser cannot actually open the mic at 16 kHz. */
export function resampleToRate(samples: Float32Array, fromRate: number, toRate: number): Float32Array {
  if (fromRate === toRate || samples.length === 0) return samples;
  const length = Math.max(1, Math.round(samples.length * toRate / fromRate));
  const out = new Float32Array(length);
  const step = fromRate / toRate;
  for (let i = 0; i < length; i++) {
    const pos = i * step;
    const lo = Math.floor(pos);
    const hi = Math.min(lo + 1, samples.length - 1);
    const frac = pos - lo;
    out[i] = (samples[lo] ?? 0) * (1 - frac) + (samples[hi] ?? 0) * frac;
  }
  return out;
}

async function errorMessage(res: Response, fallback: string): Promise<string> {
  try {
    const body = await res.json();
    const message = body?.detail?.message ?? body?.message;
    if (typeof message === "string" && message) return message;
  } catch {
    /* non-JSON error body: the status is still enough */
  }
  return `${fallback} (${res.status})`;
}

/** Send one closed utterance to the STT helper and return its transcript. */
export async function transcribePcm(pcm: Uint8Array, signal?: AbortSignal): Promise<string> {
  const res = await fetch(STT_ROUTE, {
    method: "POST",
    headers: {
      "Content-Type": "application/octet-stream",
      "X-Sample-Rate": String(VOICE_SAMPLE_RATE),
    },
    body: pcm.buffer as ArrayBuffer,
    signal,
  });
  if (!res.ok) throw new Error(await errorMessage(res, "speech-to-text failed"));
  const body: unknown = await res.json();
  const text = (body as { text?: unknown } | null)?.text;
  if (typeof text !== "string") throw new Error("speech-to-text sent no transcript");
  return text;
}

export type PcmSink = (pcm: Uint8Array, sampleRate: number) => void;

export interface PcmPlayer {
  play: PcmSink;
  close: () => Promise<void>;
}

export interface SpeakOptions {
  sampleRate?: number;
  /** Injection point for tests and for callers that own an audio graph. */
  play?: PcmSink;
  signal?: AbortSignal;
}

/**
 * Stream a reply through the TTS helper. Each PCM chunk is handed to `play`
 * as it arrives, so speech starts before synthesis finishes. There is no
 * interrupt-on-speech here: a spoken reply always runs to the end.
 */
export async function speakText(text: string, options: SpeakOptions = {}): Promise<void> {
  const sampleRate = options.sampleRate ?? VOICE_SAMPLE_RATE;
  const res = await fetch(TTS_ROUTE, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, sample_rate: sampleRate }),
    signal: options.signal,
  });
  if (!res.ok) throw new Error(await errorMessage(res, "speech synthesis failed"));
  const header = Number(res.headers.get("X-Sample-Rate"));
  const rate = Number.isFinite(header) && header > 0 ? header : sampleRate;
  const play = options.play ?? createPcmPlayer(rate).play;
  if (!res.body) {
    const whole = new Uint8Array(await res.arrayBuffer());
    if (whole.byteLength) play(whole, rate);
    return;
  }
  const reader = res.body.getReader();
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      if (value?.byteLength) play(value, rate);
    }
  } finally {
    reader.releaseLock();
  }
}

/** Schedule raw PCM16 chunks on a WebAudio context at the rate the route sent. */
export function createPcmPlayer(sampleRate: number): PcmPlayer {
  const AudioCtor: typeof AudioContext | undefined =
    typeof window !== "undefined"
      ? window.AudioContext
        ?? (window as Window & { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
      : undefined;
  if (!AudioCtor) throw new Error("audio playback is not supported by this browser");
  const ctx = new AudioCtor({ sampleRate });
  let nextAt = ctx.currentTime;
  return {
    play(pcm, rate) {
      const frames = Math.floor(pcm.byteLength / 2);
      if (!frames) return;
      const buffer = ctx.createBuffer(1, frames, rate);
      const channel = buffer.getChannelData(0);
      const view = new DataView(pcm.buffer, pcm.byteOffset, pcm.byteLength);
      for (let i = 0; i < frames; i++) {
        channel[i] = view.getInt16(i * 2, true) / 32768;
      }
      const source = ctx.createBufferSource();
      source.buffer = buffer;
      source.connect(ctx.destination);
      source.start(nextAt);
      nextAt += frames / rate;
    },
    close() {
      return ctx.close();
    },
  };
}
