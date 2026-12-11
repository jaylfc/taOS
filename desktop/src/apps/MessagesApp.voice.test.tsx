import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import React from "react";
import { VoiceButton } from "./MessagesApp/VoiceButton";
import { STT_ROUTE, TTS_ROUTE, speakText, VOICE_SAMPLE_RATE } from "@/lib/voice";

type FakeProcessor = {
  onaudioprocess: ((e: unknown) => void) | null;
  connect: ReturnType<typeof vi.fn>;
  disconnect: ReturnType<typeof vi.fn>;
};

const processors: FakeProcessor[] = [];
let getUserMedia: ReturnType<typeof vi.fn>;
let originalMediaDevices: PropertyDescriptor | undefined;

class FakeAudioContext {
  sampleRate = VOICE_SAMPLE_RATE;
  currentTime = 0;
  destination = {};
  createMediaStreamSource = vi.fn(() => ({ connect: vi.fn(), disconnect: vi.fn() }));
  createScriptProcessor = vi.fn(() => {
    const node: FakeProcessor = { onaudioprocess: null, connect: vi.fn(), disconnect: vi.fn() };
    processors.push(node);
    return node;
  });
  close = vi.fn(async () => {});
}

const frame = (value: number) => ({
  inputBuffer: { getChannelData: () => new Float32Array(4096).fill(value) },
});

beforeEach(() => {
  processors.length = 0;
  getUserMedia = vi.fn(async () => ({ getTracks: () => [{ stop: vi.fn() }] }));
  originalMediaDevices = Object.getOwnPropertyDescriptor(navigator, "mediaDevices");
  Object.defineProperty(navigator, "mediaDevices", { configurable: true, value: { getUserMedia } });
  vi.stubGlobal("AudioContext", FakeAudioContext);
  const ttsChunks = [new Uint8Array([1, 2, 3, 4]), new Uint8Array([5, 6, 7, 8])];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (url === STT_ROUTE) {
      return new Response(JSON.stringify({ text: "hello from voice" }), {
        status: 200, headers: { "Content-Type": "application/json" },
      });
    }
    if (url === TTS_ROUTE) {
      const body = new ReadableStream({
        start(controller) {
          for (const chunk of ttsChunks) controller.enqueue(chunk);
          controller.close();
        },
      });
      return new Response(body, {
        status: 200, headers: { "Content-Type": "audio/pcm", "X-Sample-Rate": String(VOICE_SAMPLE_RATE) },
      });
    }
    return new Response("{}", { status: 200 });
  }));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  if (originalMediaDevices) Object.defineProperty(navigator, "mediaDevices", originalMediaDevices);
  else delete (navigator as { mediaDevices?: unknown }).mediaDevices;
});

describe("desktop voice loop (gateway speech helpers)", () => {
  it("voice button starts a capture session and sends to the STT route", async () => {
    const onTranscript = vi.fn();
    render(<VoiceButton onTranscript={onTranscript} />);
    const button = screen.getByRole("button", { name: /voice input/i });
    await act(async () => { fireEvent.click(button); });

    expect(getUserMedia).toHaveBeenCalledTimes(1);
    expect(getUserMedia).toHaveBeenCalledWith(expect.objectContaining({
      audio: expect.objectContaining({ sampleRate: VOICE_SAMPLE_RATE }),
    }));
    expect(processors).toHaveLength(1);
    const processor = processors[0]!;
    expect(processor.onaudioprocess).toBeTypeOf("function");

    // Speech, then sustained silence: VAD closes the utterance at the pause.
    await act(async () => {
      processor.onaudioprocess!(frame(0.5));
      for (let i = 0; i < 8; i++) {
        const handler = processor.onaudioprocess;
        if (!handler) break;
        handler(frame(0));
      }
    });
    await waitFor(() => expect(onTranscript).toHaveBeenCalledExactlyOnceWith("hello from voice"));

    const call = vi.mocked(fetch).mock.calls.find(([url]) => url === STT_ROUTE);
    expect(call).toBeTruthy();
    const init = call![1] as RequestInit;
    expect(init.method).toBe("POST");
    expect((init.headers as Record<string, string>)["Content-Type"]).toBe("application/octet-stream");
    expect((init.body as Uint8Array).byteLength).toBeGreaterThan(0);
  });

  it("does not open the mic before the user presses the button (no wake word)", () => {
    render(<VoiceButton onTranscript={vi.fn()} />);
    expect(getUserMedia).not.toHaveBeenCalled();
    expect(fetch).not.toHaveBeenCalled();
  });

  it("plays streamed TTS from the gateway route", async () => {
    const play = vi.fn();
    await speakText("hello there", { play });
    expect(fetch).toHaveBeenCalledWith(TTS_ROUTE, expect.objectContaining({ method: "POST" }));
    const init = vi.mocked(fetch).mock.calls.find(([url]) => url === TTS_ROUTE)![1] as RequestInit;
    expect(JSON.parse(String(init.body))).toEqual({ text: "hello there", sample_rate: VOICE_SAMPLE_RATE });
    expect(play).toHaveBeenCalledTimes(2);
    expect(play).toHaveBeenCalledWith(new Uint8Array([1, 2, 3, 4]), VOICE_SAMPLE_RATE);
    expect(play).toHaveBeenCalledWith(new Uint8Array([5, 6, 7, 8]), VOICE_SAMPLE_RATE);
  });
});
