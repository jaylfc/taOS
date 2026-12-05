import * as icons from "lucide-react";
import { prefetchApp, type AppManifest } from "@/registry/app-registry";
import { appRuntime, locationLabel, locationCode } from "@/lib/app-runtime";
import { AppTypeBadge } from "./AppTypeBadge";

interface Props {
  app: AppManifest;
  onClick: () => void;
}

export function LaunchpadIcon({ app, onClick }: Props) {
  const iconName = app.icon
    .split("-")
    .map((s) => s.charAt(0).toUpperCase() + s.slice(1))
    .join("") as keyof typeof icons;
  const IconComponent = (icons[iconName] as icons.LucideIcon) ?? icons.HelpCircle;
  const loc = app.location;
  const showLocation = loc && loc !== "host";

  return (
    <button
      onClick={onClick}
      onMouseEnter={() => prefetchApp(app.id)}
      className="flex flex-col items-center gap-2 p-3 rounded-xl hover:bg-white/5 transition-colors"
      aria-label={`Open ${app.name}${loc ? ` (${locationLabel(loc)})` : ""}`}
    >
      <div className="relative w-14 h-14 rounded-2xl bg-shell-surface-hover flex items-center justify-center">
        <IconComponent size={28} className="text-shell-text" />
        <AppTypeBadge runtime={appRuntime(app)} size="lg" />
        {showLocation && (
          <span
            className="absolute -top-1 -right-1 w-5 h-5 rounded-full bg-accent text-[9px] font-semibold flex items-center justify-center text-white"
            title={locationLabel(loc)}
            aria-label={`Location: ${locationLabel(loc)}`}
          >
            {locationCode(loc)}
          </span>
        )}
      </div>
      <span className="text-xs text-shell-text-secondary">{app.name}</span>
    </button>
  );
}
