/** The owner's side of pairing a small device by QR code or PIN. */
import { withCsrf } from "@/lib/csrf";

export interface PairRequest {
  id: string;
  /** What the request's toast carries instead of the id. */
  ref: string;
  display_name: string;
  platform: string;
  address: string;
  verify_code: string;
  state: "waiting" | "scanned" | "locked";
  expires_at: string;
  pair_method: "qr" | "pin";
  qr_text: string | null;
  pin: string | null;
  /** Why the QR code or PIN is not shown. */
  qr_unavailable_reason: string | null;
  /** The controller's https port, when the code is withheld on this page. */
  secure_port?: number | null;
  /** Rights the owner may switch on with the approval. */
  ask_rights?: string[];
}

const BASE = "/api/devices/pair-requests";

/** How long the controller has to answer before the dialog stops waiting. */
const ANSWER_WITHIN_MS = 15_000;

/** A request that gives up after a while, or as soon as `stop` says so. The
 *  body is read inside the limit too. */
async function limited<T>(
  url: string,
  init: RequestInit,
  read: (res: Response) => Promise<T>,
  stop?: AbortSignal,
): Promise<T> {
  const own = new AbortController();
  const give = () => own.abort();
  const timer = setTimeout(give, ANSWER_WITHIN_MS);
  stop?.addEventListener("abort", give);
  try {
    return await read(await fetch(url, { ...init, signal: own.signal }));
  } finally {
    clearTimeout(timer);
    stop?.removeEventListener("abort", give);
  }
}

/** The request to show now, or null. `undefined` means the answer is unknown
 *  (not the owner, or the controller could not be asked). */
export async function fetchActivePairing(
  stop?: AbortSignal,
): Promise<PairRequest | null | undefined> {
  try {
    return await limited(
      `${BASE}/active`,
      { credentials: "include", headers: { Accept: "application/json" } },
      async (res) => {
        if (!res.ok) return undefined;
        const data = (await res.json()) as { request?: PairRequest | null };
        return data.request ?? null;
      },
      stop,
    );
  } catch {
    return undefined;
  }
}

/** Approve or deny; `closed` marks a dialog that was only closed. Resolves to an error sentence, or null when it worked. */
export async function decidePairing(
  id: string,
  approve: boolean,
  closed = false,
  deviceRights: string[] = [],
): Promise<string | null> {
  try {
    return await limited(
      `${BASE}/${encodeURIComponent(id)}/decision`,
      withCsrf({
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          approve,
          ...(closed ? { closed } : {}),
          ...(deviceRights.length ? { device_rights: deviceRights } : {}),
        }),
      })!,
      async (res) => {
        if (!res.ok) {
          const data = (await res.json().catch(() => ({}))) as { error?: unknown; detail?: unknown };
          const text = data.error ?? data.detail;
          return typeof text === "string" ? text : "The answer could not be saved. Try again.";
        }
        const data = (await res.json()) as { status?: string };
        const wanted = approve ? "accepted" : "denied";
        return data.status === wanted ? null : "The device was not added. Try again.";
      },
    );
  } catch {
    return "taOS could not be reached. Try again.";
  }
}
