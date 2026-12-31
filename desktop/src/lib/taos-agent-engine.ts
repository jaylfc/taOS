/** The program the taOS Agent runs on. taOS fetches it by itself, once. */
export interface AgentEngine {
  engine: { state: "idle" | "downloading" | "ready" | "failed"; reason: string | null; percent: number | null };
  message: string;
}

const EVERY_MS = 2000;
/** taOS tries again by itself after a failure; this often the panel looks whether that worked. */
const AFTER_FAILURE_MS = 10_000;
/** An answer that takes longer counts as none, also one that began and never ended. */
const ANSWER_MS = 10_000;
const LOST: AgentEngine = {
  engine: { state: "failed", reason: "network", percent: null },
  message: "taOS did not answer while the agent was getting ready. Please send your message again.",
};

function asEngine(data: unknown): AgentEngine | null {
  const d = data as AgentEngine | null;
  return d?.engine?.state && typeof d.message === "string" ? d : null;
}

export async function fetchAgentEngine(): Promise<AgentEngine | null> {
  try {
    const r = await fetch("/api/taos-agent/engine", { signal: AbortSignal.timeout(ANSWER_MS) });
    return r.ok ? asEngine(await r.json()) : null;
  } catch {
    return null;
  }
}

/** The chat's answer when the engine is not there yet; null for any other error. */
export function parseEngineMissing(text: string): AgentEngine | null {
  try {
    const j = JSON.parse(text);
    return j?.code === "engine_missing" ? asEngine({ engine: j.engine, message: j.error }) : null;
  } catch {
    return null;
  }
}

/** Resolves when the download has ended, well or not. Ten lost answers in a row end it too. */
export async function waitForAgentEngine(onChange: (e: AgentEngine) => void): Promise<AgentEngine> {
  for (let lost = 0; lost < 10; ) {
    await new Promise((done) => setTimeout(done, EVERY_MS));
    const now = await fetchAgentEngine();
    if (!now) {
      lost += 1;
      continue;
    }
    lost = 0;
    onChange(now);
    if (now.engine.state !== "downloading") return now;
  }
  onChange(LOST);
  return LOST;
}

/**
 * After a failure: tells every change until the returned function is called. One question at a time, so an old answer
 * never replaces a newer one, and an answer that comes after the end is not told any more.
 */
export function watchFailedEngine(onChange: (e: AgentEngine) => void): () => void {
  let ended = false;
  let timer = setTimeout(look, AFTER_FAILURE_MS);
  async function look() {
    const now = await fetchAgentEngine();
    if (ended) return;
    if (now) onChange(now);
    if (!ended) timer = setTimeout(look, AFTER_FAILURE_MS);
  }
  return () => {
    ended = true;
    clearTimeout(timer);
  };
}

/** null: it is running. Otherwise the sentence to show. */
export async function repairAgentEngine(): Promise<string | null> {
  try {
    const r = await fetch("/api/taos-agent/engine/repair", { method: "POST" });
    if (r.ok) return null;
    return r.status === 403 ? "Only an administrator can repair the agent." : "The repair could not be started. Try again.";
  } catch {
    return "taOS did not answer. Try again.";
  }
}
