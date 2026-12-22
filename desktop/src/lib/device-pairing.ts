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

/** The request to show now, or null. `undefined` means the answer is unknown
 *  (not the owner, or the controller could not be asked). */
export async function fetchActivePairing(): Promise<PairRequest | null | undefined> {
  try {
    const res = await fetch(`${BASE}/active`, {
      credentials: "include",
      headers: { Accept: "application/json" },
      // Questions wait for each other: one that hangs must not block the next.
      signal: AbortSignal.timeout(15_000),
    });
    if (!res.ok) return undefined;
    const data = (await res.json()) as { request?: PairRequest | null };
    return data.request ?? null;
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
    const res = await fetch(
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
      }),
    );
    if (!res.ok) {
      const data = (await res.json().catch(() => ({}))) as { error?: unknown; detail?: unknown };
      const text = data.error ?? data.detail;
      return typeof text === "string" ? text : "The answer could not be saved. Try again.";
    }
    const data = (await res.json()) as { status?: string };
    const wanted = approve ? "accepted" : "denied";
    return data.status === wanted ? null : "The device was not added. Try again.";
  } catch {
    return "taOS could not be reached. Try again.";
  }
}
