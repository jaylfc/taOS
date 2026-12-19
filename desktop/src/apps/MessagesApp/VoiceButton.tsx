import { useCallback, useEffect, useRef, useState } from "react";
import { Mic, MicOff } from "lucide-react";
import {
  pcm16FromFloat32,
  resampleToRate,
  transcribePcm,
  VOICE_FRAME_SAMPLES,
  VOICE_SAMPLE_RATE,
} from "@/lib/voice";

/* Voice activity detection: ignore the silence before the first word, then
 * close the utterance after a short pause. No wake word, no barge-in. */
const SPEECH_START_RMS = 0.02;
const SPEECH_HOLD_RMS = 0.012;
const SILENCE_FRAMES = 4;

interface VoiceButtonProps {
  /** The finished utterance, transcribed by the gateway STT helper. */
  onTranscript: (text: string) => void;
  disabled?: boolean;
}

interface Capture {
  /** false = abandon the utterance (toggle off or unmount), true = send it. */
  close: (send: boolean) => void;
}

export function VoiceButton({ onTranscript, disabled = false }: VoiceButtonProps) {
  const [listening, setListening] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const captureRef = useRef<Capture | null>(null);

  const stop = useCallback(() => { captureRef.current?.close(false); }, []);

  useEffect(() => () => { captureRef.current?.close(false); }, []);

  const start = useCallback(async () => {
    if (disabled || captureRef.current) return;
    setError(null);
    const AudioCtor: typeof AudioContext | undefined =
      typeof AudioContext !== "undefined"
        ? AudioContext
        : (window as Window & { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!navigator.mediaDevices?.getUserMedia || !AudioCtor) {
      setError("Voice input is not available in this browser");
      return;
    }

    let stream: MediaStream | undefined;
    let ctx: AudioContext | undefined;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          sampleRate: VOICE_SAMPLE_RATE,
          echoCancellation: true,
          noiseSuppression: true,
        },
      });
      ctx = new AudioCtor({ sampleRate: VOICE_SAMPLE_RATE });
      const source = ctx.createMediaStreamSource(stream);
      const processor = ctx.createScriptProcessor(VOICE_FRAME_SAMPLES, 1, 1);
      const controller = new AbortController();
      const frames: Float32Array[] = [];
      let speaking = false;
      let quietFrames = 0;
      let done = false;

      const capture: Capture = {
        close(send: boolean) {
          if (done) return;
          done = true;
          processor.onaudioprocess = null;
          try { source.disconnect(); } catch { /* already disconnected */ }
          try { processor.disconnect(); } catch { /* already disconnected */ }
          for (const track of stream!.getTracks()) track.stop();
          void ctx!.close().catch(() => {});
          if (captureRef.current === capture) captureRef.current = null;
          setListening(false);
          if (!send) {
            controller.abort();
            return;
          }
          const total = frames.reduce((n, f) => n + f.length, 0);
          if (!total) return;
          const samples = new Float32Array(total);
          let offset = 0;
          for (const f of frames) {
            samples.set(f, offset);
            offset += f.length;
          }
          const atRate = ctx!.sampleRate === VOICE_SAMPLE_RATE
            ? samples
            : resampleToRate(samples, ctx!.sampleRate, VOICE_SAMPLE_RATE);
          void transcribePcm(pcm16FromFloat32(atRate), controller.signal)
            .then((text) => { if (text.trim()) onTranscript(text.trim()); })
            .catch((e: unknown) => {
              if (!controller.signal.aborted) {
                setError(e instanceof Error ? e.message : "voice input failed");
              }
            });
        },
      };
      captureRef.current = capture;

      processor.onaudioprocess = (event: AudioProcessingEvent) => {
        if (done) return;
        const input = event.inputBuffer.getChannelData(0);
        let sum = 0;
        for (let i = 0; i < input.length; i++) sum += (input[i] ?? 0) ** 2;
        const rms = Math.sqrt(sum / input.length);
        if (!speaking) {
          // Paused until speech: the pre-roll silence is never sent.
          if (rms >= SPEECH_START_RMS) {
            speaking = true;
            frames.push(new Float32Array(input));
            quietFrames = 0;
          }
          return;
        }
        frames.push(new Float32Array(input));
        quietFrames = rms < SPEECH_HOLD_RMS ? quietFrames + 1 : 0;
        if (quietFrames >= SILENCE_FRAMES) capture.close(true);
      };
      source.connect(processor);
      processor.connect(ctx.destination);
      setListening(true);
    } catch (e) {
      if (stream) for (const track of stream.getTracks()) track.stop();
      if (ctx) void ctx.close().catch(() => {});
      setListening(false);
      setError(e instanceof Error && e.message ? e.message : "voice input failed");
    }
  }, [disabled, onTranscript]);

  return (
    <>
      <button
        type="button"
        onClick={() => (listening ? stop() : void start())}
        disabled={disabled}
        aria-label={listening ? "Stop voice input" : "Voice input"}
        aria-pressed={listening}
        title={error ?? (listening ? "Listening, tap to stop" : "Speak to this chat")}
        className="h-8 w-8 shrink-0 mb-0.5 inline-flex items-center justify-center rounded-full text-shell-text-secondary hover:bg-shell-surface-hover disabled:opacity-50 aria-pressed:bg-red-500/20"
      >
        {listening
          ? <MicOff size={16} aria-hidden="true" />
          : <Mic size={16} aria-hidden="true" />}
      </button>
      {error && <span role="status" className="text-[11px] text-red-400">{error}</span>}
    </>
  );
}
