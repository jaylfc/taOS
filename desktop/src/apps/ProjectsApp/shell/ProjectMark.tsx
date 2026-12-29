import { BookOpen, Briefcase, Folder, Home, Map, Rocket, Sparkles, Store, type LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import { avatarColor, fillVar, hashOf } from "@/components/look/tone";

const ICONS: LucideIcon[] = [Folder, Store, Map, Sparkles, BookOpen, Home, Rocket, Briefcase];

/** A project's rounded coloured tile: steady for one id, decoration only. */
export function ProjectMark({ id, size = 38, className }: { id: string; size?: 38 | 56; className?: string }) {
  const Icon = ICONS[hashOf(id) % ICONS.length]!;
  return (
    <span
      aria-hidden="true"
      className={cn("flex shrink-0 items-center justify-center text-shell-fill-ink", size === 56 ? "rounded-2xl" : "rounded-[11px]", className)}
      style={{ width: size, height: size, backgroundColor: fillVar(avatarColor(id)) }}
    >
      <Icon size={size === 56 ? 28 : 19} strokeWidth={2} />
    </span>
  );
}
