/** A short age from epoch seconds or an ISO string: "3 min", "2 h", "5 d". */
export function ago(when: number | string | null | undefined): string {
  if (when == null || when === 0) return "";
  const ms = typeof when === "number" ? (when < 1e12 ? when * 1000 : when) : Date.parse(when);
  if (Number.isNaN(ms)) return "";
  const min = Math.max(0, Math.round((Date.now() - ms) / 60_000));
  if (min < 1) return "now";
  if (min < 60) return `${min} min`;
  if (min < 1440) return `${Math.round(min / 60)} h`;
  return `${Math.round(min / 1440)} d`;
}
