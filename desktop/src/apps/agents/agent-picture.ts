import { resolveAgentEmoji } from "@/lib/agent-emoji";

/** The agent's own emoji as the picture in its round avatar. */
export function agentPicture(emoji: string | undefined, framework: string | undefined): string {
  const mark = resolveAgentEmoji(emoji, framework).replace(/[<>&]/g, "");
  const svg =
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">' +
    `<text x="32" y="33" font-size="30" text-anchor="middle" dominant-baseline="central">${mark}</text></svg>`;
  return `data:image/svg+xml,${encodeURIComponent(svg)}`;
}
