export function cssVar(name: string, fallback: string): string {
  if (typeof getComputedStyle === "undefined" || typeof document === "undefined") return fallback;
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return v || fallback;
}

export function buildXtermTheme() {
  return {
    background: cssVar("--color-shell-bg", "#1d1d1f"),
    foreground: cssVar("--color-shell-text", "rgba(255, 255, 255, 0.85)"),
    cursor: cssVar("--color-accent", "#8b92a3"),
    cursorAccent: cssVar("--color-shell-bg", "#1c1c1f"),
    selectionBackground: cssVar("--color-accent-glow", "rgba(139, 146, 163, 0.3)"),
    black: "#141415",
    red: "#ff5f57",
    green: "#28c840",
    yellow: "#febc2e",
    blue: "#8b92a3",
    magenta: "#f093fb",
    cyan: "#4facfe",
    white: "rgba(255,255,255,0.85)",
    brightBlack: "#555",
    brightRed: "#ff6b6b",
    brightGreen: "#51cf66",
    brightYellow: "#ffd43b",
    brightBlue: "#748ffc",
    brightMagenta: "#e599f7",
    brightCyan: "#66d9e8",
    brightWhite: "#ffffff",
  };
}
