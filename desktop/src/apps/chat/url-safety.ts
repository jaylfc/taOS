// desktop/src/apps/chat/url-safety.ts
//
// Agent-supplied attachment/media URLs must never become a live href or a
// live image src: a javascript: (or data:/vbscript:) URL runs script in the
// app's origin on click, and an external image URL leaks the viewer's IP to
// the image host. #4502 security fix-forward.

/** True for http:, https:, and same-origin relative URLs (never protocol-
 *  relative //host, which the URL parser resolves to an external origin). */
export function isSafeUrl(url: string | undefined | null): boolean {
  if (!url || typeof url !== "string") return false;
  const trimmed = url.trim();
  if (!trimmed) return false;
  if (trimmed.startsWith("//")) return false;
  let parsed: URL;
  try {
    parsed = new URL(trimmed, window.location?.href ?? "http://localhost/");
  } catch {
    return false;
  }
  if (parsed.protocol === "http:" || parsed.protocol === "https:") return true;
  // Same-origin relative URL: resolves against the app origin, stays there.
  return parsed.origin === (window.location?.origin ?? parsed.origin);
}

/** True when the URL is safe AND points at a different origin than the app
 *  (an external host). Same-origin images load inline; external ones are
 *  click-to-load so the image host never sees the viewer's IP unprompted. */
export function isExternalUrl(url: string | undefined | null): boolean {
  if (!isSafeUrl(url)) return false;
  try {
    const parsed = new URL((url as string).trim(), window.location?.href ?? "http://localhost/");
    return parsed.origin !== (window.location?.origin ?? parsed.origin);
  } catch {
    return false;
  }
}

/** The host shown on a click-to-load placeholder for an external URL. */
export function urlHost(url: string): string {
  try {
    return new URL(url.trim(), window.location?.href ?? "http://localhost/").host;
  } catch {
    return url;
  }
}