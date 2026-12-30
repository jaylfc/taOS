/** The emoji a person gave an agent, as the picture of its round avatar. With
 *  none the avatar shows the agent icon instead. */
export function agentPicture(emoji: string | undefined): string | undefined {
  if (!emoji) return undefined;
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><text x="32" y="43" font-size="30" text-anchor="middle">${emoji.replace(/[<&>]/g, "")}</text></svg>`;
  return `data:image/svg+xml;utf8,${encodeURIComponent(svg)}`;
}
