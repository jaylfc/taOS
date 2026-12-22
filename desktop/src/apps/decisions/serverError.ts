/** Sentence to show when a Decisions action is refused.

Order: a non-empty string `detail`, then a non-empty string `error`, then the
messages in a FastAPI `detail` list. A code such as `invalid_answer` stays
hidden when the response also carries the sentence in `detail`.
*/
export function serverErrorText(data: unknown, fallback: string): string {
  if (!data || typeof data !== "object") return fallback;
  const body = data as { detail?: unknown; error?: unknown };
  if (typeof body.detail === "string" && body.detail.trim()) return body.detail;
  if (typeof body.error === "string" && body.error.trim()) return body.error;
  if (Array.isArray(body.detail)) {
    const msgs = body.detail
      .map((item) => {
        if (typeof item === "string") return item.trim();
        if (item && typeof item === "object" && "msg" in item) {
          const msg = (item as { msg?: unknown }).msg;
          return typeof msg === "string" ? msg.trim() : "";
        }
        return "";
      })
      .filter((msg) => msg.length > 0);
    if (msgs.length > 0) return msgs.join(" ");
  }
  return fallback;
}
