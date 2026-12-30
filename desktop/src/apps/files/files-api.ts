/** What went wrong, in words: the server's own sentence where it sends one. */
export function errorSentence(body: string, status: number): string {
  let said: unknown = body;
  try {
    const data = JSON.parse(body) as { error?: unknown; detail?: unknown; message?: unknown };
    said = data?.error ?? data?.detail ?? data?.message;
  } catch { /* plain text */ }
  const line = typeof said === "string" ? said.trim() : "";
  if (line && line.length <= 200 && !line.startsWith("<")) return line.charAt(0).toUpperCase() + line.slice(1);
  if (status === 401) return "Your session has ended. Sign in again.";
  if (status === 403) return "You have no access to this.";
  if (status === 404) return "This is no longer here.";
  if (status === 413) return "This file is too large.";
  return `The controller could not do this (${status}).`;
}

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

/** The answer as JSON; a refusal is thrown as a sentence a person can read. */
export async function apiFetch<T>(url: string, opts?: RequestInit): Promise<T> {
  const res = await fetch(url, opts);
  if (!res.ok) throw new ApiError(errorSentence(await res.text().catch(() => ""), res.status), res.status);
  if ((res.headers.get("content-type") ?? "").includes("text/html")) {
    throw new Error("The controller gave no usable answer.");
  }
  return res.json();
}

/** The sentence of an error; `what` when nobody answered at all. */
export function said(e: unknown, what: string): string {
  // fetch reports a missing connection as a TypeError with the browser's words
  return e instanceof Error && !(e instanceof TypeError) ? e.message : what;
}
